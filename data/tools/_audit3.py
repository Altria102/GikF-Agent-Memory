#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""第三轮审查：前轮修复的副作用、检索链路结构问题、资源边界。"""
import os
import sys
import json
import sqlite3
import tempfile

TMP = os.path.join(tempfile.gettempdir(), "audit3_mem.db")
for suf in ("", "-wal", "-shm"):
    try:
        os.remove(TMP + suf)
    except OSError:
        pass
os.environ["AGENT_MEMORY_DB"] = TMP
os.environ["AGENT_MEMORY_NO_VECTOR"] = "1"
os.environ["AGENT_MEMORY_NO_RERANK"] = "1"
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import server as M  # noqa: E402

M.connect().close()

print("=" * 60)
print("T16 FTS 触发器：只改 hits 是否重建全文索引")
con = M.connect()
con.execute("INSERT INTO entries(id,content,scope,tags,importance,pinned,status,source,"
            "source_path,char_start,char_end,created_at,updated_at,last_hit_at,hits,merged_from)"
            " VALUES('t1','测试触发器行为的记忆','global','',5,0,'active','','',-1,-1,"
            "'2026-01-01T00:00:00+00:00','2026-01-01T00:00:00+00:00','',0,'')")
con.commit()
before = con.execute("SELECT COUNT(*) c FROM entries_fts_data").fetchone()["c"]
rowid = con.execute("SELECT rowid FROM entries WHERE id='t1'").fetchone()["rowid"]
con.execute("UPDATE entries SET hits=hits+1 WHERE id='t1'")
con.commit()
after = con.execute("SELECT COUNT(*) c FROM entries_fts_data").fetchone()["c"]
con.close()
print("   fts_data 行数 before=%d after=%d" % (before, after))
print("   判定:", "❌ 更新 hits 也重建索引" if after != before else "✅ 未重建")

print("=" * 60)
print("T17 索引缺失：updated_at / model 是否有索引")
con = M.connect()
idx = [r["name"] for r in con.execute(
    "SELECT name FROM sqlite_master WHERE type='index'").fetchall()]
plan1 = con.execute(
    "EXPLAIN QUERY PLAN SELECT id FROM entries WHERE status='active' AND scope=? "
    "ORDER BY updated_at DESC LIMIT 3000", ("global",)).fetchall()
plan2 = con.execute(
    "EXPLAIN QUERY PLAN SELECT COUNT(*) FROM embeddings WHERE model=?", ("x",)).fetchall()
con.close()
print("   索引:", idx)
print("   find_duplicate 查询计划:", [dict(r)["detail"] for r in plan1])
print("   embeddings model 查询计划:", [dict(r)["detail"] for r in plan2])
print("   判定:", "❌ 存在全表扫描" if any("SCAN" in dict(r)["detail"] for r in plan1 + plan2) else "✅ 走索引")

print("=" * 60)
print("T18 tag 含空格是否被拆开")
r = M.write_entry("标签空格测试", tags="Windows 路径", scope="global")
ent = M.get_entry(r["id"])["entry"]
print("   写入 tags='Windows 路径' -> 库内 =", repr(ent["tags"]))
print("   判定:", "❌ 被拆成两个标签" if "," in ent["tags"] else "✅ 保持完整")

print("=" * 60)
print("T19 RRF 通道混杂：tag/LIKE 补充项是否污染 BM25 排序")
for i in range(6):
    M.write_entry("填充记忆 %d：关于脚本和交付的说明" % i, tags="脚本", scope="global")
M.write_entry("完全无关的一条：关于天气", tags="天气", scope="global")
rows, chans = M.bm25_channels("脚本", 40, None, "天气", False)
print("   通道条数: fts=%d like=%d tag=%d" % (
    len(chans["fts"]), len(chans["like"]), len(chans["tag"])))
print("   tag 通道首条:", (rows[chans["tag"][0]]["content"][:20] if chans["tag"] else "无"))
overlap = set(chans["fts"]) & set(chans["tag"])
print("   fts 与 tag 是否重叠:", len(overlap), "（应各自独立）")
print("   判定:", "✅ 通道已分离" if chans["tag"] and not overlap else "⚠️ 仍有混叠")

print("=" * 60)
print("T20 向量通道 scope 过滤顺序（静态检查）")
import inspect
sig = inspect.signature(M.vector_search)
src = inspect.getsource(M.vector_search)
print("   vector_search 参数:", list(sig.parameters))
print("   排序前是否按 scope 取子集:", "scopes" in src and "idx = [i for i" in src)
print("   判定:", "✅ scope 前置" if "scope" in sig.parameters else "❌ 仍在排序后过滤")

print("=" * 60)
print("T21 批量 embedding 的 token 边界")
src2 = inspect.getsource(M.api_embed)
has_batches = "_batches(" in src2
b = list(M._batches(["x" * 8000] * 10))
print("   动态分批:", has_batches, " 10 条×8000 字被切成", len(b), "批")
print("   每批字符数:", [sum(len(t) for t in c) for c in b])
print("   判定:", "✅ 按字符数分批" if has_batches and len(b) > 1 else "❌ 仍固定 32 条")

print("=" * 60)
print("T22 归档后 FTS 索引是否残留")
r = M.write_entry("归档残留测试条目", scope="global")
con = M.connect()
rowid = con.execute("SELECT rowid FROM entries WHERE id=?", (r["id"],)).fetchone()["rowid"]
con.close()
M.forget(r["id"])
con = M.connect()
n = con.execute("SELECT COUNT(*) c FROM entries_fts WHERE entries_fts MATCH ?",
                ('"归档残留"',)).fetchone()["c"]
n2 = con.execute("SELECT COUNT(*) c FROM entries WHERE id=? AND status='active'",
                 (r["id"],)).fetchone()["c"]
con.close()
print("   FTS 命中归档条目 =", n, " 活跃条目 =", n2)
print("   判定:", "⚠️ FTS 残留（查询被 JOIN 过滤，功能正确但索引膨胀）" if n and not n2 else "✅ 无残留")
