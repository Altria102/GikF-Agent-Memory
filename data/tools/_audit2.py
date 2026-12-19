#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""第二轮补充验证：确认修复没有误伤正常功能。"""
import os
import sys
import tempfile

TMP = os.path.join(tempfile.gettempdir(), "audit2_mem.db")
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
print("T9 白名单内路径仍可读（不能误伤）")
p = os.path.expanduser("~/.dsh/memories/dsh-memory/global/facts.md")
r = M.write_entry("白名单内文件回读测试", source_path=p, char_start=0, char_end=100,
                  scope="global")
res = M.expand_entry(r["id"], pad=100)
print("   path =", p)
print("   exists =", os.path.isfile(p), " 返回长度 =", len(res.get("context") or ""))
print("   判定:", "✅ 正常可读" if res.get("context") else "❌ 误伤")

print("=" * 60)
print("T10 白名单外路径被拒")
for bad in [r"C:\Windows\System32\drivers\etc\hosts",
            r"C:\Users\altria\.ssh\id_rsa",
            r"\\?\C:\Windows\win.ini"]:
    rr = M.write_entry("越权读取测试", source_path=bad, scope="global")
    rs = M.expand_entry(rr["id"], pad=50)
    print("   %-45s -> %s" % (bad[:45],
                              "❌ 读到 %d 字" % len(rs.get("context") or "")
                              if rs.get("context") else "✅ 拒绝"))

print("=" * 60)
print("T11 大文件 expand（超过 20MB 上限应拒绝）")
big = os.path.join(tempfile.gettempdir(), "big_audit.txt")
with open(big, "w", encoding="utf-8") as f:
    f.write("x" * (21 * 1024 * 1024))
rr = M.write_entry("大文件测试", source_path=big, char_start=0, char_end=10, scope="global")
rs = M.expand_entry(rr["id"], pad=100)
print("   文件 21MB，返回:", rs.get("error") or ("%d 字" % len(rs.get("context") or "")))
print("   判定:", "✅ 拒绝" if rs.get("error") else "❌ 未拦截")
os.remove(big)

print("=" * 60)
print("T12 content 超长截断是否生效")
r = M.write_entry("长" * 50000, scope="global")
e = M.get_entry(r["id"])["entry"]
print("   写入 50000 字，库内 =", len(e["content"]), "字")
print("   notes =", r.get("notes"))
print("   判定:", "✅ 已截断到 8000" if len(e["content"]) <= 8000 else "❌ 未截断")

print("=" * 60)
print("T13 pad 上限（用 >5000 字的文件）")
p2 = os.path.join(os.path.dirname(os.path.abspath(__file__)), "server.py")
rr = M.write_entry("pad 上限测试", source_path=p2, char_start=100, char_end=200, scope="global")
rs = M.expand_entry(rr["id"], pad=10 ** 9)
ctx = rs.get("context") or ""
print("   pad=10^9，返回", len(ctx), "字（应为 200 + 2×5000 = 10200 以内）")
print("   判定:", "✅ 受限" if len(ctx) <= 10300 else "❌ 未限制")

print("=" * 60)
print("T14 换模型后 query 缓存隔离（静态检查）")
import inspect
src = inspect.getsource(M.embed_query)
print("   缓存键含模型名:", "cfg()[\"embed_model\"]" in src or "embed_model" in src)

print("=" * 60)
print("T15 近重复阈值边界")
a = "用户在 Windows 上偏好一键脚本"
b = "用户在 Windows 上偏好一键脚本，并要求删除前先备份"
r1 = M.write_entry(a, scope="global")
r2 = M.write_entry(b, scope="global")
print("   短句追加信息 deduped =", r2.get("deduped"), "（期望 False：相似但不同）")
c = "用户在 Windows 上偏好一键脚本。"
r3 = M.write_entry(c, scope="global")
print("   仅标点差异 deduped =", r3.get("deduped"), "（期望 True）")
