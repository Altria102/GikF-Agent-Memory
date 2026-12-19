#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
agent-memory — 本地长期记忆库（MCP stdio server）

检索栈：
  BM25(FTS5 trigram) + BGE-M3 向量 → RRF 融合 → bge-reranker-v2-m3 精排 → top-k

设计要点：
  * 记忆不注入上下文，按 query 召回 top-k；命中后可回读原文上下文。
  * 写入自动去重合并（3-gram Jaccard）。
  * 向量/rerank 任一不可用时自动降级，不影响主流程。

用法：
  python server.py                # MCP stdio server
  python server.py cli search "关键词" -k 6
  python server.py cli stats
  python server.py cli reindex
"""

import sys
import os
import re
import json
import math
import time
import socket
import glob
import sqlite3
import hashlib
import tempfile
import datetime as _dt
import collections
from concurrent.futures import ThreadPoolExecutor

import requests

try:
    import numpy as np
    HAS_NUMPY = True
except Exception:
    np = None
    HAS_NUMPY = False

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.environ.get("AGENT_MEMORY_DB", os.path.join(BASE_DIR, "memory.db"))
CONFIG_PATH = os.environ.get(
    "AGENT_MEMORY_CONFIG", os.path.expanduser("~/.dsh/agent-memory.json"))
SERVER_NAME = "agent-memory"
SERVER_VERSION = "1.1.0"

DEFAULT_CONFIG = {
    "api_key": "",
    "base_url": "https://api.siliconflow.cn/v1",
    "embed_model": "BAAI/bge-m3",
    "rerank_model": "BAAI/bge-reranker-v2-m3",
    "chat_model": "Qwen/Qwen3-8B",
    "merge_threshold": 0.75,
    "chat_timeout": 120,
    "enable_vector": True,
    "enable_rerank": True,
    "rerank_candidates": 15,
    "rrf_k": 60,
    "request_timeout": 30,
}

_cfg = None
_cfg_mtime = None


def cfg():
    """读配置；文件 mtime 变了就重载，并清掉依赖模型的缓存。"""
    global _cfg, _cfg_mtime
    try:
        mt = os.path.getmtime(CONFIG_PATH) if os.path.isfile(CONFIG_PATH) else None
    except OSError:
        mt = None
    if _cfg is not None and mt == _cfg_mtime:
        return _cfg

    old_model = (_cfg or {}).get("embed_model")
    c = dict(DEFAULT_CONFIG)
    try:
        if os.path.isfile(CONFIG_PATH):
            with open(CONFIG_PATH, "r", encoding="utf-8") as f:
                c.update(json.load(f) or {})
    except Exception:
        pass
    # 环境变量覆盖
    if os.environ.get("SILICONFLOW_API_KEY"):
        c["api_key"] = os.environ["SILICONFLOW_API_KEY"]
    if os.environ.get("AGENT_MEMORY_BASE_URL"):
        c["base_url"] = os.environ["AGENT_MEMORY_BASE_URL"]
    if os.environ.get("AGENT_MEMORY_NO_VECTOR"):
        c["enable_vector"] = False
    if os.environ.get("AGENT_MEMORY_NO_RERANK"):
        c["enable_rerank"] = False
    _cfg = c
    _cfg_mtime = mt

    if old_model and old_model != c.get("embed_model"):
        qc = globals().get("_QCACHE")
        if qc is not None:
            qc.clear()
        vec = globals().get("_VEC")
        if vec is not None:
            vec["sig"] = None
    return c


def api_ready():
    c = cfg()
    return bool(c.get("api_key")) and str(c.get("base_url", "")).startswith("http")


# ---------------------------------------------------------------- storage ---

SCHEMA = """
CREATE TABLE IF NOT EXISTS entries (
    id          TEXT PRIMARY KEY,
    content     TEXT NOT NULL,
    scope       TEXT NOT NULL DEFAULT 'global',
    tags        TEXT NOT NULL DEFAULT '',
    folder      TEXT NOT NULL DEFAULT '',
    importance  REAL NOT NULL DEFAULT 5.0,
    pinned      INTEGER NOT NULL DEFAULT 0,
    status      TEXT NOT NULL DEFAULT 'active',
    source      TEXT NOT NULL DEFAULT '',
    source_path TEXT NOT NULL DEFAULT '',
    char_start  INTEGER NOT NULL DEFAULT -1,
    char_end    INTEGER NOT NULL DEFAULT -1,
    created_at  TEXT NOT NULL,
    updated_at  TEXT NOT NULL,
    last_hit_at TEXT NOT NULL DEFAULT '',
    hits        INTEGER NOT NULL DEFAULT 0,
    merged_from TEXT NOT NULL DEFAULT '',
    entry_type  TEXT NOT NULL DEFAULT 'atomic'
);
-- folder 索引由 MIGRATIONS[5] 建：老库要先 ALTER 补列，SCHEMA 阶段还不能引用该列
CREATE INDEX IF NOT EXISTS idx_entries_updated ON entries(updated_at DESC);
CREATE VIRTUAL TABLE IF NOT EXISTS entries_fts USING fts5(
    content, tags,
    content='entries', content_rowid='rowid',
    tokenize='trigram'
);
CREATE TRIGGER IF NOT EXISTS entries_ai AFTER INSERT ON entries BEGIN
    INSERT INTO entries_fts(rowid, content, tags)
        VALUES (new.rowid, new.content, new.tags);
END;
CREATE TRIGGER IF NOT EXISTS entries_ad AFTER DELETE ON entries BEGIN
    INSERT INTO entries_fts(entries_fts, rowid, content, tags)
        VALUES ('delete', old.rowid, old.content, old.tags);
END;
-- 只在正文或标签真正变化时重建 FTS；更新 hits / last_hit_at 不再触发
CREATE TRIGGER IF NOT EXISTS entries_au AFTER UPDATE ON entries
WHEN old.content IS NOT new.content OR old.tags IS NOT new.tags
BEGIN
    INSERT INTO entries_fts(entries_fts, rowid, content, tags)
        VALUES ('delete', old.rowid, old.content, old.tags);
    INSERT INTO entries_fts(rowid, content, tags)
        VALUES (new.rowid, new.content, new.tags);
END;
CREATE TABLE IF NOT EXISTS embeddings (
    entry_id TEXT PRIMARY KEY,
    model    TEXT NOT NULL,
    dim      INTEGER NOT NULL,
    vec      BLOB NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_emb_model ON embeddings(model);
CREATE TABLE IF NOT EXISTS meta (k TEXT PRIMARY KEY, v TEXT);
CREATE TABLE IF NOT EXISTS folders (
    name        TEXT PRIMARY KEY,
    definition  TEXT NOT NULL,
    created_at  TEXT NOT NULL,
    created_by  TEXT NOT NULL DEFAULT '',
    status      TEXT NOT NULL DEFAULT 'active'
);
CREATE TABLE IF NOT EXISTS groups (
    name        TEXT PRIMARY KEY,
    created_at  TEXT NOT NULL,
    created_by  TEXT NOT NULL DEFAULT '',
    status      TEXT NOT NULL DEFAULT 'active'
);
"""

# 版本化迁移：只在版本落后时执行一次，不放进每次连接的热路径
SCHEMA_VERSION = 6
MIGRATIONS = {
    3: """
        DROP TRIGGER IF EXISTS entries_au;
        CREATE TRIGGER entries_au AFTER UPDATE ON entries
        WHEN old.content IS NOT new.content OR old.tags IS NOT new.tags
        BEGIN
            INSERT INTO entries_fts(entries_fts, rowid, content, tags)
                VALUES ('delete', old.rowid, old.content, old.tags);
            INSERT INTO entries_fts(rowid, content, tags)
                VALUES (new.rowid, new.content, new.tags);
        END;
        """,
    4: """
        DROP INDEX IF EXISTS idx_entries_scope;
        CREATE INDEX idx_entries_scope ON entries(scope, status, updated_at DESC);
        """,
    5: """
        DROP INDEX IF EXISTS idx_entries_scope;
        CREATE INDEX IF NOT EXISTS idx_entries_folder ON entries(folder, status, updated_at DESC);
        """,
    6: """
        ALTER TABLE entries ADD COLUMN entry_type TEXT NOT NULL DEFAULT 'atomic';
        CREATE INDEX IF NOT EXISTS idx_entries_type ON entries(entry_type, folder, status);
        """,
}

_INITED = False


def _migrate(con):
    row = con.execute("SELECT v FROM meta WHERE k='schema_version'").fetchone()
    cur = int(row["v"]) if row else 0
    if cur >= SCHEMA_VERSION:
        return
    for ver in sorted(MIGRATIONS):
        if cur < ver:
            if ver in (5, 6):
                # ALTER 不能无条件进 executescript：新库由 SCHEMA 建表时已含
                # folder（v5）/ entry_type（v6）列，再 ALTER 会报 duplicate column。
                # 新库已带列：只执行该版本迁移里的非 ALTER 语句；旧库才跑完整脚本。
                col = "folder" if ver == 5 else "entry_type"
                cols = [r["name"] for r in con.execute("PRAGMA table_info(entries)")]
                if col in cols:
                    stmts = [s.strip() for s in MIGRATIONS[ver].split(";")
                             if s.strip() and "ADD COLUMN" not in s]
                    for s in stmts:
                        con.execute(s)
                    continue
            con.executescript(MIGRATIONS[ver])
    con.execute("INSERT OR REPLACE INTO meta(k,v) VALUES('schema_version',?)",
                (str(SCHEMA_VERSION),))
    con.commit()


def now_iso():
    return _dt.datetime.now(_dt.timezone.utc).replace(microsecond=0).isoformat()


def connect():
    global _INITED
    # isolation_level=None：语句自动提交，需要事务时显式 BEGIN IMMEDIATE
    con = sqlite3.connect(DB_PATH, timeout=15, isolation_level=None)
    con.row_factory = sqlite3.Row
    if not _INITED:
        con.execute("PRAGMA journal_mode=WAL")
        con.executescript(SCHEMA)
        _migrate(con)
        _INITED = True
    return con


def new_id():
    raw = hashlib.sha1(
        (str(_dt.datetime.now().timestamp()) + os.urandom(8).hex()).encode()
    ).hexdigest()
    return "mem_" + raw[:16]


# ------------------------------------------------------------- text utils ---

_PUNCT = re.compile(r"[\s\u3000,，。;；:：!！?？、\"'“”‘’`~@#$%^&*()\[\]{}<>|\\/+=_—\-]+")


def norm_text(s):
    return _PUNCT.sub("", (s or "").lower())


def grams(s, n=3):
    s = norm_text(s)
    if len(s) < n:
        return {s} if s else set()
    return {s[i:i + n] for i in range(len(s) - n + 1)}


def jaccard(a, b):
    if not a or not b:
        return 0.0
    return len(a & b) / float(len(a | b))


def build_fts_query(q):
    q = re.sub(r'["*()\[\]:^\-{}/\\]', " ", q or "")
    q = " ".join(q.split())
    if len(q) < 3:
        return None
    seen, out = set(), []
    for i in range(len(q) - 2):
        g = q[i:i + 3]
        if g not in seen:
            seen.add(g)
            out.append(g)
    out = out[:48]
    return " OR ".join('"%s"' % g for g in out)


def parse_tags(t):
    """标签用逗号/顿号分隔；标签内部允许空格（如「Windows 路径」）。"""
    if not t:
        return []
    if isinstance(t, (list, tuple)):
        items = t
    else:
        items = re.split(r"[,，、]+", str(t))
    return [x.strip() for x in items if x and x.strip()]


def age_days(iso):
    if not iso:
        return 9999.0
    try:
        t = _dt.datetime.fromisoformat(iso.replace("Z", "+00:00"))
        if t.tzinfo is None:
            t = t.replace(tzinfo=_dt.timezone.utc)
        return max(0.0, (_dt.datetime.now(_dt.timezone.utc) - t).total_seconds() / 86400.0)
    except Exception:
        return 9999.0


# -------------------------------------------------------------- api calls ---

_LAST_API = {"ok": None, "error": "", "at": ""}
_BREAKER = {"fails": 0, "until": 0.0}
BREAKER_THRESHOLD = 3
BREAKER_SECONDS = 60


def _api_ok():
    return time.time() >= _BREAKER["until"]


def _note_api(ok, err=""):
    _LAST_API["ok"] = ok
    _LAST_API["error"] = err
    _LAST_API["at"] = now_iso()
    if ok:
        _BREAKER["fails"] = 0
    else:
        _BREAKER["fails"] += 1
        if _BREAKER["fails"] >= BREAKER_THRESHOLD:
            _BREAKER["until"] = time.time() + BREAKER_SECONDS
            _BREAKER["fails"] = 0


def _headers():
    return {"Authorization": "Bearer " + cfg()["api_key"],
            "Content-Type": "application/json"}


# siliconflow 是国内 API，直连更快；requests 读到代理环境变量/系统代理时
# 会走 CONNECT 隧道，实测偶发挂死（2026-12-19）。对白名单域强制绕过代理。
_NO_PROXY_HOSTS = (".siliconflow.cn",)
_SESSION = requests.Session()
_SESSION.trust_env = False          # 不读环境变量代理


def _proxies_for(url):
    host = url.split("//", 1)[-1].split("/", 1)[0].lower()
    if any(host.endswith(h) for h in _NO_PROXY_HOSTS):
        return {"http": None, "https": None}    # 显式绕过一切代理
    return None


def _post_json(url, payload, timeout, retries=3):
    """带重试的 POST；429/5xx/网络错误退避重试。

    timeout=(连接, 读) 双值：读超时对「连接挂着但零字节」的死流生效。
    另设 socket 全局兜底，防 SSL 层绕过 requests 超时的极端挂死。
    """
    last = None
    proxies = _proxies_for(url)
    old_skt = socket.getdefaulttimeout()
    socket.setdefaulttimeout(max(float(timeout), 45))
    try:
        for attempt in range(retries):
            try:
                r = _SESSION.post(url, headers=_headers(), timeout=(10, float(timeout)),
                                  json=payload, proxies=proxies)
                if r.status_code == 429 or r.status_code >= 500:
                    last = RuntimeError("HTTP %s" % r.status_code)
                    time.sleep(0.6 * (attempt + 1))
                    continue
                if not r.ok:
                    raise RuntimeError("HTTP %s: %s" % (r.status_code, r.text[:200]))
                return r.json()
            except requests.RequestException as ex:
                last = ex
            time.sleep(0.6 * (attempt + 1))
    finally:
        socket.setdefaulttimeout(old_skt)
    raise RuntimeError("请求失败（已重试 %d 次）: %s" % (retries, last))


MAX_EMBED_CHARS = 20000


def _batches(texts, max_items=32, max_chars=MAX_EMBED_CHARS):
    """按条数和总字符数双上限分批，避免单批超模型上下文。"""
    cur, size = [], 0
    for t in texts:
        n = len(t)
        if cur and (size + n > max_chars or len(cur) >= max_items):
            yield cur
            cur, size = [], 0
        cur.append(t)
        size += n
    if cur:
        yield cur


def api_embed(texts, batch=32):
    """返回 list[list[float]]；失败抛异常。"""
    if not _api_ok():
        raise RuntimeError("API 熔断中，约 %.0f 秒后重试"
                           % (_BREAKER["until"] - time.time()))
    if not api_ready():
        raise RuntimeError("api key / base_url 未配置")
    c = cfg()
    out = []
    try:
        for chunk in _batches(texts, batch):
            chunk = [t if t.strip() else " " for t in chunk]
            d = _post_json(
                c["base_url"].rstrip("/") + "/embeddings",
                {"model": c["embed_model"], "input": chunk, "encoding_format": "float"},
                float(c["request_timeout"]),
            )
            data = sorted(d.get("data", []), key=lambda x: x.get("index", 0))
            out.extend([x["embedding"] for x in data])
    except Exception as ex:
        _note_api(False, str(ex)[:200])
        raise
    _note_api(True)
    return out


def api_rerank(query, docs, top_n=None):
    """返回 [(doc_index, score)]，按 score 降序；失败抛异常。"""
    if not _api_ok():
        raise RuntimeError("API 熔断中，约 %.0f 秒后重试"
                           % (_BREAKER["until"] - time.time()))
    if not api_ready():
        raise RuntimeError("api key / base_url 未配置")
    c = cfg()
    n = int(top_n or c["rerank_candidates"])
    try:
        d = _post_json(
            c["base_url"].rstrip("/") + "/rerank",
            {"model": c["rerank_model"], "query": query, "documents": docs,
             "top_n": min(n, len(docs)), "return_documents": False},
            float(c["request_timeout"]),
        )
    except Exception as ex:
        _note_api(False, str(ex)[:200])
        raise


def api_chat(system, user, max_tokens=1000):
    """chat completion 单轮调用，返回文本；失败抛异常（走同一熔断器）。"""
    if not _api_ok():
        raise RuntimeError("API 熔断中，约 %.0f 秒后重试"
                           % (_BREAKER["until"] - time.time()))
    if not api_ready():
        raise RuntimeError("api key / base_url 未配置")
    c = cfg()
    try:
        d = _post_json(
            c["base_url"].rstrip("/") + "/chat/completions",
            {"model": c.get("chat_model", "Qwen/Qwen3-8B"),
             "messages": [{"role": "system", "content": system},
                          {"role": "user", "content": user}],
             "max_tokens": max_tokens, "temperature": 0.3},
            float(c.get("chat_timeout", 120)), retries=2,
        )
        out = (d.get("choices") or [{}])[0].get("message", {}).get("content", "")
        if not (out or "").strip():
            raise RuntimeError("chat 返回空内容")
    except Exception as ex:
        _note_api(False, str(ex)[:200])
        raise
    _note_api(True)
    return out.strip()


MERGE_SYSTEM = (
    "你是记忆条目合并器。给你一条已有记忆和新补充的记忆，"
    "输出一条融合了双方全部关键信息的新记忆正文。"
    "要求：一句话讲清一个事实主题；信息密度优先，删重复、留细节；"
    "保留所有具体名称、数字、路径、结论；不要加评论、前缀或解释，"
    "只输出合并后的正文本身。"
)


def rewrite_merge(old_content, new_content):
    """LLM 改写合并：融合新旧内容成一条干净总结。失败返回 None（降级为拼接）。"""
    try:
        out = api_chat(MERGE_SYSTEM,
                       "已有记忆：\n%s\n\n新补充：\n%s"
                       % (old_content[:3000], new_content[:3000]),
                       max_tokens=1200)
        # 基本防呆：模型若输出了引号包裹或前后废话，截到合理长度即可
        out = out.strip().strip('"“”')
        if 10 <= len(out) <= MAX_CONTENT:
            return out
    except Exception:
        pass
    return None


def _note_api(ok, err=""):
    _LAST_API["ok"] = ok
    _LAST_API["error"] = err
    _LAST_API["at"] = now_iso()


# ------------------------------------------------------------ vector index ---

_VEC = {"sig": None, "ids": [], "mat": None, "scopes": []}
_QCACHE = collections.OrderedDict()
_QCACHE_MAX = 128
RERANK_MIN_CONFIDENCE = 0.15


def _normalize(v):
    if HAS_NUMPY:
        a = np.asarray(v, dtype=np.float32)
        n = float(np.linalg.norm(a))
        return a / n if n > 0 else a
    n = math.sqrt(sum(x * x for x in v)) or 1.0
    return [x / n for x in v]


def save_embedding(con, entry_id, vec):
    c = cfg()
    v = _normalize(vec)
    blob = v.tobytes() if HAS_NUMPY else json.dumps(list(v)).encode()
    con.execute(
        "INSERT OR REPLACE INTO embeddings(entry_id,model,dim,vec,created_at)"
        " VALUES(?,?,?,?,?)",
        (entry_id, c["embed_model"], len(v), blob, now_iso()),
    )
    _VEC["sig"] = None


def _folder_sig(con):
    """folder 分布的指纹：改夹名 / 改归属都会变，用来让 _VEC 缓存失效。"""
    r = con.execute(
        "SELECT COUNT(*) c, COALESCE(SUM(LENGTH(folder)),0) s, COALESCE(MAX(folder),'') m "
        "FROM entries WHERE status='active'").fetchone()
    return (r["c"], r["s"], r["m"])


def _load_matrix(con):
    model = cfg()["embed_model"]
    sig = con.execute(
        "SELECT COUNT(*) c, COALESCE(MAX(created_at),'') m FROM embeddings WHERE model=?",
        (model,),
    ).fetchone()
    key = (model, sig["c"], sig["m"], _folder_sig(con))
    if _VEC["sig"] == key and _VEC["mat"] is not None:
        return _VEC["ids"], _VEC["mat"], _VEC["scopes"], _VEC.get("folders", [])
    rows = con.execute(
        "SELECT e.id, e.scope, e.folder, em.vec, em.dim FROM embeddings em "
        "JOIN entries e ON e.id=em.entry_id "
        "WHERE e.status='active' AND em.model=?", (model,)
    ).fetchall()
    ids, scopes, folders, mats = [], [], [], []
    for r in rows:
        if HAS_NUMPY:
            mats.append(np.frombuffer(r["vec"], dtype=np.float32))
        else:
            mats.append(np.asarray(json.loads(r["vec"]), dtype=float))
        ids.append(r["id"])
        scopes.append(r["scope"])
        folders.append(r["folder"] or "")
    if not ids:
        _VEC.update({"sig": key, "ids": [], "mat": None, "scopes": [], "folders": []})
        return [], None, [], []
    mat = np.vstack(mats) if HAS_NUMPY else mats
    _VEC.update({"sig": key, "ids": ids, "mat": mat, "scopes": scopes, "folders": folders})
    return ids, mat, scopes, folders


def vector_search(qvec, k=40, scope=None, folder=None):
    """scope / folder 都在排序前过滤，避免小集合被全库 top-k 挤掉。"""
    con = connect()
    try:
        ids, mat, scopes, folders = _load_matrix(con)
        if not ids or mat is None:
            return []
        q = _normalize(qvec)
        idx = list(range(len(ids)))
        if scope:
            idx = [i for i in idx if scopes[i] == scope]
        if folder:
            idx = [i for i in idx if folders[i] == folder]
        if not idx:
            return []
        narrowed = bool(scope or folder)
        if HAS_NUMPY:
            sub = mat[idx] if narrowed else mat
            if sub.shape[1] != q.shape[0]:
                return []
            sims = sub @ q
            order = np.argsort(-sims)[:k]
            return [(ids[idx[int(i)]], float(sims[int(i)])) for i in order]
        sims = [sum(a * b for a, b in zip(mat[i], q)) for i in idx]
        order = sorted(range(len(sims)), key=lambda j: -sims[j])[:k]
        return [(ids[idx[j]], float(sims[j])) for j in order]
    finally:
        con.close()


def embed_query(text):
    # 缓存键带模型名：换模型后旧向量不会污染新检索
    key = (cfg()["embed_model"], text.strip())
    if key in _QCACHE:
        _QCACHE.move_to_end(key)
        return _QCACHE[key]
    v = api_embed([text])[0]
    _QCACHE[key] = v
    if len(_QCACHE) > _QCACHE_MAX:
        _QCACHE.popitem(last=False)
    return v


def embed_pending(limit=None, batch=32, force=False):
    """给还没有向量、或向量模型已过期的记忆补 embedding。

    force=False：补缺失的，以及 model 与当前 embed_model 不一致的（换模型自动重算）。
    force=True ：全部重算。
    返回 (done, remaining)。
    """
    c = cfg()
    model = c["embed_model"]
    con = connect()
    try:
        if force:
            cond, params = "e.status='active'", []
        else:
            cond = "e.status='active' AND (em.entry_id IS NULL OR em.model != ?)"
            params = [model]
        sql = ("SELECT e.id, e.content FROM entries e "
               "LEFT JOIN embeddings em ON em.entry_id=e.id "
               "WHERE " + cond)
        if limit:
            sql += " LIMIT %d" % int(limit)
        rows = con.execute(sql, params).fetchall()
        done = 0
        for i in range(0, len(rows), batch):
            chunk = rows[i:i + batch]
            vecs = api_embed([r["content"] for r in chunk])
            for r, v in zip(chunk, vecs):
                save_embedding(con, r["id"], v)
            con.commit()
            done += len(chunk)
        left = con.execute(
            "SELECT COUNT(*) c FROM entries e "
            "LEFT JOIN embeddings em ON em.entry_id=e.id "
            "WHERE " + cond, params
        ).fetchone()["c"]
        return done, left
    finally:
        con.close()


# --------------------------------------------------------------- folders ---

_FOLDER_SEP = " \u00b7 "
# 看起来像中点、实际不是 U+00B7 的字符：全角/片假名/句点/连字点
_MIDDLE_DOTS = "\u2027\u30fb\uff65\u2219\u22c5\uff0e\u3002"
_FOLDER_WS = re.compile(r"[\s\u3000\u00a0]+")

# 只用于报错提示，绝不用于自动改写
_OLD_FOLDER_NAMES = {
    "系统与桌面": "系统 · Windows 行为",
    "内核与配置": "DSH · 故障与机制",
    "工作区治理": "系统 · 目录与清理",
    "人 · 偏好与协作": "宿主 · 偏好与协作",
}


def folder_names():
    """从 folders 表取 active 夹名。表不存在（未迁移）时返回空列表。"""
    con = connect()
    try:
        return [r["name"] for r in con.execute(
            "SELECT name FROM folders WHERE status='active'")]
    except sqlite3.OperationalError:
        return []
    finally:
        con.close()


def normalize_folder(raw):
    """归一化：NFC → 中点统一成 U+00B7 → 空白压缩 → 中点两侧各一个半角空格。"""
    import unicodedata
    s = unicodedata.normalize("NFC", str(raw or ""))
    for ch in _MIDDLE_DOTS:
        s = s.replace(ch, "\u00b7")
    s = _FOLDER_WS.sub(" ", s).strip()
    s = re.sub(r"\s*\u00b7\s*", _FOLDER_SEP, s)
    return s


def folder_error(raw, norm=None, names=None):
    """三段式报错：你给的是什么 → 最接近的 3 个 → 完整清单 + 调用示例。"""
    from difflib import SequenceMatcher
    names = names if names is not None else folder_names()
    norm = norm if norm is not None else normalize_folder(raw)
    if not names:
        return "记忆库还没有 folders 表，请先执行迁移"
    top3 = sorted(names, key=lambda f: -SequenceMatcher(None, norm, f).ratio())[:3]
    lines = ["[夹名校验失败] folder 必须是下列 %d 个夹之一。" % len(names), ""]
    lines.append("你给的是：%s" % (raw if raw else "（未提供）"))
    lines.append("归一化后：%s" % (norm if norm else "（空）"))
    if norm:
        for old, new in _OLD_FOLDER_NAMES.items():
            if old in norm or norm in old:
                lines.append("该名字已改名 → %s" % new)
                break
    lines += ["", "最接近的 3 个："]
    lines += ["  - %s" % f for f in top3]
    lines += ["", "完整清单（%d 个）：" % len(names)]
    lines += ["  - %s" % f for f in sorted(names)]
    lines += ["", '调用示例：memory_write(content="...", folder="%s", tags="...")' % top3[0]]
    return "\n".join(lines)


def validate_folder(raw):
    """返回规范夹名；不合法抛 ValueError（文案已备好）。

    比较时忽略空格：`系统 · Windows行为` 与 `系统 · Windows 行为` 视为同一个。
    """
    names = folder_names()
    if not names:
        raise ValueError("记忆库还没有 folders 表，请先执行迁移")
    s = normalize_folder(raw)
    squash = lambda t: re.sub(r"\s+", "", t).casefold()  # noqa: E731
    canon = {squash(n): n for n in names}
    hit = canon.get(squash(s)) if s else None
    if hit:
        return hit
    raise ValueError(folder_error(raw, s, names))


# ---------------------------------------------------------------- writes ---

def find_duplicate(con, content, threshold=0.72, fts_limit=30, fallback=200):
    """返回 (row, score)；无重复时返回 (None, 0.0)。

    先用 FTS 取相似候选（不受库大小影响），候选不足时退回最近若干条。
    打分两级：API 可用时用 BGE-M3 向量余弦（能识别「同主题不同措辞」），
    不可用时退回字符 3-gram Jaccard（只能抓近原文复制）。
    这样既不会随库增长变慢，也不会漏掉很久以前的重复。
    """
    g = grams(content)
    if not g:
        return None, 0.0
    cands = []
    fq = build_fts_query(content)
    if fq:
        try:
            cands = con.execute(
                "SELECT e.id, e.content, e.tags, e.folder, e.importance, e.hits, e.merged_from, e.entry_type "
                "FROM entries_fts f JOIN entries e ON e.rowid=f.rowid "
                "WHERE entries_fts MATCH ? AND e.status='active' AND e.entry_type='atomic' "
                "ORDER BY bm25(entries_fts) LIMIT ?",
                (fq, fts_limit),
            ).fetchall()
        except sqlite3.OperationalError:
            cands = []
    if len(cands) < 5:
        seen = {r["id"] for r in cands}
        for r in con.execute(
            "SELECT id, content, tags, folder, importance, hits, merged_from, entry_type FROM entries "
            "WHERE status='active' AND entry_type='atomic' "
            "ORDER BY updated_at DESC LIMIT ?",
            (fallback,),
        ).fetchall():
            if r["id"] not in seen:
                cands.append(r)
    if not cands:
        return None, 0.0

    # 一级：向量余弦（同主题识别）；失败退回 Jaccard
    use_vec = cfg().get("enable_vector") and api_ready()
    if use_vec:
        try:
            qv = _normalize(api_embed([content])[0])
            best, best_s = None, 0.0
            for chunk_start in range(0, len(cands), 32):
                chunk = cands[chunk_start:chunk_start + 32]
                vecs = api_embed([r["content"] for r in chunk])
                for r, v in zip(chunk, vecs):
                    s = float(sum(a * b for a, b in zip(qv, _normalize(v))))
                    if s > best_s:
                        best, best_s = r, s
            if best is not None:
                # 向量分数与 Jaccard 不同刻度：合并阈值单独用 vec 阈值
                return best, best_s
        except Exception:
            pass
    best, best_s = None, 0.0
    for r in cands:
        s = jaccard(g, grams(r["content"]))
        if s > best_s:
            best, best_s = r, s
    if best is not None and best_s >= threshold:
        return best, best_s
    return None, best_s


MAX_CONTENT = 8000
MAX_TAGS = 20
MAX_TAG_LEN = 40


def write_entry(content, tags=None, scope="global", importance=5.0,
                source="", source_path="", char_start=-1, char_end=-1,
                dedupe=True, folder=None):
    content = (content or "").strip()
    if not content:
        return {"ok": False, "error": "empty content"}
    try:
        folder = validate_folder(folder)
    except ValueError as ex:
        return {"ok": False, "error": str(ex)}
    notes = []
    try:
        _imp = max(0.0, min(10.0, float(importance)))
    except (TypeError, ValueError):
        _imp = 5.0
    if len(content) > MAX_CONTENT:
        content = content[:MAX_CONTENT]
        notes.append("content 超长已截断到 %d 字" % MAX_CONTENT)

    tag_list = [t[:MAX_TAG_LEN] for t in parse_tags(tags)][:MAX_TAGS]
    tag_str = ",".join(tag_list)
    if len(parse_tags(tags)) > MAX_TAGS:
        notes.append("tags 超过 %d 个已截断" % MAX_TAGS)

    con = connect()
    try:
        con.execute("BEGIN IMMEDIATE")
        if dedupe:
            dup, score = find_duplicate(con, content)
            if dup is not None and dup["entry_type"] == "overview":
                dup = None   # 总览是聚合视图，不参与写入自动合并
            thr = float(cfg().get("merge_threshold", 0.75))
            vec_mode = bool(cfg().get("enable_vector") and api_ready())
            # 向量余弦同主题实测 ~0.79、异主题 ~0.44-0.49（2026-12-19 实测）：
            # 门槛 0.75 同主题稳过、异主题远够不着；Jaccard 只抓近复制维持 0.75
            hit = (score >= thr) if dup is not None else False
            if hit:
                old = dup["content"]
                # merged_from 只压「合并前的旧正文」：restore 弹栈即还原
                merged_from = ((dup["merged_from"] + "|" + old)
                               if dup["merged_from"] else old)
                # LLM 改写合并；改写失败降级为本地拼接（不丢信息、不新建碎片）
                fused = rewrite_merge(old, content)
                if fused:
                    final = fused
                    how = "改写合并"
                else:
                    sep = "；另外，" if not old.endswith(("。", "；", ".")) else "另外，"
                    final = old + sep + content
                    how = "拼接合并（改写不可用）"
                con.execute(
                    "UPDATE entries SET content=?, importance=MAX(importance,?), "
                    "tags=?, updated_at=?, merged_from=? WHERE id=?",
                    (final[:MAX_CONTENT], _imp,
                     (dup["tags"] + (("," + tag_str) if tag_str else ""))[:400],
                     now_iso(), merged_from, dup["id"]),
                )
                con.commit()
                if cfg().get("enable_vector") and api_ready():
                    try:
                        v = api_embed([final])[0]
                        save_embedding(con, dup["id"], v)
                        con.commit()
                    except Exception:
                        pass
                summary = "已合并进 %s（相似度 %.2f，%s）：%s" % (
                    dup["id"], score, how, _sum_clip(final))
                return {"ok": True, "id": dup["id"], "deduped": True,
                        "folder": dup["folder"] or folder,
                        "similarity": round(score, 3),
                        "message": "近重复（相似度 %.2f），%s" % (score, how),
                        "summary": summary,
                        "notes": notes}
        eid = new_id()
        ts = now_iso()
        con.execute(
            "INSERT INTO entries(id,content,scope,tags,folder,importance,pinned,status,source,"
            "source_path,char_start,char_end,created_at,updated_at,last_hit_at,hits,merged_from)"
            " VALUES(?,?,?,?,?,?,0,'active',?,?,?,?,?,?,'',0,'')",
            (eid, content, scope[:64], tag_str, folder, _imp,
             source[:200], source_path[:500], int(char_start), int(char_end), ts, ts),
        )
        con.commit()
        emb = {"embedded": False, "note": ""}
        if cfg().get("enable_vector") and api_ready():
            try:
                v = api_embed([content])[0]
                save_embedding(con, eid, v)
                con.commit()
                emb = {"embedded": True, "note": ""}
            except Exception as ex:
                emb = {"embedded": False, "note": "向量生成失败，已排队待回填: %s" % ex}
        summary = "已写入 %s [%s]：%s" % (eid, folder or "(未归夹)", _sum_clip(content))
        if emb.get("note"):
            summary += "（%s）" % emb["note"]
        if notes:
            summary += "（%s）" % "；".join(notes)
        return {"ok": True, "id": eid, "deduped": False, "folder": folder,
                "summary": summary, **emb, "notes": notes}
    except Exception:
        try:
            con.rollback()
        except Exception:
            pass
        raise
    finally:
        con.close()


# --------------------------------------------------------------- search ----

def _rrf(lists, k=60):
    score = {}
    for lst in lists:
        for rank, eid in enumerate(lst):
            score[eid] = score.get(eid, 0.0) + 1.0 / (k + rank + 1)
    return sorted(score.items(), key=lambda x: -x[1])


def _like_escape(s):
    """把 LIKE 通配符转义，配合 ESCAPE '\\' 使用。"""
    return (s or "").replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def bm25_channels(query, limit=40, scope=None, tags=None, include_archived=False,
                  folder=None):
    """返回 (id->row 映射, {'fts': [...], 'like': [...], 'tag': [...]})。

    三个通道各自有序、各自参与 RRF，避免把 tag/LIKE 补充项当成 BM25 第 N 名。
    """
    con = connect()
    try:
        status_clause = "" if include_archived else " AND e.status='active'"
        scope_clause, params = "", []
        if scope:
            scope_clause += " AND e.scope=?"
            params.append(scope)
        if folder:
            scope_clause += " AND e.folder=?"
            params.append(folder)
        rows = {}
        chans = {"fts": [], "like": [], "tag": []}

        fq = build_fts_query(query)
        if fq:
            sql = (
                "SELECT e.*, bm25(entries_fts) AS rank FROM entries_fts f "
                "JOIN entries e ON e.rowid=f.rowid "
                "WHERE entries_fts MATCH ?" + status_clause + scope_clause +
                " ORDER BY rank LIMIT ?"
            )
            try:
                for r in con.execute(sql, [fq] + params + [limit]).fetchall():
                    rows[r["id"]] = dict(r)
                    chans["fts"].append(r["id"])
            except sqlite3.OperationalError:
                pass

        if len(rows) < limit:
            like = "%" + _like_escape((query or "").strip()) + "%"
            sql2 = ("SELECT e.*, 0.0 AS rank FROM entries e "
                    "WHERE e.content LIKE ? ESCAPE '\\'"
                    + status_clause + scope_clause + " LIMIT ?")
            for r in con.execute(sql2, [like] + params + [limit]).fetchall():
                if r["id"] not in rows:
                    rows[r["id"]] = dict(r)
                if r["id"] not in chans["like"]:
                    chans["like"].append(r["id"])

        for t in (parse_tags(tags) if tags else []):
            sql3 = ("SELECT e.*, 0.0 AS rank FROM entries e "
                    "WHERE (','||e.tags||',') LIKE ? ESCAPE '\\'"
                    + status_clause + scope_clause + " LIMIT ?")
            pat = "%," + _like_escape(t) + ",%"
            for r in con.execute(sql3, [pat] + params + [limit]).fetchall():
                if r["id"] not in rows:
                    rows[r["id"]] = dict(r)
                if r["id"] not in chans["tag"]:
                    chans["tag"].append(r["id"])
        return rows, chans
    finally:
        con.close()


def _elsewhere(query, scope, tags, folder, limit=3):
    """全库搜一次，返回最相关的前 N 条（夹名 + 摘要），排除指定夹。"""
    picks = []
    try:
        rows, chans = bm25_channels(query, 20, scope, tags, False, None)
        seen = set()
        for name in ("fts", "like", "tag"):
            for i in chans.get(name, []):
                if i in seen or i not in rows:
                    continue
                if (rows[i].get("folder") or "") == folder:
                    continue
                seen.add(i)
                picks.append(rows[i])
                if len(picks) >= limit:
                    break
            if len(picks) >= limit:
                break
    except Exception:
        picks = []
    return [{"folder": r.get("folder") or "",
             "preview": (r.get("content") or "")[:40]} for r in picks]


def _empty_in_folder(query, scope, tags, folder):
    """夹内 0 条时的「别处线索」。

    不回退全库当结果——那会让「缩小范围」变成假动作。
    """
    picks = _elsewhere(query, scope, tags, folder)
    hint = "「%s」内 0 条命中。" % folder
    if picks:
        hint += "其他夹有 %d 条相关：" % len(picks)
    else:
        hint += "其他夹也没命中——可以换个说法，或直接 memory_write 存进这个夹。"
    return {
        "ok": True, "count": 0, "items": [], "mode": "folder",
        "folder": folder, "hint": hint, "elsewhere": picks,
    }


def search(query, k=6, scope=None, tags=None, include_archived=False, bump=True,
           folder=None):
    k = max(1, min(int(k or 6), 30))
    folder = normalize_folder(folder) if folder else None
    c = cfg()
    query = (query or "").strip()
    if len(query) > 1000:
        query = query[:1000]
    if not query:
        return {"ok": True, "count": 0, "items": [], "hint": "query 为空。"}

    channels, diag = [], {}
    bm_rows, chans = {}, {"fts": [], "like": [], "tag": []}
    qvec = None

    def _do_bm25():
        return bm25_channels(query, 40, scope, tags, include_archived, folder)

    def _do_embed():
        if c.get("enable_vector") and api_ready():
            try:
                return embed_query(query)
            except Exception as ex:
                _note_api(False, str(ex))
                return None
        return None

    with ThreadPoolExecutor(max_workers=2) as ex:
        fb = ex.submit(_do_bm25)
        fe = ex.submit(_do_embed)
        bm_rows, chans = fb.result()
        qvec = fe.result()

    for name in ("fts", "like", "tag"):
        if chans.get(name):
            channels.append(chans[name])
            diag[name] = len(chans[name])

    vector_used = False
    if qvec is not None:
        try:
            vs = vector_search(qvec, 40, scope, folder)
            vec_ids = [i for i, _ in vs]
            if vec_ids:
                channels.append(vec_ids)
                diag["vector"] = len(vec_ids)
                vector_used = True
        except Exception as ex:
            _note_api(False, "vector: %s" % ex)

    if not channels:
        if folder:
            return _empty_in_folder(query, scope, tags, folder)
        return {"ok": True, "count": 0, "items": [],
                "hint": "无命中。可换更短的关键词、去掉 scope 限制，或先 memory_write 存入。"}

    fused = _rrf(channels, int(c.get("rrf_k", 60)))
    diag["fused"] = len(fused)

    rows = dict(bm_rows)
    missing = [i for i, _ in fused if i not in rows]
    if missing:
        con = connect()
        try:
            for i in range(0, len(missing), 200):
                chunk = missing[i:i + 200]
                q = "SELECT * FROM entries WHERE id IN (%s)" % ",".join("?" * len(chunk))
                for r in con.execute(q, chunk).fetchall():
                    rows[r["id"]] = dict(r)
        finally:
            con.close()

    cand_ids = [i for i, _ in fused if i in rows][:max(k * 3, int(c["rerank_candidates"]))]

    # ---- rerank ----
    rerank_used = False
    scores = {}
    if c.get("enable_rerank") and api_ready() and len(cand_ids) > 1:
        try:
            docs = [rows[i]["content"] for i in cand_ids]
            res = api_rerank(query, docs, len(docs))
            for idx, sc in res:
                if 0 <= idx < len(cand_ids):
                    scores[cand_ids[idx]] = sc
            rerank_used = True
            diag["rerank"] = len(res)
            diag["rerank_top"] = round(max(scores.values()), 3) if scores else 0.0
        except Exception as ex:
            _note_api(False, "rerank: %s" % ex)

    # RRF 分数始终保留：reranker 判错时用它兜底
    rrf_map = dict(fused)
    rrf_max = max([rrf_map.get(i, 0) for i in cand_ids] or [1.0]) or 1.0

    if rerank_used and len(scores) > 1:
        v = list(scores.values())
        if max(v) - min(v) < 0.02:
            rerank_used = False
            scores = {}
            diag["rerank_skipped"] = "低区分度"
        elif max(v) < RERANK_MIN_CONFIDENCE:
            # 最高分都很低，说明模型不确信，排序不可信，退回 RRF
            rerank_used = False
            scores = {}
            diag["rerank_skipped"] = "低置信度"
    if not rerank_used:
        scores = {}

    vals = [scores.get(i, 0.0) for i in cand_ids]
    mn, mx = (min(vals), max(vals)) if vals else (0.0, 0.0)
    qtokens = [t for t in re.split(r"[,，\s]+", query) if len(t) >= 2]
    want_tags = parse_tags(tags) if tags else []

    ranked = []
    for eid in cand_ids:
        e = rows[eid]
        rrf_norm = rrf_map.get(eid, 0.0) / rrf_max
        etags = set(parse_tags(e["tags"]))
        tag_hit = (len(etags & set(want_tags)) / float(len(want_tags))) if want_tags else (
            1.0 if (etags & set(qtokens)) else 0.0)
        imp = min(10.0, max(0.0, float(e["importance"] or 5.0))) / 10.0
        rec = math.exp(-age_days(e["updated_at"]) / 180.0)
        pin = 0.10 if e["pinned"] else 0.0
        if rerank_used:
            raw = scores.get(eid, 0.0)
            rr = (raw - mn) / (mx - mn) if mx > mn else 0.5
            final = (0.58 * rr + 0.24 * rrf_norm + 0.08 * imp
                     + 0.05 * rec + 0.05 * tag_hit + pin)
        else:
            final = (0.62 * rrf_norm + 0.14 * imp + 0.12 * rec
                     + 0.12 * tag_hit + pin)
        e["_score"] = round(final, 4)
        e["_norm"] = round(rrf_norm, 4)
        ranked.append(e)

    ranked.sort(key=lambda x: x["_score"], reverse=True)
    # overview 通过跟随机制返回，不占 top-k 名额
    ranked_atomic = [x for x in ranked if x.get("entry_type", "atomic") == "atomic"]
    top = ranked_atomic[:k]

    if bump and top:
        con = connect()
        try:
            ts = now_iso()
            con.executemany(
                "UPDATE entries SET hits=hits+1, last_hit_at=? WHERE id=?",
                [(ts, e["id"]) for e in top],
            )
            con.commit()
        finally:
            con.close()

    items = []
    for e in top:
        items.append({
            "id": e["id"],
            "content": e["content"],
            "scope": e["scope"],
            "folder": e.get("folder") or "",
            "tags": parse_tags(e["tags"]),
            "importance": round(float(e["importance"]), 1),
            "hits": int(e["hits"] or 0),
            "pinned": bool(e["pinned"]),
            "age_days": round(age_days(e["updated_at"]), 1),
            "has_source": bool(e["source_path"]),
            "score": e["_score"],
        })

    # ---- 总览跟随：命中条目所属夹若有 overview，附加返回（不占 top-k 名额）----
    overview = None
    hit_folders = []
    for e in top:
        f = e.get("folder") or ""
        if f and f not in hit_folders:
            hit_folders.append(f)
    for f in hit_folders[:2]:          # 最多跟两个夹的总览，防刷屏
        ov = get_overview(f)
        if ov:
            overview = {"id": ov["id"], "folder": ov["folder"],
                        "content": ov["content"],
                        "updated_at": ov["updated_at"]}
            break

    # ---- 无总览提醒：命中夹条目多但没有总览，提示可整理 ----
    reminder = None
    if hit_folders and overview is None:
        try:
            con = connect()
            try:
                q = ("SELECT folder, COUNT(*) c FROM entries "
                     "WHERE status='active' AND entry_type='atomic' AND folder IN (%s) "
                     "GROUP BY folder" % ",".join("?" * len(hit_folders)))
                for r in con.execute(q, hit_folders):
                    if r["c"] >= OVERVIEW_FOLDER_MIN:
                        reminder = ("夹「%s」已有 %d 条原子条目但还没有总览条目——"
                                    "可以考虑整理该夹生成总览。" % (r["folder"], r["c"]))
                        break
            finally:
                con.close()
        except sqlite3.OperationalError:
            pass

    result = {"ok": True, "count": len(items), "items": items,
              "mode": ("hybrid+rerank" if (rerank_used and vector_used)
                       else "hybrid" if vector_used
                       else "keyword+rerank" if rerank_used
                       else "keyword"),
              "diag": diag}
    if overview:
        result["overview"] = overview
    if reminder:
        result["reminder"] = reminder
    return result


def get_entry(eid):
    con = connect()
    try:
        r = con.execute("SELECT * FROM entries WHERE id=?", (eid,)).fetchone()
        if not r:
            return {"ok": False, "error": "not found"}
        return {"ok": True, "entry": dict(r)}
    finally:
        con.close()


_ALLOWED_ROOTS = None
MAX_SOURCE_BYTES = 20 * 1024 * 1024
MAX_PAD = 5000


def _allowed_roots():
    """允许被 memory_expand 回读的目录白名单。"""
    global _ALLOWED_ROOTS
    if _ALLOWED_ROOTS is None:
        import tempfile
        cand = [
            BASE_DIR,
            os.path.expanduser("~/.dsh/memories"),
            tempfile.gettempdir(),
        ]
        out = []
        for r in cand:
            try:
                out.append(os.path.realpath(r).lower().rstrip(os.sep))
            except Exception:
                pass
        _ALLOWED_ROOTS = out
    return _ALLOWED_ROOTS


def _safe_source(path):
    """source_path 必须落在白名单目录内，防止借记忆库读任意文件。"""
    if not path:
        return False
    try:
        rp = os.path.realpath(path).lower()
    except Exception:
        return False
    for root in _allowed_roots():
        if rp == root or rp.startswith(root + os.sep):
            return True
    return False


def expand_entry(eid, pad=600):
    try:
        pad = max(0, min(int(pad if pad is not None else 600), MAX_PAD))
    except Exception:
        pad = 600
    con = connect()
    try:
        r = con.execute("SELECT * FROM entries WHERE id=?", (eid,)).fetchone()
        if not r:
            return {"ok": False, "error": "not found"}
        e = dict(r)
        sp = e.get("source_path") or ""
        cs, ce = int(e.get("char_start") or -1), int(e.get("char_end") or -1)
        if not sp:
            return {"ok": True, "entry": e, "context": None,
                    "note": "该记忆没有原文指针，content 即全文。"}
        if not _safe_source(sp):
            return {"ok": False, "error": "source_path 不在允许的目录范围内，已拒绝读取",
                    "source_path": sp}
        if not os.path.isfile(sp):
            return {"ok": True, "entry": e, "context": None,
                    "note": "原文文件不存在或已移动。"}
        try:
            if os.path.getsize(sp) > MAX_SOURCE_BYTES:
                return {"ok": False, "error": "源文件超过 %d MB，拒绝整文件读取"
                        % (MAX_SOURCE_BYTES // 1024 // 1024)}
            with open(sp, "r", encoding="utf-8", errors="replace") as f:
                text = f.read()
        except Exception as ex:
            return {"ok": False, "error": "read source failed: %s" % ex}
        if cs < 0 or ce < 0 or ce <= cs:
            return {"ok": True, "entry": e, "context": text[:4000],
                    "note": "无精确字符范围，返回文件开头。"}
        a, b = max(0, cs - pad), min(len(text), ce + pad)
        return {"ok": True, "entry": e, "context": text[a:b], "range": [a, b],
                "source_path": sp,
                "note": "已按字符范围 ±%d 回读原文上下文。" % pad}
    finally:
        con.close()


def stats():
    con = connect()
    try:
        total = con.execute("SELECT COUNT(*) c FROM entries").fetchone()["c"]
        active = con.execute("SELECT COUNT(*) c FROM entries WHERE status='active'").fetchone()["c"]
        by_scope = {r["scope"]: r["c"] for r in con.execute(
            "SELECT scope, COUNT(*) c FROM entries WHERE status='active' GROUP BY scope")}
        pinned = con.execute("SELECT COUNT(*) c FROM entries WHERE pinned=1").fetchone()["c"]
        chars = con.execute("SELECT COALESCE(SUM(LENGTH(content)),0) c FROM entries").fetchone()["c"]
        emb = con.execute("SELECT COUNT(*) c FROM embeddings").fetchone()["c"]
        top_tags = [dict(r) for r in con.execute(
            "SELECT tags, COUNT(*) c FROM entries WHERE tags!='' GROUP BY tags "
            "ORDER BY c DESC LIMIT 8")]
        unused = con.execute(
            "SELECT COUNT(*) c FROM entries WHERE hits=0 AND status='active' "
            "AND entry_type='atomic'").fetchone()["c"]
        c = cfg()
        return {"ok": True, "db": DB_PATH, "total": total, "active": active,
                "by_scope": by_scope, "pinned": pinned, "chars": chars,
                "never_hit": unused, "top_tags": top_tags,
                "embedded": emb, "pending_embed": max(0, active - emb),
                "vector": bool(c.get("enable_vector") and api_ready()),
                "rerank": bool(c.get("enable_rerank") and api_ready()),
                "embed_model": c.get("embed_model"),
                "rerank_model": c.get("rerank_model"),
                "last_api": dict(_LAST_API)}
    finally:
        con.close()


BACKUP_DIR = os.path.join(BASE_DIR, "backups")
BACKUP_KEEP = 7


def _folder_short(name):
    """取夹名部分（去掉组前缀）。"""
    p = normalize_folder(name).split(" \u00b7 ")
    return p[1] if len(p) == 2 else normalize_folder(name)


def folder_create(name, definition):
    """建夹。definition 必填；过三道防近义闸；新组自动标 pending。"""
    from difflib import SequenceMatcher
    d = (definition or "").strip()
    if len(d) < 10:
        return {"ok": False,
                "error": "definition 必填且至少 10 字：一句话说清什么该进、什么不该进"}
    norm = normalize_folder(name)
    parts = norm.split(" \u00b7 ")
    if len(parts) != 2:
        return {"ok": False, "error": "夹名必须是 `组 · 夹名` 形态，例 `系统 · 网络与代理`"}
    group, short = parts[0].strip(), parts[1].strip()
    if not (2 <= len(group) <= 4):
        return {"ok": False, "error": "组名 2~4 字"}
    if not (2 <= len(short) <= 16):
        return {"ok": False, "error": "夹名 2~8 个汉字（含英文时总长 ≤16）"}

    con = connect()
    try:
        existing = [r["name"] for r in con.execute(
            "SELECT name FROM folders WHERE status='active'")]
        for e in existing:                                  # 闸 1：精确重复
            if normalize_folder(e).casefold() == norm.casefold():
                return {"ok": False, "error": "已有此夹：%s" % e}
        s_new = _folder_short(norm)
        for e in existing:                                  # 闸 2：子串 / 超串
            s_old = _folder_short(e)
            if s_new in s_old or s_old in s_new:
                return {"ok": False, "error": "与已有夹「%s」互为子串，别建近义夹" % e}
        near = sorted(existing,
                      key=lambda e: -SequenceMatcher(None, s_new, _folder_short(e)).ratio())[:3]
        for e in near:                                      # 闸 3：相似度
            r = SequenceMatcher(None, s_new, _folder_short(e)).ratio()
            if r >= 0.7:
                return {"ok": False, "error": "与已有夹「%s」太像（相似度 %.2f）" % (e, r)}

        row = con.execute("SELECT status FROM groups WHERE name=?", (group,)).fetchone()
        gstatus = row["status"] if row else "pending"
        ts = now_iso()
        con.execute("BEGIN IMMEDIATE")
        if not row:
            con.execute("INSERT OR IGNORE INTO groups(name,created_at,created_by,status) "
                        "VALUES(?,?,?,?)", (group, ts, "agent", "pending"))
        con.execute("INSERT INTO folders(name,definition,created_at,created_by,status) "
                    "VALUES(?,?,?,?,?)", (norm, d, ts, "agent", "active"))
        con.execute("COMMIT")
        return {"ok": True, "created": norm, "group": group, "group_status": gstatus,
                "note": ("新组「%s」已建，标为 pending，等 ZF 确认" % group
                         if gstatus == "pending" else ""),
                "hint": "夹清单已过期，跑 `python 03_folders_sync.py --write` 更新 AGENTS.md"}
    except sqlite3.IntegrityError as ex:
        return {"ok": False, "error": "夹已存在：%s" % ex}
    finally:
        con.close()


def folder_rename(old, new):
    """改名：folders.name 与 entries.folder 一起改；新组不存在则建 pending。"""
    try:
        old = validate_folder(old)
    except ValueError as ex:
        return {"ok": False, "error": "旧名不合法：%s" % ex}
    norm = normalize_folder(new)
    parts = norm.split(" \u00b7 ")
    if len(parts) != 2:
        return {"ok": False, "error": "新名必须是 `组 · 夹名` 形态"}
    group = parts[0].strip()
    con = connect()
    try:
        row = con.execute("SELECT status FROM groups WHERE name=?", (group,)).fetchone()
        gstatus = row["status"] if row else "pending"
        ts = now_iso()
        con.execute("BEGIN IMMEDIATE")
        if not row:
            con.execute("INSERT OR IGNORE INTO groups(name,created_at,created_by,status) "
                        "VALUES(?,?,?,?)", (group, ts, "agent", "pending"))
        con.execute("UPDATE folders SET name=? WHERE name=?", (norm, old))
        cur = con.execute("UPDATE entries SET folder=? WHERE folder=?", (norm, old))
        moved = cur.rowcount
        con.execute("COMMIT")
        _VEC["sig"] = None
        return {"ok": True, "renamed": "%s → %s" % (old, norm),
                "entries_moved": moved, "group_status": gstatus,
                "hint": "夹清单已过期，跑 `python 03_folders_sync.py --write` 更新 AGENTS.md"}
    finally:
        con.close()


def folder_merge(src, dst):
    """合并：src 下所有记忆归 dst，src 标 merged。这就是「删夹」的唯一形式。"""
    try:
        src = validate_folder(src)
        dst = validate_folder(dst)
    except ValueError as ex:
        return {"ok": False, "error": str(ex)}
    if src == dst:
        return {"ok": False, "error": "src 与 dst 相同"}
    con = connect()
    try:
        con.execute("BEGIN IMMEDIATE")
        cur = con.execute("UPDATE entries SET folder=? WHERE folder=?", (dst, src))
        moved = cur.rowcount
        con.execute("UPDATE folders SET status='merged' WHERE name=?", (src,))
        con.execute("COMMIT")
        _VEC["sig"] = None
        return {"ok": True, "moved": moved, "from": src, "to": dst,
                "hint": "夹清单已过期，跑 `python 03_folders_sync.py --write` 更新 AGENTS.md"}
    finally:
        con.close()


def folder_confirm_group(name):
    """把 pending 的组转成 active。已经是 active 则幂等返回。"""
    g = normalize_folder(name or "").strip()
    if not g:
        return {"ok": False, "error": "缺少组名"}
    con = connect()
    try:
        row = con.execute("SELECT status FROM groups WHERE name=?", (g,)).fetchone()
        if not row:
            names = [r["name"] for r in con.execute("SELECT name FROM groups")]
            return {"ok": False,
                    "error": "没有这个组：%s。现有组：%s" % (g, "、".join(names))}
        if row["status"] == "active":
            return {"ok": True, "group": g, "status": "active",
                    "note": "已经是 active，无需确认"}
        con.execute("BEGIN IMMEDIATE")
        con.execute("UPDATE groups SET status='active' WHERE name=?", (g,))
        con.execute("COMMIT")
        n = con.execute(
            "SELECT COUNT(*) FROM folders WHERE status='active' "
            "AND substr(name,1,instr(name,' \u00b7 ')-1)=?", (g,)).fetchone()[0]
        return {"ok": True, "group": g, "status": "active", "folders": n,
                "hint": "夹清单已过期，跑 `python 03_folders_sync.py --write` 更新 AGENTS.md"}
    finally:
        con.close()


def folders_payload(markdown=False):
    """列出所有夹：定义、条数、体检。

    markdown=True 时输出可直接粘贴进 AGENTS.md 的清单段（定义取第一句，压到一行）。
    """
    con = connect()
    try:
        gmap = {r["name"]: r["status"]
                for r in con.execute("SELECT name,status FROM groups")}
        rows = con.execute(
            "SELECT f.name, f.definition, f.created_at, "
            "(SELECT COUNT(*) FROM entries e WHERE e.folder=f.name AND e.status='active') AS n "
            "FROM folders f WHERE f.status='active'").fetchall()
    except sqlite3.OperationalError as ex:
        return {"ok": False, "error": "folders 表不可用：%s" % ex}
    finally:
        con.close()

    groups = {}
    for r in rows:
        name = r["name"]
        group = name.split(" \u00b7 ")[0]
        n = int(r["n"] or 0)
        age = age_days(r["created_at"]) if r["created_at"] else 0.0
        if age < 30:
            health = "new"
        elif n < 5:
            health = "suggest_merge"
        else:
            health = "ok"
        groups.setdefault(group, []).append({
            "name": name, "count": n, "definition": r["definition"] or "",
            "health": health, "age_days": round(age, 1),
        })

    order = ["系统", "DSH", "创作", "宿主"]

    def _gk(x):
        return (0 if gmap.get(x, "active") == "active" else 1,
                order.index(x) if x in order else 99)

    out = []
    for g in sorted(groups, key=_gk):
        items = sorted(groups[g], key=lambda x: -x["count"])
        out.append({"group": g, "status": gmap.get(g, "active"),
                    "count": sum(i["count"] for i in items), "folders": items})
    total = sum(x["count"] for x in out)

    if markdown:
        nfolders = sum(len(x["folders"]) for x in out)
        lines = ["<!-- memory-folders:begin 由 memory_folders(markdown=true) 生成，勿手改 -->", ""]
        lines.append("**`memory_write` 的 `folder` 必须是下列 %d 个之一**（共 %d 条）："
                     % (nfolders, total))
        lines += ["", "| 夹 | 条数 | 什么该进 |", "|---|---:|---|"]
        for g in out:
            for f in g["folders"]:
                d = (f["definition"].split("。")[0] or f["definition"]).strip()
                mark = " ⚠️" if g["status"] != "active" else ""
                lines.append("| `%s`%s | %d | %s |" % (f["name"], mark, f["count"], d))
        lines += ["",
                  "> 新夹：`memory_folder_create(name, definition)`，`definition` 必填（20~120 字）。",
                  "> 新组要 ZF 确认；⚠️ 表示待确认，不阻塞写入。", ""]
        lines.append("<!-- memory-folders:end -->")
        return "\n".join(lines)

    return {"ok": True, "total": total, "groups": out}


def _safe_dest(dest):
    """备份目标只允许落在 backups 目录或系统临时目录，且必须是 .db 文件。"""
    if not dest:
        return None
    try:
        rp = os.path.realpath(dest)
    except Exception:
        return None
    if not rp.lower().endswith(".db"):
        return None
    roots = [os.path.realpath(BACKUP_DIR).lower(),
             os.path.realpath(tempfile.gettempdir()).lower()]
    rl = rp.lower()
    for root in roots:
        if rl.startswith(root + os.sep):
            return rp
    return None


def backup(dest=None):
    """用 VACUUM INTO 生成一致性快照，只保留最近 BACKUP_KEEP 份。"""
    if dest:
        safe = _safe_dest(dest)
        if not safe:
            return {"ok": False,
                    "error": "备份目标必须在 backups 目录或临时目录内，且以 .db 结尾"}
        dest = safe
    os.makedirs(BACKUP_DIR, exist_ok=True)
    ts = _dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    dest = dest or os.path.join(BACKUP_DIR, "memory-%s.db" % ts)
    if os.path.exists(dest):
        try:
            os.remove(dest)
        except OSError as ex:
            return {"ok": False, "error": "目标文件已存在且无法覆盖: %s" % ex}
    con = connect()
    try:
        con.execute("VACUUM INTO ?", (dest,))
    finally:
        con.close()
    files = sorted(glob.glob(os.path.join(BACKUP_DIR, "memory-*.db")))
    pruned = 0
    while len(files) > BACKUP_KEEP:
        try:
            os.remove(files.pop(0))
            pruned += 1
        except OSError:
            break
    return {"ok": True, "path": dest, "size": os.path.getsize(dest),
            "pruned": pruned, "keep": BACKUP_KEEP}


def maybe_auto_backup():
    """每天最多一次自动备份。"""
    try:
        os.makedirs(BACKUP_DIR, exist_ok=True)
        today = _dt.datetime.now().strftime("%Y%m%d")
        if any(f.startswith("memory-%s-" % today) for f in os.listdir(BACKUP_DIR)):
            return None
        return backup()
    except Exception:
        return None


def forget(eid):
    con = connect()
    try:
        r = con.execute("SELECT rowid, content, tags FROM entries WHERE id=?",
                        (eid,)).fetchone()
        cur = con.execute(
            "UPDATE entries SET status='archived', updated_at=? "
            "WHERE id=? AND status='active'", (now_iso(), eid))
        if r is not None:
            # 归档条目从 FTS 索引里移除，避免索引膨胀
            con.execute(
                "INSERT INTO entries_fts(entries_fts, rowid, content, tags) "
                "VALUES('delete',?,?,?)",
                (r["rowid"], r["content"], r["tags"]),
            )
        con.execute("DELETE FROM embeddings WHERE entry_id=?", (eid,))
        con.commit()
        _VEC["sig"] = None
        return {"ok": cur.rowcount > 0, "id": eid}
    finally:
        con.close()


def pin(eid, value=True):
    con = connect()
    try:
        cur = con.execute("UPDATE entries SET pinned=?, updated_at=? WHERE id=?",
                          (1 if value else 0, now_iso(), eid))
        con.commit()
        return {"ok": cur.rowcount > 0, "id": eid, "pinned": bool(value)}
    finally:
        con.close()


def update_entry(eid, addition):
    """显式补充：往指定条目追加内容并触发改写合并（改写不可用时本地拼接）。"""
    addition = (addition or "").strip()
    if not addition:
        return {"ok": False, "error": "empty addition"}
    con = connect()
    try:
        r = con.execute("SELECT id, content, tags, merged_from FROM entries "
                        "WHERE id=? AND status='active'", (eid,)).fetchone()
        if not r:
            return {"ok": False, "error": "条目不存在或已归档：%s" % eid}
        old = r["content"]
        fused = rewrite_merge(old, addition)
        if fused:
            final = fused
            how = "改写合并"
        else:
            sep = "；另外，" if not old.endswith(("。", "；", ".")) else "另外，"
            final = old + sep + addition
            how = "拼接合并（改写不可用）"
        # merged_from 只压「更新前的旧正文」：restore 弹栈即还原
        merged_from = ((r["merged_from"] + "|" + old) if r["merged_from"] else old)
        con.execute("BEGIN IMMEDIATE")
        con.execute(
            "UPDATE entries SET content=?, updated_at=?, merged_from=?, hits=hits+1 "
            "WHERE id=?",
            (final[:MAX_CONTENT], now_iso(), merged_from, eid),
        )
        con.commit()
        if cfg().get("enable_vector") and api_ready():
            try:
                v = api_embed([final])[0]
                save_embedding(con, eid, v)
                con.commit()
            except Exception:
                pass
        return {"ok": True, "id": eid, "merged": True, "mode": how,
                "summary": "已补充进 %s（%s）：%s" % (eid, how, _sum_clip(final))}
    except Exception:
        try:
            con.rollback()
        except Exception:
            pass
        raise
    finally:
        con.close()


def restore_entry(eid):
    """单条还原：把该条目 merged_from 里记录的最近一次合并前的原文恢复为正文。

    正文里最近被合并进去的那段（merged_from 最后一个 "|" 段）不删除，
    会随本次还原一起并入 merged_from 留底，保证可再救回。
    """
    con = connect()
    try:
        r = con.execute("SELECT id, content, merged_from FROM entries WHERE id=?",
                        (eid,)).fetchone()
        if not r:
            return {"ok": False, "error": "条目不存在：%s" % eid}
        mf = r["merged_from"] or ""
        if not mf:
            return {"ok": False, "error": "该条目没有合并历史，无需还原"}
        parts = mf.split("|")
        prev = parts[-1].strip()
        if len(prev) < 8:
            return {"ok": False, "error": "留底内容异常，拒绝还原"}
        # 当前正文成为新的留底尾巴；留底回退一步
        new_mf = "|".join(parts[:-1] + [r["content"]])[:4000]
        con.execute("BEGIN IMMEDIATE")
        con.execute(
            "UPDATE entries SET content=?, updated_at=?, merged_from=? WHERE id=?",
            (prev[:MAX_CONTENT], now_iso(), new_mf, eid),
        )
        con.commit()
        if cfg().get("enable_vector") and api_ready():
            try:
                v = api_embed([prev])[0]
                save_embedding(con, eid, v)
                con.commit()
            except Exception:
                pass
        return {"ok": True, "id": eid, "restored": True,
                "summary": "已还原 %s 到合并前原文：%s" % (eid, _sum_clip(prev))}
    finally:
        con.close()


OVERVIEW_FOLDER_MIN = 8     # 夹内条目数达到此值才值得提醒建总览


def _overview_clip(s, n=1500):
    s = (s or "").strip()
    if len(s) <= n:
        return s
    return s[:n] + "…(总览过长，已截断)"


def overview_upsert(folder, content, title=None):
    """创建或更新一个夹的总览条目（entry_type='overview'）。

    一个夹最多一条 active 总览：已有则替换正文，没有则新建。
    总览不受 200 字规范约束（聚合型条目），但仍设 4000 字上限防失控。
    """
    content = (content or "").strip()
    if not content:
        return {"ok": False, "error": "empty content"}
    try:
        folder = validate_folder(folder)
    except ValueError as ex:
        return {"ok": False, "error": str(ex)}
    content = content[:4000]
    con = connect()
    try:
        existing = con.execute(
            "SELECT id FROM entries WHERE folder=? AND entry_type='overview' "
            "AND status='active'", (folder,)).fetchone()
        ts = now_iso()
        if existing:
            eid = existing["id"]
            con.execute("BEGIN IMMEDIATE")
            con.execute(
                "UPDATE entries SET content=?, updated_at=? WHERE id=?",
                (content, ts, eid),
            )
            con.commit()
            how = "已更新总览"
        else:
            eid = new_id()
            head = ("【总览 · %s】%s" % (folder, title.strip() + "。")) if title and title.strip() \
                else ("【总览 · %s】本夹主题的聚合视图：" % folder)
            con.execute("BEGIN IMMEDIATE")
            con.execute(
                "INSERT INTO entries(id,content,scope,tags,folder,importance,pinned,status,"
                "source,source_path,char_start,char_end,created_at,updated_at,last_hit_at,"
                "hits,merged_from,entry_type)"
                " VALUES(?,?,?,?,?,7.5,0,'active','','',-1,-1,?,?,'',0,'','overview')",
                (eid, head + content, "global", "总览", folder, ts, ts),
            )
            con.commit()
            how = "已新建总览"
        if cfg().get("enable_vector") and api_ready():
            try:
                v = api_embed([content])[0]
                save_embedding(con, eid, v)
                con.commit()
            except Exception:
                pass
        return {"ok": True, "id": eid, "folder": folder, "created": how == "已新建总览",
                "summary": "%s %s [%s]：%s" % (how, eid, folder, _sum_clip(content, 60))}
    except Exception:
        try:
            con.rollback()
        except Exception:
            pass
        raise
    finally:
        con.close()


def get_overview(folder):
    """取一个夹的 active 总览条目；没有返回 None。"""
    folder = normalize_folder(folder) if folder else None
    if not folder:
        return None
    con = connect()
    try:
        r = con.execute(
            "SELECT id, content, folder, updated_at FROM entries "
            "WHERE folder=? AND entry_type='overview' AND status='active'",
            (folder,)).fetchone()
        return dict(r) if r else None
    except sqlite3.OperationalError:
        return None
    finally:
        con.close()


CONSOLIDATE_CLUSTER_SYSTEM = (
    "你是记忆库整理器。给你同一个文件夹里的一批记忆条目（编号 + 正文）。"
    "任务：找出讲述同一件事/同一主题、可以合并的条目组。"
    "只输出 JSON 数组，每个元素是一组：{\"ids\": [条目编号...], \"topic\": \"这一组的共同主题一句话\"}。"
    "每组至少 2 条；没有可合并组的条目不要输出。不要输出任何其他文字。"
)

CONSOLIDATE_OVERVIEW_SYSTEM = (
    "你是记忆库总览撰写器。给你一个文件夹的剩余条目正文。"
    "写一段 200~800 字的总览：这个夹在讲什么、有哪些主要主题、各主题的关键结论。"
    "信息密度优先，不写套话。只输出总览正文本身。"
)


def _vec_prefilter(rows):
    """本地向量预分组：O(n²) 余弦，返回 (候选组, 孤儿)。

    只在大夹（>25 条）时用：把余弦 ≥0.72 的明显同主题对先聚出来，
    LLM 只审这些小组 + 孤儿，输入量降一个数量级。
    """
    if not (cfg().get("enable_vector") and api_ready()):
        return [], list(range(len(rows)))
    try:
        texts = [r["content"] for r in rows]
        vecs = []
        for i in range(0, len(texts), 32):
            vecs.extend(api_embed(texts[i:i + 32]))
        vecs = [server_norm(v) for v in vecs]
    except Exception:
        return [], list(range(len(rows)))
    n = len(rows)
    used = set()
    groups = []
    for i in range(n):
        if i in used:
            continue
        members = [i]
        for j in range(i + 1, n):
            if j in used:
                continue
            s = sum(a * b for a, b in zip(vecs[i], vecs[j]))
            if s >= 0.72:
                members.append(j)
                used.add(j)
        if len(members) >= 2:
            used.add(i)
            groups.append(members)
    orphans = [i for i in range(n) if i not in used]
    return groups, orphans


def server_norm(v):
    return _normalize(v)


def consolidate_folder(folder, dry_run=False):
    """整理一个夹：通读 → LLM 聚类 → 逐组合并改写 → 生成/更新总览 → 返回摘要。

    执行前自动 VACUUM 快照。总览条目（overview）不参与聚类与合并。
    dry_run=True 时只输出聚类方案不动库。
    """
    try:
        folder = validate_folder(folder)
    except ValueError as ex:
        return {"ok": False, "error": str(ex)}
    snap = backup()
    if not snap.get("ok"):
        return {"ok": False, "error": "整理前快照失败，已中止：%s" % snap.get("error")}
    con = connect()
    try:
        rows = con.execute(
            "SELECT id, content, tags, hits, importance, merged_from FROM entries "
            "WHERE folder=? AND status='active' AND entry_type='atomic' "
            "ORDER BY updated_at DESC", (folder,)).fetchall()
        if len(rows) < 3:
            return {"ok": True, "folder": folder, "snapshot": snap["path"],
                    "summary": "夹「%s」仅 %d 条原子条目，无需整理" % (folder, len(rows)),
                    "merged": 0, "groups": 0}
        numbered = "\n".join("[%d] (%s) %s" % (i, r["id"], r["content"][:600])
                             for i, r in enumerate(rows, 1))
        # ---- 阶段 1：聚类 ----
        # 大夹（>25 条）：纯本地向量分片聚类（LLM 聚类请求体大，实测经代理会挂死）。
        # 小夹：LLM 聚类（输入小，响应快）。
        if len(rows) > 25:
            pre_groups, _orphans = _vec_prefilter(rows)
            clusters = [{"ids": [i + 1 for i in g],
                         "topic": rows[g[0]]["content"][:40]}
                        for g in pre_groups]
        else:
            try:
                clusters_raw = api_chat(CONSOLIDATE_CLUSTER_SYSTEM, numbered, max_tokens=1500)
                cleaned = clusters_raw.strip().strip("`")
                if cleaned.lower().startswith("json"):
                    cleaned = cleaned[4:].strip()
                clusters = json.loads(cleaned)
                if not isinstance(clusters, list):
                    clusters = []
            except Exception as ex:
                return {"ok": False, "folder": folder, "snapshot": snap["path"],
                        "error": "聚类阶段失败（LLM 输出无法解析），已中止：%s" % str(ex)[:150]}
        id_map = {i: r for i, r in enumerate(rows, 1)}
        valid = []
        for c in clusters:
            ids = [n for n in (c.get("ids") or []) if isinstance(n, int) and n in id_map]
            if len(ids) >= 2:
                valid.append({"ids": sorted(ids)[:8], "topic": str(c.get("topic", ""))[:100]})
        valid = valid[:25]          # 单次整理最多 25 组，防批量改写拖死
        if dry_run:
            return {"ok": True, "folder": folder, "snapshot": snap["path"],
                    "dry_run": True, "groups": len(valid),
                    "plan": [{"topic": c["topic"], "count": len(c["ids"]),
                              "ids": [id_map[n]["id"] for n in c["ids"]]}
                             for c in valid]}
        # ---- 阶段 2：逐组合并改写（新条目吸收全组，其余归档）----
        merged_count, group_reports = 0, []
        for c in valid:
            members = [id_map[n] for n in c["ids"]]
            base = members[0]           # 组内最新的一条做基底
            others = members[1:]
            old = base["content"]
            additions = "\n".join(m["content"] for m in others)
            fused = rewrite_merge(old, additions)
            if not fused:
                sep = "；另外，" if not old.endswith(("。", "；", ".")) else "另外，"
                fused = old + sep + additions
                how = "拼接合并"
            else:
                how = "改写合并"
            merged_from = base["merged_from"] or ""
            for m in others:
                merged_from = (merged_from + "|" + m["content"]) if merged_from else m["content"]
            merged_from = merged_from[:4000]
            tags_union = base["tags"] or ""
            for m in others:
                for t in parse_tags(m["tags"]):
                    if t not in parse_tags(tags_union):
                        tags_union = (tags_union + "," + t).strip(",")
            con.execute("BEGIN IMMEDIATE")
            con.execute(
                "UPDATE entries SET content=?, tags=?, merged_from=?, updated_at=? "
                "WHERE id=?",
                (fused[:MAX_CONTENT], tags_union[:400], merged_from, now_iso(), base["id"]),
            )
            for m in others:
                rowid_row = con.execute("SELECT rowid, content, tags FROM entries WHERE id=?",
                                        (m["id"],)).fetchone()
                con.execute("UPDATE entries SET status='archived', updated_at=? WHERE id=?",
                            (now_iso(), m["id"]))
                if rowid_row is not None:
                    con.execute(
                        "INSERT INTO entries_fts(entries_fts, rowid, content, tags) "
                        "VALUES('delete',?,?,?)",
                        (rowid_row["rowid"], rowid_row["content"], rowid_row["tags"]),
                    )
            con.commit()
            _VEC["sig"] = None
            merged_count += len(others)
            group_reports.append({"topic": c["topic"], "kept": base["id"],
                                  "archived": [m["id"] for m in others], "mode": how})
        # ---- 阶段 3：总览 ----
        remain = con.execute(
            "SELECT content FROM entries WHERE folder=? AND status='active' "
            "AND entry_type='atomic'", (folder,)).fetchall()
        overview_summary = "（无剩余原子条目）"
        if remain:
            try:
                ov_text = api_chat(CONSOLIDATE_OVERVIEW_SYSTEM,
                                   "夹名：%s\n\n条目：\n%s" % (
                                       folder, "\n".join(
                                           "- %s" % r["content"][:400]
                                           for r in remain[:40])),
                                   max_tokens=1200)
                ov = overview_upsert(folder, ov_text)
                overview_summary = ov.get("summary", "")
            except Exception as ex:
                overview_summary = "总览生成失败：%s" % str(ex)[:100]
        # 向量回填（合并改变了正文）
        if cfg().get("enable_vector") and api_ready():
            try:
                embed_pending(limit=30)
            except Exception:
                pass
        return {"ok": True, "folder": folder, "snapshot": snap["path"],
                "summary": ("已整理「%s」：%d 组合并（归档 %d 条），总览：%s。快照 %s"
                            % (folder, len(group_reports), merged_count,
                               overview_summary[:50], os.path.basename(snap["path"]))),
                "merged": merged_count, "groups": len(group_reports),
                "details": group_reports, "overview": overview_summary}
    finally:
        con.close()


def reindex(limit=None, force=False):
    if not cfg().get("enable_vector"):
        return {"ok": False, "error": "向量功能已关闭（enable_vector=false），无需回填"}
    if not api_ready():
        return {"ok": False, "error": "API 未配置，无法生成向量"}
    t0 = time.time()
    done, left = embed_pending(limit, force=force)
    return {"ok": True, "embedded": done, "remaining": left,
            "seconds": round(time.time() - t0, 1),
            "model": cfg().get("embed_model"),
            "mode": "force-rebuild" if force else "fill-missing-or-stale"}


# ------------------------------------------------------------------- MCP ---

TOOLS = [
    {
        "name": "memory_search",
        "description": (
            "检索长期记忆库（BM25 + BGE-M3 向量 + reranker 混合检索）。"
            "会话开始处理具体任务前、用户提到过去的事情、或需要用户偏好/历史踩坑经验时调用。"
            "返回按相关度排序的 top-k 记忆（含 id、内容、标签、重要度、命中次数）。"
            "不要一次取太多，k 默认 6 足够。"
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "检索词，可以是自然语言或关键词"},
                "k": {"type": "integer", "description": "返回条数，默认 6，最大 30"},
                "scope": {"type": "string", "description": "限定作用域，如 global / project:<hash>，省略为全部"},
                "tags": {"type": "string", "description": "标签过滤，逗号分隔"},
                "folder": {"type": "string",
                           "description": "限定文件夹，形如 `系统 · 网络与代理`；省略为全库检索。传了只在该夹内搜，夹内无命中会告知其他夹有几条"},
            },
            "required": ["query"],
        },
    },
    {
        "name": "memory_write",
        "description": (
            "把一条值得长期记住的事实写入记忆库（自动生成向量、自动去重合并）。"
            "适合：用户偏好、环境事实、踩坑结论、项目决定、稳定工作流。"
            "不适合：一次性命令输出、临时变量、可从文件重新读取的内容。"
            "一条记忆只写一个独立事实，控制在 200 字内。"
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "content": {"type": "string", "description": "记忆正文，一句话讲清一个事实"},
                "folder": {"type": "string",
                           "description": "必填。文件夹名，形如 `系统 · 网络与代理`；完整清单见 AGENTS.md 记忆库章节。不是已存在的夹时，先调 memory_folder_create 建夹"},
                "tags": {"type": "string", "description": "标签，逗号分隔，如 偏好,Windows"},
                "scope": {"type": "string", "description": "global 或 project:<hash>，默认 global"},
                "importance": {"type": "number", "description": "重要度 0-10，默认 5"},
                "source": {"type": "string", "description": "来源说明，如 会话/文件路径/URL"},
                "source_path": {"type": "string", "description": "可选：原文文件绝对路径，用于后续回读"},
                "char_start": {"type": "integer", "description": "可选：原文起始字符偏移"},
                "char_end": {"type": "integer", "description": "可选：原文结束字符偏移"},
            },
            "required": ["content", "folder"],
        },
    },
    {
        "name": "memory_get",
        "description": "按 id 取一条记忆的完整字段。",
        "inputSchema": {"type": "object", "properties": {"id": {"type": "string"}},
                        "required": ["id"]},
    },
    {
        "name": "memory_update",
        "description": ("往指定记忆条目补充内容（显式 update）：新旧内容融合成一条"
                        "更完整的条目，原文留底。同一件事有新进展时用它，不要新建条目。"),
        "inputSchema": {
            "type": "object",
            "properties": {
                "id": {"type": "string", "description": "目标条目 id，如 mem_xxx"},
                "addition": {"type": "string",
                             "description": "要补充的新内容，一句话"},
            },
            "required": ["id", "addition"],
        },
    },
    {
        "name": "memory_restore",
        "description": ("把一条记忆还原到最近一次合并前的原文（从 merged_from 留底恢复）。"
                        "发现合并出错、想撤销某次合并时用。"),
        "inputSchema": {
            "type": "object",
            "properties": {"id": {"type": "string", "description": "条目 id，如 mem_xxx"}},
            "required": ["id"],
        },
    },
    {
        "name": "memory_overview",
        "description": ("创建或更新一个夹的总览条目（entry_type=overview）："
                        "聚合该夹的主题视图，检索命中夹内条目时总览跟随返回。"
                        "一个夹最多一条；已有则替换正文。整理夹时生成。"),
        "inputSchema": {
            "type": "object",
            "properties": {
                "folder": {"type": "string", "description": "夹名，形如 `系统 · 网络与代理`"},
                "content": {"type": "string",
                            "description": "总览正文：该夹的主题聚合视图，建议 200~1000 字"},
                "title": {"type": "string", "description": "可选：一句话主题标题"},
            },
            "required": ["folder", "content"],
        },
    },
    {
        "name": "memory_consolidate",
        "description": ("整理一个夹：通读该夹原子条目 → LLM 聚类出同主题组 → "
                        "逐组合并改写（其余归档，原文留底）→ 生成/更新总览。"
                        "执行前自动快照；dry_run=true 只出方案不动库。"
                        "整理完返回一行摘要（合并了哪些、总览一句话）。"),
        "inputSchema": {
            "type": "object",
            "properties": {
                "folder": {"type": "string", "description": "夹名，形如 `系统 · 网络与代理`"},
                "dry_run": {"type": "boolean",
                            "description": "true 只输出聚类方案预览，不改动库"},
            },
            "required": ["folder"],
        },
    },
    {
        "name": "memory_expand",
        "description": ("把一条记忆展开成它的原文上下文（±pad 字符）。"
                        "记忆内容像是被切片截断、需要看前后文时用。"),
        "inputSchema": {
            "type": "object",
            "properties": {"id": {"type": "string"},
                           "pad": {"type": "integer", "description": "前后各取多少字符，默认 600"}},
            "required": ["id"],
        },
    },
    {
        "name": "memory_stats",
        "description": ("记忆库统计：总条数、作用域分布、字符量、向量覆盖、"
                        "检索栈状态、从未命中的条数、高频标签。"),
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "memory_folders",
        "description": (
            "列出所有文件夹及各自条数、定义与体检状态（新建 / 建议合并）。"
            "markdown=true 时输出可直接粘贴进 AGENTS.md 的清单段。"
            "不确定一条记忆该放哪个夹时，先调这个看清单。"
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "markdown": {"type": "boolean",
                             "description": "true 则输出 Markdown 清单段而非 JSON"},
            },
        },
    },
    {
        "name": "memory_folder_create",
        "description": (
            "新建一个文件夹。definition 必填（说清什么该进、什么不该进）。"
            "三道防近义闸：精确重复 / 互为子串 / 相似度 ≥0.7。"
            "组不存在时自动建组并标 pending——不阻塞写入，等 ZF 确认。"
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "name": {"type": "string", "description": "夹名，形如 `工作 · 装修`"},
                "definition": {"type": "string",
                               "description": "必填。一句话说清什么该进、什么不该进"},
            },
            "required": ["name", "definition"],
        },
    },
    {
        "name": "memory_folder_rename",
        "description": "给文件夹改名，夹内记忆一起跟过去。改完夹清单会过期，需要重新生成。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "old": {"type": "string", "description": "现名"},
                "new": {"type": "string", "description": "新名，形如 `组 · 夹名`"},
            },
            "required": ["old", "new"],
        },
    },
    {
        "name": "memory_folder_merge",
        "description": "把一个夹并入另一个夹。这是「删夹」的唯一形式——没有物理删除。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "src": {"type": "string", "description": "被并入的夹"},
                "dst": {"type": "string", "description": "接收的夹"},
            },
            "required": ["src", "dst"],
        },
    },
    {
        "name": "memory_folder_confirm_group",
        "description": (
            "把一个待确认（pending）的组转成正式（active）。"
            "agent 建新组后由人点头时调用；已是 active 则幂等返回。"
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "name": {"type": "string", "description": "组名，如 `工作`"},
            },
            "required": ["name"],
        },
    },
    {
        "name": "memory_forget",
        "description": "归档一条记忆（软删除，不物理删除）。",
        "inputSchema": {"type": "object", "properties": {"id": {"type": "string"}},
                        "required": ["id"]},
    },
    {
        "name": "memory_pin",
        "description": "置顶/取消置顶一条记忆。置顶的在检索打分中有加成。",
        "inputSchema": {
            "type": "object",
            "properties": {"id": {"type": "string"},
                           "value": {"type": "boolean", "description": "true 置顶，false 取消"}},
            "required": ["id"],
        },
    },
    {
        "name": "memory_reindex",
        "description": (
            "给记忆补 BGE-M3 embedding。默认补缺失的、以及向量模型与当前配置不一致的"
            "（换模型后直接跑这个就会自动重算）。force=true 则全部重算。"
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "limit": {"type": "integer", "description": "本次最多处理多少条，省略为全部"},
                "force": {"type": "boolean", "description": "true 则无视已有向量，全部重算"},
            },
        },
    },
    {
        "name": "memory_backup",
        "description": ("生成记忆库一致性快照（VACUUM INTO），保留最近 7 份。"
                        "serve 启动时每天自动备份一次。"),
        "inputSchema": {
            "type": "object",
            "properties": {
                "dest": {"type": "string", "description": "可选：自定义快照路径"},
            },
        },
    },
]


def _clip(s, n=200):
    s = (s or "").replace("\n", " ").strip()
    if len(s) <= n:
        return s
    return s[:n] + " …(共%d字, memory_get 取全文)" % len(s)


def _sum_clip(s, n=50):
    """一行摘要用：前 n 字 + 总字数。"""
    s = (s or "").replace("\n", " ").strip()
    if len(s) <= n:
        return s
    return s[:n] + "…(共%d字)" % len(s)


def render_text(payload):
    if isinstance(payload, str):
        return payload
    if not isinstance(payload, dict):
        return json.dumps(payload, ensure_ascii=False)
    if payload.get("summary") and payload.get("ok", True):
        # 写入/更新类操作：一行内联摘要，不再渲染 JSON 块
        extra = []
        if payload.get("deduped"):
            extra.append("similarity=%.2f" % payload.get("similarity", 0))
        if payload.get("notes"):
            extra += payload["notes"]
        return payload["summary"] + (("　[" + "；".join(extra) + "]") if extra else "")
    if payload.get("ok") and payload.get("dry_run") and "plan" in payload:
        lines = ["整理预览「%s」：%d 组可合并（未动库，快照 %s）"
                 % (payload.get("folder"), payload.get("groups", 0),
                    os.path.basename(payload.get("snapshot", "")))]
        for g in payload["plan"]:
            lines.append("  - [%s] %d 条 → 保留 %s" % (g["topic"], g["count"], g["ids"][0]))
        return "\n".join(lines)
    if payload.get("ok") and payload.get("details") is not None:
        # consolidate 执行结果：摘要 + 每组一行
        lines = [payload["summary"]]
        for g in payload["details"]:
            lines.append("  - [%s] %s 吸收 %s（%s）"
                         % (g["topic"], g["kept"], ",".join(g["archived"]), g["mode"]))
        return "\n".join(lines)
    if payload.get("ok") is False and payload.get("error"):
        # 失败也一行化：错误主句在前，细节错进 error 字段本身已经够读
        line = "失败：%s" % _sum_clip(payload["error"], 120)
        if payload.get("hint"):
            line += "　[%s]" % _sum_clip(payload["hint"], 80)
        return line
    if "items" in payload:
        lines = []
        for i, it in enumerate(payload["items"], 1):
            tags = " ".join("#" + t for t in it.get("tags", []))
            meta = "id=%s score=%.3f imp=%.1f hits=%d %s%s" % (
                it["id"], it.get("score", 0), it.get("importance", 0),
                it.get("hits", 0), "%d天前" % it["age_days"],
                " pinned" if it.get("pinned") else "")
            prefix = ("[%s] " % it["folder"]) if it.get("folder") else ""
            lines.append("%d. %s%s\n   [%s] %s"
                         % (i, prefix, _clip(it.get("content", "")), meta, tags))
        head = "命中 %d 条 · %s" % (payload.get("count", 0), payload.get("mode", ""))
        parts = [head]
        if payload.get("hint"):
            parts.append(payload["hint"])
        parts += lines
        if payload.get("overview"):
            ov = payload["overview"]
            parts.append("📎 总览[%s]：%s" % (ov["folder"], _clip(ov.get("content", ""), 300)))
        if payload.get("reminder"):
            parts.append("💡 %s" % payload["reminder"])
        if payload.get("elsewhere"):
            parts.append("其他夹：")
            for e in payload["elsewhere"]:
                parts.append("  - [%s] %s" % (e.get("folder", ""), e.get("preview", "")))
        return "\n".join(parts)
    return json.dumps(payload, ensure_ascii=False, indent=1)


def call_tool(name, args):
    """返回 (text, is_error)。is_error 让调用方能感知失败，而不是只看文本。"""
    args = args or {}
    if name == "memory_search":
        q = args.get("query", "")
        if not str(q or "").strip():
            return "缺少 query 参数：请提供检索词", True
        r = search(q, args.get("k", 6), args.get("scope"), args.get("tags"),
                   folder=args.get("folder"))
        return render_text(r), not r.get("ok", True)
    if name == "memory_write":
        r = write_entry(
            args.get("content", ""), args.get("tags"), args.get("scope", "global"),
            args.get("importance", 5.0), args.get("source", ""),
            args.get("source_path", ""), args.get("char_start", -1),
            args.get("char_end", -1), dedupe=bool(args.get("dedupe", True)),
            folder=args.get("folder"))
        return render_text(r), not r.get("ok", True)
    if name == "memory_get":
        r = get_entry(args.get("id", ""))
        return render_text(r), not r.get("ok", True)
    if name == "memory_update":
        r = update_entry(args.get("id", ""), args.get("addition", ""))
        return render_text(r), not r.get("ok", True)
    if name == "memory_restore":
        r = restore_entry(args.get("id", ""))
        return render_text(r), not r.get("ok", True)
    if name == "memory_overview":
        r = overview_upsert(args.get("folder", ""), args.get("content", ""),
                            args.get("title", ""))
        return render_text(r), not r.get("ok", True)
    if name == "memory_consolidate":
        r = consolidate_folder(args.get("folder", ""),
                               dry_run=bool(args.get("dry_run", False)))
        return render_text(r), not r.get("ok", True)
    if name == "memory_expand":
        r = expand_entry(args.get("id", ""), args.get("pad", 600))
        return render_text(r), not r.get("ok", True)
    if name == "memory_stats":
        r = stats()
        return render_text(r), not r.get("ok", True)
    if name == "memory_folders":
        r = folders_payload(bool(args.get("markdown", False)))
        if isinstance(r, str):
            return r, False
        return render_text(r), not r.get("ok", True)
    if name == "memory_folder_create":
        r = folder_create(args.get("name", ""), args.get("definition", ""))
        return render_text(r), not r.get("ok", True)
    if name == "memory_folder_rename":
        r = folder_rename(args.get("old", ""), args.get("new", ""))
        return render_text(r), not r.get("ok", True)
    if name == "memory_folder_merge":
        r = folder_merge(args.get("src", ""), args.get("dst", ""))
        return render_text(r), not r.get("ok", True)
    if name == "memory_folder_confirm_group":
        r = folder_confirm_group(args.get("name", ""))
        return render_text(r), not r.get("ok", True)
    if name == "memory_forget":
        r = forget(args.get("id", ""))
        return render_text(r), not r.get("ok", True)
    if name == "memory_pin":
        r = pin(args.get("id", ""), args.get("value", True))
        return render_text(r), not r.get("ok", True)
    if name == "memory_reindex":
        r = reindex(args.get("limit"), bool(args.get("force", False)))
        return render_text(r), not r.get("ok", True)
    if name == "memory_backup":
        r = backup(args.get("dest"))
        return render_text(r), not r.get("ok", True)
    raise ValueError("unknown tool: %s" % name)


def _send(obj):
    data = json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    sys.stdout.buffer.write(data + b"\n")
    sys.stdout.buffer.flush()


def _err(rid, code, msg):
    return {"jsonrpc": "2.0", "id": rid, "error": {"code": code, "message": msg}}


def serve():
    connect().close()
    maybe_auto_backup()
    for raw in sys.stdin.buffer:
        line = raw.strip()
        if not line:
            continue
        try:
            req = json.loads(line.decode("utf-8", "replace"))
        except Exception:
            continue
        method = req.get("method")
        rid = req.get("id")
        params = req.get("params") or {}

        if method == "initialize":
            _send({"jsonrpc": "2.0", "id": rid, "result": {
                "protocolVersion": params.get("protocolVersion", "2024-11-05"),
                "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": {"name": SERVER_NAME, "version": SERVER_VERSION},
            }})
        elif method in ("notifications/initialized", "initialized"):
            continue
        elif method == "ping":
            _send({"jsonrpc": "2.0", "id": rid, "result": {}})
        elif method == "tools/list":
            _send({"jsonrpc": "2.0", "id": rid, "result": {"tools": TOOLS}})
        elif method == "tools/call":
            nm = params.get("name")
            try:
                text, is_err = call_tool(nm, params.get("arguments") or {})
                _send({"jsonrpc": "2.0", "id": rid, "result": {
                    "content": [{"type": "text", "text": text}],
                    "isError": bool(is_err)}})
            except Exception as ex:
                _send({"jsonrpc": "2.0", "id": rid, "result": {
                    "content": [{"type": "text", "text": "ERROR: %s" % ex}],
                    "isError": True}})
        elif method == "resources/list":
            _send({"jsonrpc": "2.0", "id": rid, "result": {"resources": []}})
        elif method == "prompts/list":
            _send({"jsonrpc": "2.0", "id": rid, "result": {"prompts": []}})
        elif rid is not None:
            _send(_err(rid, -32601, "method not found: %s" % method))


# ------------------------------------------------------------------ CLI ----

def cli(argv):
    if not argv:
        print(__doc__)
        return 1
    cmd, rest = argv[0], argv[1:]
    flags, pos = {}, []
    i = 0
    while i < len(rest):
        a = rest[i]
        if a.startswith("--"):
            key = a[2:]
            if "=" in key:
                k, v = key.split("=", 1)
                flags[k] = v
            elif i + 1 < len(rest) and not rest[i + 1].startswith("--"):
                flags[key] = rest[i + 1]
                i += 1
            else:
                flags[key] = True
        else:
            pos.append(a)
        i += 1

    if cmd == "search":
        r = search(" ".join(pos), flags.get("k", 6), flags.get("scope"),
                   flags.get("tags"), bump=bool(flags.get("bump", False)),
                   folder=flags.get("folder"))
        print(render_text(r))
    elif cmd == "write":
        r = write_entry(" ".join(pos), flags.get("tags"), flags.get("scope", "global"),
                        float(flags.get("importance", 5.0)), flags.get("source", ""),
                        flags.get("source_path", ""), int(flags.get("char_start", -1)),
                        int(flags.get("char_end", -1)), folder=flags.get("folder"))
        print(json.dumps(r, ensure_ascii=False))
    elif cmd == "get":
        print(render_text(get_entry(pos[0])))
    elif cmd == "expand":
        print(render_text(expand_entry(pos[0], int(flags.get("pad", 600)))))
    elif cmd == "stats":
        print(render_text(stats()))
    elif cmd == "folders":
        r = folders_payload(bool(flags.get("markdown", False)))
        print(r if isinstance(r, str) else render_text(r))
    elif cmd == "folder-create":
        r = folder_create(flags.get("name", pos[0] if pos else ""),
                          flags.get("definition", ""))
        print(json.dumps(r, ensure_ascii=False, indent=1))
    elif cmd == "folder-rename":
        r = folder_rename(flags.get("old", pos[0] if pos else ""),
                          flags.get("to", pos[1] if len(pos) > 1 else ""))
        print(json.dumps(r, ensure_ascii=False, indent=1))
    elif cmd == "folder-merge":
        r = folder_merge(flags.get("src", pos[0] if pos else ""),
                         flags.get("dst", pos[1] if len(pos) > 1 else ""))
        print(json.dumps(r, ensure_ascii=False, indent=1))
    elif cmd == "folder-confirm":
        r = folder_confirm_group(flags.get("name", pos[0] if pos else ""))
        print(json.dumps(r, ensure_ascii=False, indent=1))
    elif cmd == "forget":
        print(render_text(forget(pos[0])))
    elif cmd == "pin":
        print(render_text(pin(pos[0], str(flags.get("value", "true")).lower() != "false")))
    elif cmd == "reindex":
        lim = flags.get("limit")
        print(json.dumps(reindex(int(lim) if lim else None,
                                 force=bool(flags.get("force", False))),
                         ensure_ascii=False, indent=1))
    elif cmd == "backup":
        print(json.dumps(backup(flags.get("dest")), ensure_ascii=False, indent=1))
    else:
        print(__doc__)
        return 1
    return 0


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "cli":
        sys.exit(cli(sys.argv[2:]))
    if len(sys.argv) > 1 and sys.argv[1] in ("--help", "-h"):
        print(__doc__)
        sys.exit(0)
    serve()
