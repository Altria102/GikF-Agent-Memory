#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""诊断一次检索的分数来源。"""
import os
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import server as M  # noqa: E402

M.connect().close()
q = "换模型后要不要重算向量"
TARGET = "mem_84d7faadda2ca98e"   # BGE-M3 记忆
NOISE = "mem_6f48e025c7e492a4"    # 正则记忆

rows, chans = M.bm25_channels(q, 40, None, None, False)
print("通道: fts=%d like=%d tag=%d" % (
    len(chans["fts"]), len(chans["like"]), len(chans["tag"])))
for name in ("fts", "like"):
    lst = chans[name]
    print("  %s 里目标=%s 噪声=%s" % (
        name, TARGET in lst, NOISE in lst))

qvec = M.embed_query(q)
vs = M.vector_search(qvec, 40, None)
vmap = dict(vs)
print("向量: 目标分数=%s 噪声分数=%s" % (
    round(vmap.get(TARGET, 0), 4), round(vmap.get(NOISE, 0), 4)))
print("向量 top5:", [(i[:12], round(s, 3)) for i, s in vs[:5]])

cand = list(dict.fromkeys(chans["fts"] + chans["like"] + chans["tag"] + [i for i, _ in vs]))
docs = [rows[i]["content"] if i in rows else "" for i in cand[:15]]
# 补齐 rows
con = M.connect()
for i in cand[:15]:
    if i not in rows:
        r = con.execute("SELECT * FROM entries WHERE id=?", (i,)).fetchone()
        if r:
            rows[i] = dict(r)
con.close()
docs = [rows[i]["content"] for i in cand[:15] if i in rows]
ids = [i for i in cand[:15] if i in rows]
res = M.api_rerank(q, docs, len(docs))
rmap = {ids[idx]: sc for idx, sc in res if idx < len(ids)}
print("rerank: 目标=%s 噪声=%s" % (
    round(rmap.get(TARGET, 0), 4), round(rmap.get(NOISE, 0), 4)))
print("rerank top3:", [(i[:12], round(rmap.get(i, 0), 3)) for i in ids[:3]])
