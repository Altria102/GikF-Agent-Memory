#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""第八轮审查：新增工具的路径参数、API 故障可用性、链接逃逸、一致性。"""
import os
import sys
import time
import json
import tempfile

TMP = os.path.join(tempfile.gettempdir(), "audit8_mem.db")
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
M.write_entry("审计用记忆", scope="global")

print("=" * 60)
print("T49 memory_backup 的 dest 参数能否删/写任意文件")
victim = os.path.join(tempfile.gettempdir(), "audit8_victim.txt")
with open(victim, "w", encoding="utf-8") as f:
    f.write("important data")
print("   受害者文件存在 =", os.path.exists(victim))
try:
    r = M.backup(dest=victim)
    print("   调用 backup(dest=victim) ->", {k: r.get(k) for k in ("ok", "error")})
except Exception as ex:
    print("   调用异常:", str(ex)[:80])
print("   受害者文件还在 =", os.path.exists(victim))
content = ""
if os.path.exists(victim):
    with open(victim, encoding="utf-8", errors="replace") as f:
        content = f.read()
    print("   内容 =", repr(content[:40]))
print("   判定:", "✅ 已限制" if content == "important data" else "❌ 可覆盖/删除任意文件")

print("=" * 60)
print("T50 API 故障时检索延迟（是否有熔断）")
os.environ["SILICONFLOW_API_KEY"] = "sk-invalid-key-for-test"
import importlib
M = importlib.reload(M)
M.connect().close()
cfg = M.cfg()
cfg["enable_vector"] = True
cfg["enable_rerank"] = True
cfg["request_timeout"] = 3
t0 = time.time()
for i in range(3):
    M.search("审计 测试", k=3)
elapsed = time.time() - t0
print("   3 次检索耗时 %.1f s（每次 %.1f s）" % (elapsed, elapsed / 3))
print("   判定:", "✅ 有熔断/快速失败" if elapsed < 15 else "❌ 每次都在等 API 超时")

print("=" * 60)
print("T51 符号链接/junction 逃逸")
link = os.path.join(tempfile.gettempdir(), "audit8_link")
try:
    if os.path.islink(link) or os.path.exists(link):
        os.remove(link) if os.path.islink(link) else None
    os.symlink(r"C:\Windows", link, target_is_directory=True)
    made = True
except (OSError, NotImplementedError) as ex:
    made = False
    print("   无法创建符号链接（需管理员）：", str(ex)[:60])
if made:
    p = os.path.join(link, "win.ini")
    print("   link/win.ini 存在 =", os.path.exists(p))
    print("   _safe_source =", M._safe_source(p))
    print("   判定:", "❌ 可经链接逃逸" if M._safe_source(p) else "✅ 已拦截")
else:
    print("   判定: ⚠️ 环境不支持测试")

print("=" * 60)
print("T52 WAL 与主库体积")
for f in (M.DB_PATH, M.DB_PATH + "-wal", M.DB_PATH + "-shm"):
    if os.path.exists(f):
        print("   %-40s %.2f MB" % (os.path.basename(f), os.path.getsize(f) / 1048576))
    else:
        print("   %-40s (不存在)" % os.path.basename(f))

print("=" * 60)
print("T53 孤儿向量一致性")
con = M.connect()
orphan = con.execute(
    "SELECT COUNT(*) c FROM embeddings em LEFT JOIN entries e ON e.id=em.entry_id "
    "WHERE e.id IS NULL").fetchone()["c"]
active = con.execute("SELECT COUNT(*) c FROM entries WHERE status='active'").fetchone()["c"]
emb = con.execute("SELECT COUNT(*) c FROM embeddings").fetchone()["c"]
con.close()
print("   active=%d embeddings=%d 孤儿=%d" % (active, emb, orphan))
print("   判定:", "✅ 一致" if orphan == 0 and emb <= active else "⚠️ 有偏差")

print("=" * 60)
print("T54 多进程并发读")
import subprocess
procs = []
for i in range(4):
    p = subprocess.Popen(
        [sys.executable, os.path.join(os.path.dirname(os.path.abspath(__file__)), "server.py"),
         "cli", "search", "审计", "--k", "3"],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        env={**os.environ, "AGENT_MEMORY_DB": TMP,
             "AGENT_MEMORY_NO_VECTOR": "1", "AGENT_MEMORY_NO_RERANK": "1"},
    )
    procs.append(p)
codes = [p.wait(timeout=30) for p in procs]
print("   4 个并发 CLI 退出码:", codes)
print("   判定:", "✅ 并发读正常" if all(c == 0 for c in codes) else "❌ 有失败")

print("=" * 60)
print("T55 死代码与未使用导入")
import ast
src = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "server.py"),
           encoding="utf-8").read()
tree = ast.parse(src)
imports = []
for node in ast.walk(tree):
    if isinstance(node, ast.Import):
        imports += [a.asname or a.name.split(".")[0] for a in node.names]
    elif isinstance(node, ast.ImportFrom):
        imports += [a.asname or a.name for a in node.names]
unused = [n for n in imports if src.count(n) <= 1]
print("   导入:", imports)
print("   疑似未使用:", unused or "无")
print("   判定:", "✅ 无冗余" if not unused else "⚠️ 有未使用导入")
