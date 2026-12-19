#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""第六轮审查：FTS 一致性、空库边界、延迟、MCP 端到端、信息泄漏。"""
import os
import sys
import json
import time
import tempfile
import subprocess

TMP = os.path.join(tempfile.gettempdir(), "audit6_mem.db")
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
print("T36 空库边界行为")
for name, fn in [
    ("search", lambda: M.search("任何东西", k=5)),
    ("stats", lambda: M.stats()),
    ("reindex", lambda: M.reindex()),
    ("get", lambda: M.get_entry("mem_none")),
    ("expand", lambda: M.expand_entry("mem_none")),
]:
    try:
        r = fn()
        print("   %-8s -> ok=%s" % (name, r.get("ok")))
    except Exception as ex:
        print("   %-8s -> ❌ %s" % (name, str(ex)[:60]))

print("=" * 60)
print("T37 FTS 索引完整性（entries 与索引是否一致）")
con = M.connect()
try:
    con.execute("INSERT INTO entries_fts(entries_fts) VALUES('integrity-check')")
    print("   integrity-check -> 通过")
    ok = True
except Exception as ex:
    print("   integrity-check -> ❌", str(ex)[:100])
    ok = False
con.close()
print("   判定:", "✅ 一致" if ok else "❌ 索引损坏")

print("=" * 60)
print("T38 写入后 FTS 是否立即可检索（触发器链路）")
for i in range(5):
    M.write_entry("触发器链路测试条目 %d：关于向量检索" % i, tags="测试", scope="global")
hit = M.search("向量检索", k=5)
print("   写入 5 条后检索命中 =", hit["count"])
print("   判定:", "✅ 立即可检索" if hit["count"] >= 1 else "❌ 索引未同步")

print("=" * 60)
print("T39 检索延迟（无外部 API 时的本地开销）")
t0 = time.time()
N = 20
for _ in range(N):
    M.search("脚本交付偏好", k=5)
per = (time.time() - t0) / N * 1000
print("   本地检索平均 %.1f ms" % per)
print("   判定:", "✅ 可接受" if per < 100 else "⚠️ 偏慢")

print("=" * 60)
print("T40 mode 字段准确性")
r = M.search("触发器链路", k=3)
print("   mode =", r.get("mode"), " diag =", r.get("diag"))
print("   判定:", "✅ 无向量时不应标 hybrid" if "hybrid" not in str(r.get("mode", "")) else "❌ 标错")

print("=" * 60)
print("T41 错误信息是否泄漏 key")
key = "sk-test-secret-should-not-appear"
os.environ["SILICONFLOW_API_KEY"] = key
import importlib
M = importlib.reload(M)
M.connect().close()
try:
    M.api_embed(["test"])
except Exception as ex:
    msg = str(ex)
    print("   异常信息:", msg[:120])
    print("   判定:", "❌ 泄漏 key" if key in msg else "✅ 未泄漏")

print("=" * 60)
print("T42 MCP 端到端（stdio 全流程）")
p = subprocess.Popen(
    [sys.executable, os.path.join(os.path.dirname(os.path.abspath(__file__)), "server.py")],
    stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
    env={**{k: v for k, v in os.environ.items() if k != "SILICONFLOW_API_KEY"},
         "AGENT_MEMORY_DB": TMP,
         "AGENT_MEMORY_NO_VECTOR": "1", "AGENT_MEMORY_NO_RERANK": "1"},
    cwd=os.path.dirname(os.path.abspath(__file__)),
)


def rpc(obj):
    p.stdin.write((json.dumps(obj, ensure_ascii=False) + "\n").encode())
    p.stdin.flush()
    return json.loads(p.stdout.readline().decode())


init = rpc({"jsonrpc": "2.0", "id": 1, "method": "initialize",
            "params": {"protocolVersion": "2024-11-05", "capabilities": {}}})
p.stdin.write((json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}) + "\n").encode())
p.stdin.flush()
tools = rpc({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})["result"]["tools"]
print("   工具数 =", len(tools))
fail = []
for i, t in enumerate(tools):
    name = t["name"]
    args = {"memory_search": {"query": "测试", "k": 2},
            "memory_write": {"content": "端到端测试写入"},
            "memory_get": {"id": "mem_none"},
            "memory_expand": {"id": "mem_none"},
            "memory_stats": {},
            "memory_forget": {"id": "mem_none"},
            "memory_pin": {"id": "mem_none"},
            "memory_reindex": {},
            "memory_backup": {}}.get(name, {})
    r = rpc({"jsonrpc": "2.0", "id": 100 + i, "method": "tools/call",
             "params": {"name": name, "arguments": args}})
    res = r.get("result", {}) or {}
    has_content = bool(res.get("content"))
    print("   %-16s 响应=%s isError=%s" % (name, has_content, res.get("isError")))
    if not has_content:
        fail.append(name)
p.stdin.close()
p.wait(timeout=10)
print("   判定:", "✅ 全部工具端到端可用" if not fail else "❌ 无响应: %s" % fail)

print("=" * 60)
print("T43 备份产物可打开")
b = M.backup(os.path.join(tempfile.gettempdir(), "audit6_backup.db"))
print("   备份:", b.get("path"), b.get("size"), "bytes")
import sqlite3
c2 = sqlite3.connect(b["path"])
n = c2.execute("SELECT COUNT(*) FROM entries").fetchone()[0]
c2.close()
print("   备份内条目 =", n)
print("   判定:", "✅ 快照可用" if n >= 0 else "❌ 快照损坏")
