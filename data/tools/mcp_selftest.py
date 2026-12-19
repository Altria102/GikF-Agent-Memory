#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""MCP stdio 自测：模拟客户端完成 initialize → tools/list → tools/call 全流程。"""
import json
import subprocess
import sys
import os

HERE = os.path.dirname(os.path.abspath(__file__))
PY = sys.executable


def main():
    p = subprocess.Popen(
        [PY, os.path.join(HERE, "server.py")],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        cwd=HERE,
    )

    def rpc(obj):
        p.stdin.write((json.dumps(obj, ensure_ascii=False) + "\n").encode("utf-8"))
        p.stdin.flush()
        line = p.stdout.readline()
        if not line:
            err = p.stderr.read().decode("utf-8", "replace")
            raise RuntimeError("no response, stderr=%s" % err[:800])
        return json.loads(line.decode("utf-8"))

    r = rpc({"jsonrpc": "2.0", "id": 1, "method": "initialize",
             "params": {"protocolVersion": "2024-11-05", "capabilities": {},
                        "clientInfo": {"name": "selftest", "version": "0"}}})
    print("[1] initialize ->", r.get("result", {}).get("serverInfo"))

    p.stdin.write((json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}) + "\n").encode())
    p.stdin.flush()

    r = rpc({"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}})
    tools = r["result"]["tools"]
    print("[2] tools/list ->", [t["name"] for t in tools])

    r = rpc({"jsonrpc": "2.0", "id": 3, "method": "tools/call",
             "params": {"name": "memory_search",
                        "arguments": {"query": "Windows 编码 踩坑", "k": 2}}})
    txt = r["result"]["content"][0]["text"]
    print("[3] memory_search ->")
    print(txt[:600])

    r = rpc({"jsonrpc": "2.0", "id": 4, "method": "tools/call",
             "params": {"name": "memory_stats", "arguments": {}}})
    print("[4] memory_stats ->", r["result"]["content"][0]["text"][:300])

    r = rpc({"jsonrpc": "2.0", "id": 5, "method": "tools/call",
             "params": {"name": "memory_write",
                        "arguments": {"content": "自测写入：agent-memory MCP 通道验证通过。",
                                      "tags": "自测", "importance": 1}}})
    print("[5] memory_write ->", r["result"]["content"][0]["text"])

    r = rpc({"jsonrpc": "2.0", "id": 6, "method": "ping", "params": {}})
    print("[6] ping ->", r.get("result"))

    p.stdin.close()
    p.wait(timeout=10)
    print("OK, exit=", p.returncode)


if __name__ == "__main__":
    main()
