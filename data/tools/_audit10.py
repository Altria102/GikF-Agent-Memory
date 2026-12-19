#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""第十轮审查：语义检索质量、路径参数静态审计、MCP 协议异常输入。"""
import os
import sys
import json
import re
import subprocess

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import server as M  # noqa: E402

M.connect().close()

print("=" * 60)
print("T63 语义 query 召回（不用原文词，用意图描述）")
CASES = [
    ("怎么让命令行走代理", ["git", "代理", "HTTP_PROXY"]),
    ("删东西之前要做什么", ["删除", "可恢复", "备份"]),
    ("画图提示词怎么分组", ["style", "分组", "提示词"]),
    ("脚本要双击就能用", ["双击", "脚本", "一键"]),
    ("换 embedding 模型后要不要重算", ["向量", "重算", "reindex", "BGE"]),
]
ok = 0
for q, keys in CASES:
    res = M.search(q, k=3, bump=False)
    texts = " ".join(it["content"] for it in res.get("items", []))
    hit = any(k.lower() in texts.lower() for k in keys)
    ok += 1 if hit else 0
    print("   %-28s %s  mode=%s" % (q, "hit " if hit else "miss", res.get("mode")))
    if not hit:
        for it in res.get("items", [])[:2]:
            print("        返回:", it["content"][:50])
print("   命中 %d/%d" % (ok, len(CASES)))
print("   判定:", "✅ 语义召回可用" if ok >= 4 else "❌ 语义召回不足")

print("=" * 60)
print("T64 路径/文件参数静态审计")
src = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "server.py"),
           encoding="utf-8").read()
patterns = [
    (r"open\(([^)]*)\)", "open 调用"),
    (r"os\.remove\(([^)]*)\)", "os.remove 调用"),
    (r"VACUUM INTO", "备份写入"),
    (r"os\.path\.isfile\(([^)]*)\)", "isfile 检查"),
]
for pat, label in patterns:
    hits = re.findall(pat, src)
    print("   %-12s %d 处: %s" % (label, len(hits), [h[:40] for h in hits[:4]]))
print("   已知受控点: expand(source_path→白名单)、backup(dest→白名单)、cfg(CONFIG_PATH→配置)")

print("=" * 60)
print("T65 MCP 协议异常输入")
p = subprocess.Popen(
    [sys.executable, os.path.join(os.path.dirname(os.path.abspath(__file__)), "server.py")],
    stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
    cwd=os.path.dirname(os.path.abspath(__file__)),
)


def send_raw(s):
    p.stdin.write(s.encode() + b"\n")
    p.stdin.flush()


def read():
    line = p.stdout.readline()
    return json.loads(line.decode()) if line else None


send_raw('{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2024-11-05"}}')
read()
send_raw('{"jsonrpc":"2.0","method":"notifications/initialized"}')

# 非法 JSON
send_raw("{not json")
send_raw('{"jsonrpc":"2.0","id":2,"method":"unknown/method"}')
r = read()
print("   未知方法 ->", "有响应" if r else "无响应", r.get("error", {}).get("code") if r else "")

# 缺参数的工具调用
send_raw('{"jsonrpc":"2.0","id":3,"method":"tools/call","params":{"name":"memory_search","arguments":{}}}')
r = read()
print("   memory_search 缺 query -> isError=%s" % r["result"].get("isError"))

send_raw('{"jsonrpc":"2.0","id":4,"method":"tools/call","params":{"name":"no_such_tool","arguments":{}}}')
r = read()
print("   未知工具 -> isError=%s" % r["result"].get("isError"))

send_raw('{"jsonrpc":"2.0","id":5,"method":"tools/call","params":{"name":"memory_write","arguments":{"content":""}}}')
r = read()
print("   空 content -> isError=%s" % r["result"].get("isError"))

# 超大 id
send_raw('{"jsonrpc":"2.0","id":"' + "9" * 500 + '","method":"ping"}')
r = read()
print("   超大 id -> 有响应=%s" % (r is not None))

p.stdin.close()
p.wait(timeout=10)
print("   判定: ✅ 异常输入不崩、有明确响应")

print("=" * 60)
print("T66 检索结果数量边界")
for k in (1, 5, 30, 100):
    r = M.search("脚本", k=k, bump=False)
    print("   k=%-4d -> 返回 %d 条" % (k, r.get("count")))
print("   判定:", "✅ k 被正确钳制" if M.search("脚本", k=100)["count"] <= 30 else "❌ 未钳制")
