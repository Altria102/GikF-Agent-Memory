#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""第七轮审查：规模压力——批量写入、检索延迟、内存、索引体积。"""
import os
import sys
import time
import random
import tempfile
import sqlite3

TMP = os.path.join(tempfile.gettempdir(), "audit7_mem.db")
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

WORDS = ["脚本", "路径", "代理", "提示词", "模型", "配置", "沙箱", "端口", "编码", "备份",
         "删除", "安装", "启动", "日志", "缓存", "权限", "网络", "文件", "目录", "版本"]
N = 2000

print("=" * 60)
print("T44 批量写入 %d 条（含去重扫描）" % N)
random.seed(42)
t0 = time.time()
slow = 0
for i in range(N):
    s = "".join(random.sample(WORDS, 6))
    t1 = time.time()
    M.write_entry("压力测试条目 %04d：%s 的相关经验记录" % (i, s),
                  tags="压测", scope="global", dedupe=True)
    if time.time() - t1 > 0.2:
        slow += 1
elapsed = time.time() - t0
print("   总耗时 %.1f s，平均 %.1f ms/条，慢写(>200ms) %d 次" % (
    elapsed, elapsed / N * 1000, slow))
print("   判定:", "✅ 可接受" if elapsed / N < 0.05 else "❌ 写入过慢，需优化去重")

print("=" * 60)
print("T45 规模下的检索延迟")
for q in ["脚本 代理", "提示词 模型 配置", "备份 删除"]:
    t0 = time.time()
    r = M.search(q, k=6)
    print("   %-18s %.1f ms  命中 %d  mode=%s" % (
        q, (time.time() - t0) * 1000, r["count"], r.get("mode")))
print("   判定:", "✅ 可接受" if (time.time() - t0) < 1 else "⚠️ 偏慢")

print("=" * 60)
print("T46 内存占用")
try:
    import resource
    rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0
    print("   RSS = %.0f MB" % rss)
except Exception:
    import psutil
    print("   RSS = %.0f MB" % (psutil.Process().memory_info().rss / 1048576))

print("=" * 60)
print("T47 索引与库体积")
con = sqlite3.connect(TMP)
for t in ("entries", "entries_fts_data", "embeddings"):
    try:
        n = con.execute("SELECT COUNT(*) FROM %s" % t).fetchone()[0]
        print("   %-16s rows=%d" % (t, n))
    except Exception as ex:
        print("   %-16s %s" % (t, ex))
con.close()
print("   db 文件 %.1f MB" % (os.path.getsize(TMP) / 1048576))

print("=" * 60)
print("T48 去重扫描上限是否影响精度（3000 条窗口外的重复）")
a = M.write_entry("很早以前的一条独特记忆：量子计算调试经验", scope="global")
# 再写 3200 条把它挤出扫描窗口
for i in range(3200):
    M.write_entry("窗口填充 %04d：常规记录" % i, scope="global", dedupe=False)
b = M.write_entry("很早以前的一条独特记忆：量子计算调试经验", scope="global")
print("   原条目:", a["id"], " 重复写入 deduped =", b.get("deduped"))
print("   判定:", "⚠️ 窗口外重复未被识别" if not b.get("deduped") else "✅ 仍能识别")
