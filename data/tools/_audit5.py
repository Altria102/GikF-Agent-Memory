#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""第五轮审查：配置生命周期、并发原子性、损坏恢复、数据安全。"""
import os
import sys
import json
import time
import shutil
import sqlite3
import tempfile
import threading

TMP = os.path.join(tempfile.gettempdir(), "audit5_mem.db")
CFG = os.path.join(tempfile.gettempdir(), "audit5_cfg.json")
for suf in ("", "-wal", "-shm"):
    try:
        os.remove(TMP + suf)
    except OSError:
        pass
try:
    os.remove(CFG)
except OSError:
    pass

with open(CFG, "w", encoding="utf-8") as f:
    json.dump({"api_key": "k1", "base_url": "https://api.siliconflow.cn/v1",
               "embed_model": "BAAI/bge-m3", "enable_vector": False,
               "enable_rerank": False}, f)

os.environ["AGENT_MEMORY_DB"] = TMP
os.environ["AGENT_MEMORY_CONFIG"] = CFG
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import server as M  # noqa: E402

M.connect().close()

print("=" * 60)
print("T29 配置热重载：改配置文件后是否生效")
m1 = M.cfg()["embed_model"]
with open(CFG, "w", encoding="utf-8") as f:
    json.dump({"api_key": "k1", "base_url": "https://api.siliconflow.cn/v1",
               "embed_model": "BAAI/bge-large-zh-v1.5", "enable_vector": False,
               "enable_rerank": False}, f)
time.sleep(0.05)
m2 = M.cfg()["embed_model"]
print("   改前 %s -> 改后 %s" % (m1, m2))
print("   判定:", "✅ 热重载" if m2 != m1 else "❌ 需重启进程")

print("=" * 60)
print("T30 并发写原子性：两线程同时写相同内容")
content = "并发写入测试：用户偏好先备份再删除"
results = []


def worker():
    try:
        results.append(M.write_entry(content, scope="global"))
    except Exception as ex:
        results.append({"ok": False, "error": str(ex)[:80]})


ts = [threading.Thread(target=worker) for _ in range(4)]
for t in ts:
    t.start()
for t in ts:
    t.join()
con = M.connect()
n = con.execute("SELECT COUNT(*) c FROM entries WHERE content LIKE '并发写入测试%'").fetchone()["c"]
con.close()
print("   4 个并发写入 -> 库内 %d 条" % n)
print("   判定:", "✅ 只写一条" if n == 1 else "❌ 产生 %d 条重复" % n)

print("=" * 60)
print("T31 数据库损坏时的行为")
bad = os.path.join(tempfile.gettempdir(), "audit5_bad.db")
with open(bad, "wb") as f:
    f.write(b"not a sqlite database" * 100)
os.environ["AGENT_MEMORY_DB"] = bad
import importlib
M2 = importlib.reload(M)
try:
    M2.connect().close()
    print("   判定: ❌ 损坏文件被静默接受")
except Exception as ex:
    msg = str(ex)[:80]
    print("   抛出:", type(ex).__name__, msg)
    print("   判定:", "✅ 报错清晰" if "not a database" in msg or "malformed" in msg else "⚠️ 报错不明确")
os.environ["AGENT_MEMORY_DB"] = TMP
M2 = importlib.reload(M)

print("=" * 60)
print("T32 备份能力")
names = [t["name"] for t in M.TOOLS]
print("   工具:", names)
print("   判定:", "✅ 有备份工具" if any("backup" in n or "export" in n for n in names) else "❌ 无备份/导出，单文件损坏即全丢")

print("=" * 60)
print("T33 importance 越界一致性")
r = M.write_entry("重要度越界测试", importance=99, scope="global")
e = M.get_entry(r["id"])["entry"]
print("   写入 importance=99 -> 库内", e["importance"])
print("   判定:", "⚠️ 存储未归一化（打分时才 clamp）" if e["importance"] > 10 else "✅ 已归一化")

print("=" * 60)
print("T34 时间字段一致性")
r = M.write_entry("时间测试", scope="global")
e = M.get_entry(r["id"])["entry"]
print("   created_at =", e["created_at"], "（UTC）")
print("   age_days =", M.age_days(e["created_at"]))
print("   判定:", "✅ UTC 一致" if e["created_at"].endswith("+00:00") else "⚠️ 时区不一致")

print("=" * 60)
print("T35 重复调用幂等性：同一 forget 调两次")
r = M.write_entry("幂等测试", scope="global")
a = M.forget(r["id"])
b = M.forget(r["id"])
print("   第一次 ok=%s 第二次 ok=%s" % (a.get("ok"), b.get("ok")))
print("   判定:", "✅ 幂等" if a.get("ok") and not b.get("ok") else "⚠️ 语义不一致")
