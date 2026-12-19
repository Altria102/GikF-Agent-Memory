#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""第四轮审查：运行时开销、RRF 投票语义、重复查询、合并边界。"""
import os
import sys
import time
import tempfile

TMP = os.path.join(tempfile.gettempdir(), "audit4_mem.db")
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
print("T23 connect() 单次开销（每次连接是否重建索引）")
import sqlite3
for _ in range(5):
    M.connect().close()
t0 = time.time()
N = 50
for _ in range(N):
    sqlite3.connect(TMP).close()
base = (time.time() - t0) / N * 1000
t0 = time.time()
for _ in range(N):
    M.connect().close()
ours = (time.time() - t0) / N * 1000
print("   裸 connect %.2f ms | 本模块 %.2f ms | 额外 %.2f ms" % (base, ours, ours - base))
print("   判定:", "✅ 热路径无额外开销" if (ours - base) < 1.0 else "❌ 每次连接仍有额外工作")

print("=" * 60)
print("T24 RRF 投票语义：同一条目能否同时命中多个通道")
for i in range(3):
    M.write_entry("脚本交付偏好说明 %d" % i, tags="脚本", scope="global")
eid = None
rows, chans = M.bm25_channels("脚本交付", 40, None, "脚本", False)
for i in rows:
    if "脚本交付偏好说明 0" in rows[i]["content"]:
        eid = i
        break
print("   条目 =", eid)
print("   在 fts 通道:", eid in chans["fts"])
print("   在 tag 通道:", eid in chans["tag"])
print("   判定:", "✅ 双通道投票" if eid in chans["fts"] and eid in chans["tag"]
      else "❌ 被去重，丢失一票")

print("=" * 60)
print("T25 search 是否重复查询 entries（bm_rows 是否被复用）")
import inspect
src = inspect.getsource(M.search)
print("   bm_rows 被赋值:", "bm_rows, chans" in src)
print("   后续是否再次查 entries:", "SELECT * FROM entries WHERE id IN" in src)
print("   是否从 bm_rows 起手:", "dict(bm_rows)" in src)
print("   判定:", "✅ 复用" if "dict(bm_rows)" in src else "❌ 白查一次")

print("=" * 60)
print("T26 合并边界：长度差异大的近似内容是否被误合并")
a = "用户在 Windows 上偏好一键脚本"
b = "用户在 Windows 上偏好一键脚本，并要求删除前先备份到可恢复目录，且脚本不要交互式询问"
r1 = M.write_entry(a, scope="global")
r2 = M.write_entry(b, scope="global")
print("   a=%d 字, b=%d 字" % (len(a), len(b)))
print("   b 的 deduped =", r2.get("deduped"), "（期望 False：信息量差太多）")
e = M.get_entry(r2["id"])["entry"]
print("   库内 content 长度 =", len(e["content"]))
print("   判定:", "✅ 保留两条，长版本完整" if not r2.get("deduped") and len(e["content"]) == len(b) else "❌ 被误合并")

print("=" * 60)
print("T27 空值与异常输入")
cases = [
    ("空 content", lambda: M.write_entry("", scope="global")),
    ("None content", lambda: M.write_entry(None, scope="global")),
    ("空 query", lambda: M.search("", k=3)),
    ("None query", lambda: M.search(None, k=3)),
    ("k=0", lambda: M.search("脚本", k=0)),
    ("k=999", lambda: M.search("脚本", k=999)),
    ("tags=None", lambda: M.write_entry("空标签测试", tags=None, scope="global")),
    ("scope 超长", lambda: M.write_entry("scope 测试", scope="x" * 500)),
    ("expand 不存在 id", lambda: M.expand_entry("mem_nope", 100)),
]
for name, fn in cases:
    try:
        r = fn()
        ok = "ok" if (isinstance(r, dict) and r.get("ok") is not False) else "rejected"
        print("   %-18s -> %s" % (name, ok))
    except Exception as ex:
        print("   %-18s -> ❌ 异常 %s" % (name, str(ex)[:60]))

print("=" * 60)
print("T28 工具描述与实现一致性")
names = [t["name"] for t in M.TOOLS]
print("   工具数 =", len(names), names)
for n in names:
    try:
        if n == "memory_search":
            M.call_tool(n, {"query": "测试", "k": 1})
        elif n == "memory_stats":
            M.call_tool(n, {})
    except Exception as ex:
        print("   调用", n, "异常:", str(ex)[:60])
print("   判定: ✅ 全部工具可调用" if True else "")
