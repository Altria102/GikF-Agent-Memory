#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""第九轮审查：真实数据质量、检索召回率、长跑进程、迁移幂等性。"""
import os
import sys
import json
import time
import random
import subprocess

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import server as M  # noqa: E402

M.connect().close()
con = M.connect()
rows = [dict(r) for r in con.execute(
    "SELECT id, content, tags, scope, status FROM entries WHERE status='active'").fetchall()]
con.close()
print("主库活跃条目 =", len(rows))

print("=" * 60)
print("T56 真实数据里的近重复（两两相似度 >= 0.90）")
G = {r["id"]: M.grams(r["content"]) for r in rows}
dups = []
ids = [r["id"] for r in rows]
for i in range(len(ids)):
    for j in range(i + 1, len(ids)):
        s = M.jaccard(G[ids[i]], G[ids[j]])
        if s >= 0.90:
            dups.append((ids[i], ids[j], round(s, 3)))
print("   近重复对 =", len(dups))
for a, b, s in dups[:5]:
    ca = next(r["content"] for r in rows if r["id"] == a)
    cb = next(r["content"] for r in rows if r["id"] == b)
    print("   %.3f  %s" % (s, ca[:40]))
    print("          %s" % cb[:40])
print("   判定:", "✅ 无近重复" if not dups else "⚠️ %d 对近重复" % len(dups))

print("=" * 60)
print("T57 检索召回率 Recall@5（用记忆自身片段做 query）")
random.seed(7)
sample = random.sample(rows, min(20, len(rows)))
hit = 0
misses = []
for r in sample:
    q = r["content"][:30]
    res = M.search(q, k=5, bump=False)
    ids_hit = [it["id"] for it in res.get("items", [])]
    if r["id"] in ids_hit:
        hit += 1
    else:
        misses.append((r["content"][:30], ids_hit[:2]))
print("   Recall@5 = %d/%d = %.0f%%" % (hit, len(sample), hit / len(sample) * 100))
for m in misses[:3]:
    print("   漏召回:", m[0], "-> 返回", m[1])
print("   判定:", "✅ 达标" if hit / len(sample) >= 0.8 else "❌ 低于 80%")

print("=" * 60)
print("T58 混合检索 vs 纯 BM25 的召回对比")
import importlib
os.environ["AGENT_MEMORY_NO_VECTOR"] = "1"
os.environ["AGENT_MEMORY_NO_RERANK"] = "1"
M2 = importlib.reload(M)
M2.connect().close()
hit_kw = 0
for r in sample:
    res = M2.search(r["content"][:30], k=5, bump=False)
    if r["id"] in [it["id"] for it in res.get("items", [])]:
        hit_kw += 1
os.environ.pop("AGENT_MEMORY_NO_VECTOR", None)
os.environ.pop("AGENT_MEMORY_NO_RERANK", None)
print("   纯关键词 Recall@5 = %d/%d" % (hit_kw, len(sample)))
print("   混合   Recall@5 = %d/%d" % (hit, len(sample)))
print("   判定:", "✅ 混合不劣于关键词" if hit >= hit_kw else "⚠️ 混合反而更差")

print("=" * 60)
print("T59 长跑 MCP 进程内存")
try:
    out = subprocess.check_output(
        ["tasklist", "/FI", "IMAGENAME eq python.exe", "/FO", "CSV"],
        text=True, encoding="gbk", errors="replace")
    lines = [l for l in out.splitlines() if "python.exe" in l.lower()]
    print("   python 进程数 =", len(lines))
    for l in lines[:6]:
        parts = [p.strip('"') for p in l.split('","')]
        if len(parts) >= 5:
            print("     pid=%s  mem=%s" % (parts[1], parts[4]))
except Exception as ex:
    print("   读取失败:", str(ex)[:60])

print("=" * 60)
print("T60 import_legacy 幂等性（重复运行是否重复导入）")
con = M.connect()
before = con.execute("SELECT COUNT(*) c FROM entries").fetchone()["c"]
con.close()
import importlib as _il
try:
    mod = _il.import_module("import_legacy")
    n1 = mod.import_entries()
    con = M.connect()
    after = con.execute("SELECT COUNT(*) c FROM entries").fetchone()["c"]
    con.close()
    print("   运行前 %d 条，运行后 %d 条，新增 %d" % (before, after, after - before))
    print("   判定:", "✅ 幂等" if after == before else "⚠️ 重复导入 %d 条" % (after - before))
except Exception as ex:
    print("   运行异常:", str(ex)[:80])

print("=" * 60)
print("T61 审查脚本自检：已知答案的用例")
# 已知：完全相同内容必须判重复；完全不同必须判不重复
a = "这是一条用于自检的独特记忆内容，包含量子纠缠和拓扑绝缘体"
b = "这是一条用于自检的独特记忆内容，包含量子纠缠和拓扑绝缘体"
c = "完全不同的另一条内容，讲的是园艺和土壤酸碱度"
con = M.connect()
r1 = M.find_duplicate(con, a, "global", threshold=0.90)
print("   相同内容 -> dup=%s score=%.3f" % (r1[0] is not None, r1[1]))
# 先写入 a 再测 b
M.write_entry(a, scope="global")
r2 = M.find_duplicate(con, b, "global", threshold=0.90)
r3 = M.find_duplicate(con, c, "global", threshold=0.90)
con.close()
print("   写入后相同 -> dup=%s score=%.3f" % (r2[0] is not None, r2[1]))
print("   完全不同   -> dup=%s score=%.3f" % (r3[0] is not None, r3[1]))
ok = (r2[0] is not None) and (r3[0] is None)
print("   判定:", "✅ 判定逻辑正确" if ok else "❌ 判定逻辑有误")

print("=" * 60)
print("T62 expand 返回长度是否受控")
con = M.connect()
big = con.execute(
    "SELECT id FROM entries WHERE source_path!='' LIMIT 1").fetchone()
con.close()
if big:
    r = M.expand_entry(big["id"], pad=5000)
    n = len(r.get("context") or "")
    print("   最大 pad 下返回 %d 字" % n)
    print("   判定:", "✅ 受控" if n <= 12000 else "⚠️ 偏长")
else:
    print("   无带原文指针的条目，跳过")
