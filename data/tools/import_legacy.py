#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把旧 dsh-memory 插件的记忆资产导入 agent-memory。

来源：
  1) ~/.dsh/memories/dsh-memory/store/entries.json   （结构化条目，1:1 保留 id）
  2) ~/.dsh/memories/dsh-memory/global/{facts,identity,pinned}.md
     （markdown 清单，逐行导入并写入 source_path + 字符范围，便于 expand 回读原文）
"""
import io
import os
import sys
import json
import re

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import server as M  # noqa: E402

LEGACY = os.path.expanduser("~/.dsh/memories/dsh-memory")


def clamp(v, lo=0.0, hi=10.0):
    try:
        return max(lo, min(hi, float(v)))
    except Exception:
        return 5.0


def import_entries():
    p = os.path.join(LEGACY, "store", "entries.json")
    if not os.path.isfile(p):
        print("skip: no entries.json")
        return 0
    data = json.load(io.open(p, encoding="utf-8"))
    items = data.get("entries") or []
    con = M.connect()
    n_new = n_skip = 0
    try:
        for e in items:
            eid = e.get("id") or M.new_id()
            exists = con.execute("SELECT 1 FROM entries WHERE id=?", (eid,)).fetchone()
            if exists:
                n_skip += 1
                continue
            scope = e.get("scope") or "global"
            ph = e.get("projectHash")
            if scope == "project" and ph:
                scope = "project:%s" % str(ph)[:12]
            tags = e.get("tags") or []
            if isinstance(tags, list):
                tags = ",".join(str(t) for t in tags)
            ts = e.get("createdAt") or M.now_iso()
            up = e.get("updatedAt") or ts
            con.execute(
                "INSERT INTO entries(id,content,scope,tags,importance,pinned,status,source,"
                "source_path,char_start,char_end,created_at,updated_at,last_hit_at,hits,merged_from)"
                " VALUES(?,?,?,?,?,?,'active',?,'',-1,-1,?,?,?,0,'')",
                (eid, (e.get("content") or "").strip(), scope, tags,
                 clamp(e.get("importance")), 1 if e.get("pinned") else 0,
                 str(e.get("source") or "legacy"), ts, up,
                 e.get("lastHitAt") or ""),
            )
            n_new += 1
        con.commit()
    finally:
        con.close()
    print("entries.json: new=%d skip=%d total=%d" % (n_new, n_skip, len(items)))
    return n_new


LINE_RE = re.compile(r"^-\s+(.*?)(?:\s+`[^`]*`)*\s*$")


def import_markdown(fname, scope="global", tag_hint=""):
    p = os.path.join(LEGACY, "global", fname)
    if not os.path.isfile(p):
        return 0
    text = io.open(p, encoding="utf-8").read()
    con = M.connect()
    n = 0
    try:
        pos = 0
        for raw in text.splitlines(keepends=True):
            line = raw.rstrip("\r\n")
            start = pos
            pos += len(raw)
            m = LINE_RE.match(line.strip())
            if not m:
                continue
            body = m.group(1).strip()
            if len(body) < 8:
                continue
            # 去掉行尾 [6.33] `tag` `tag` 之类的元信息
            body = re.sub(r"\s*\[[\d.]+\]\s*(`[^`]*`\s*)*$", "", body).strip()
            body = re.sub(r"\s*(`[^`]*`\s*)+$", "", body).strip()
            if len(body) < 8:
                continue
            tags = [tag_hint] if tag_hint else []
            tags += re.findall(r"`([^`]+)`", line)
            tags = ",".join(dict.fromkeys([t for t in tags if t and not t.startswith("[")]))
            dup, _score = M.find_duplicate(con, body, scope, threshold=0.80)
            if dup is not None:
                con.execute(
                    "UPDATE entries SET source_path=?, char_start=?, char_end=? WHERE id=?",
                    (p, start, start + len(raw), dup["id"]),
                )
                continue
            eid = M.new_id()
            ts = M.now_iso()
            con.execute(
                "INSERT INTO entries(id,content,scope,tags,importance,pinned,status,source,"
                "source_path,char_start,char_end,created_at,updated_at,last_hit_at,hits,merged_from)"
                " VALUES(?,?,?,?,?,0,'active',?,?,?,?,?,?,'',0,'')",
                (eid, body, scope, tags, 6.0, "md:" + fname, p, start, start + len(raw),
                 ts, ts),
            )
            n += 1
        con.commit()
    finally:
        con.close()
    print("%s: new=%d" % (fname, n))
    return n


if __name__ == "__main__":
    M.connect().close()
    a = import_entries()
    b = import_markdown("facts.md", "global", "事实")
    c = import_markdown("identity.md", "global", "身份")
    d = import_markdown("pinned.md", "global", "置顶")
    print("---- stats ----")
    print(json.dumps(M.stats(), ensure_ascii=False, indent=1))
