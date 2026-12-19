#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""第二轮审查：用临时 DB 实测攻击面，不污染主库、不调外部 API。"""
import os
import sys
import json
import tempfile

TMP = os.path.join(tempfile.gettempdir(), "audit_mem.db")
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
print("T1 任意文件读取：memory_write 带 source_path + memory_expand")
r = M.write_entry("一条普通记忆", source_path=r"C:\Windows\win.ini", scope="global")
res = M.expand_entry(r["id"], pad=200)
ctx = res.get("context") or ""
print("   context 返回长度 =", len(ctx))
print("   首 100 字 =", repr(ctx[:100]))
print("   判定:", "❌ 可读任意文件" if ctx.strip() else "✅ 已阻止")

print("=" * 60)
print("T2 合并丢新事实：相似内容二次写入")
a = "用户偏好双击即用的 Windows 脚本，并希望直接拿到可粘贴的完整成品"
b = "用户偏好双击即用的 Windows 脚本，并希望直接拿到可粘贴的完整成品，另外要求标明粘贴位置"
r1 = M.write_entry(a, tags="偏好", scope="global")
r2 = M.write_entry(b, tags="偏好", scope="global")
eid = r2["id"]
ent = M.get_entry(eid)["entry"]
print("   第二条 deduped =", r2.get("deduped"))
print("   库内 content =", ent["content"][:80])
print("   merged_from 含新信息 =", "标明粘贴位置" in (ent["merged_from"] or ""))
hit = M.search("标明粘贴位置", k=5, scope="global")
print("   新信息能否被检索到 =", "标明粘贴位置" in json.dumps(hit, ensure_ascii=False))
print("   判定:", "✅ 新信息可检索" if "标明粘贴位置" in json.dumps(hit, ensure_ascii=False) else "❌ 新信息被吞")

print("=" * 60)
print("T3 pad 无上限：expand(pad=10^9)")
r3 = M.write_entry("另一条记忆用于测 pad", source_path=os.path.abspath(__file__),
                   char_start=0, char_end=50, scope="global")
res3 = M.expand_entry(r3["id"], pad=10 ** 9)
print("   返回长度 =", len(res3.get("context") or ""), "（文件本身长度约",
      len(open(os.path.abspath(__file__), encoding="utf-8").read()), "）")
print("   判定:", "❌ 可整文件灌入上下文" if len(res3.get("context") or "") > 20000 else "✅ 有上限")

print("=" * 60)
print("T4 超长 content / query 无上限")
big = "长" * 50000
r4 = M.write_entry(big, scope="global")
print("   50000 字写入 =", "接受" if r4.get("ok") else "拒绝")
q = "查询" * 5000
try:
    r5 = M.search(q, k=3, scope="global")
    print("   10000 字 query 检索 =", "接受", "命中", r5.get("count"))
except Exception as ex:
    print("   query 异常:", ex)

print("=" * 60)
print("T5 标签通配符注入：tags 含 % 或 _")
r6 = M.write_entry("通配符测试记忆", tags="%", scope="global")
h = M.search("测试", k=5, tags="%", scope="global")
print("   tags=% 检索命中 =", h.get("count"), "（若命中全部说明通配符未转义）")
print("   判定:", "❌ 通配符注入" if h.get("count", 0) > 1 else "✅ 已转义")

print("=" * 60)
print("T6 归档后孤儿向量")
M.forget(r["id"])
con = M.connect()
n_emb = con.execute("SELECT COUNT(*) c FROM embeddings").fetchone()["c"]
n_act = con.execute("SELECT COUNT(*) c FROM entries WHERE status='active'").fetchone()["c"]
con.close()
print("   活跃条目 =", n_act, " 向量行 =", n_emb)
print("   判定:", "❌ 有孤儿" if n_emb > n_act else "✅ 无孤儿")

print("=" * 60)
print("T7 SQL 注入尝试（scope / query）")
try:
    M.search("'; DROP TABLE entries;--", k=3)
    con = M.connect()
    ok = con.execute("SELECT COUNT(*) c FROM entries").fetchone()["c"] > 0
    con.close()
    print("   表存活 =", ok, "判定:", "✅ 参数化安全" if ok else "❌ 被注入")
except Exception as ex:
    print("   异常（表应仍在）:", str(ex)[:100])

print("=" * 60)
print("T8 FTS 特殊字符 query")
for q in ['"', "*", "AND", "NEAR(", "a" * 500]:
    try:
        r = M.search(q, k=2)
        print("   query=%r -> ok count=%s" % (q[:20], r.get("count")))
    except Exception as ex:
        print("   query=%r -> ❌ 异常 %s" % (q[:20], str(ex)[:80]))
