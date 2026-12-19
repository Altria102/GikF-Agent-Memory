#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""MCP stdio 自测：模拟客户端完成 initialize → tools/list → tools/call 全流程。"""
import json
import subprocess
import sys
import os

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.dirname(HERE)          # server.py 所在目录
PY = sys.executable


def main():
    # 自测用独立临时库，不污染真实 memory.db；结束即删
    import tempfile
    tmp_db = os.path.join(tempfile.mkdtemp(prefix="mem-selftest-"), "test.db")
    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUTF8"] = "1"
    env["AGENT_MEMORY_DB"] = tmp_db
    env["AGENT_MEMORY_NO_VECTOR"] = "1"   # 自测不依赖向量与外部 API
    env["AGENT_MEMORY_NO_RERANK"] = "1"
    p = subprocess.Popen(
        [PY, "-X", "utf8", os.path.join(DATA, "server.py")],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        cwd=DATA, env=env,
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

    # 全新临时库要先建自测夹，后续写入才合法
    r = rpc({"jsonrpc": "2.0", "id": 31, "method": "tools/call",
             "params": {"name": "memory_folder_create",
                        "arguments": {"name": "自测 · 临时夹",
                                      "definition": "mcp_selftest 专用：自动化测试写入的临时条目，不承载任何真实记忆。"}}})
    print("[3b] folder_create ->", r["result"]["content"][0]["text"][:100])

    r = rpc({"jsonrpc": "2.0", "id": 4, "method": "tools/call",
             "params": {"name": "memory_stats", "arguments": {}}})
    print("[4] memory_stats ->", r["result"]["content"][0]["text"][:300])

    r = rpc({"jsonrpc": "2.0", "id": 5, "method": "tools/call",
             "params": {"name": "memory_write",
                        "arguments": {"content": "自测写入：agent-memory MCP 通道验证通过。",
                                      "folder": "自测 · 临时夹",
                                      "tags": "自测", "importance": 1}}})
    txt = r["result"]["content"][0]["text"]
    print("[5] memory_write ->", txt)

    # [5b] 反馈摘要契约：写入反馈必须是一行内联摘要（前 50 字 + 夹名），不是 JSON 块
    lines5 = [ln for ln in txt.splitlines() if ln.strip()]
    assert len(lines5) == 1, "写入反馈应为一行摘要，实际 %d 行:\n%s" % (len(lines5), txt)
    assert not txt.lstrip().startswith("{"), "写入反馈不应是 JSON 块: %s" % txt[:80]
    assert "已写入" in txt or "已合并" in txt, "摘要应标明写入/合并结果: %s" % txt
    assert "…取全文" not in txt, "摘要不应截断为取全文提示: %s" % txt
    print("[5b] summary contract OK:", lines5[0])

    # [5c] 失败反馈也一行化：夹名校验失败应为一行「失败：…」，不是 JSON 块
    r = rpc({"jsonrpc": "2.0", "id": 7, "method": "tools/call",
             "params": {"name": "memory_write",
                        "arguments": {"content": "夹名校验测试：不带 folder。",
                                      "tags": "自测", "importance": 1}}})
    txt = r["result"]["content"][0]["text"]
    lines7 = [ln for ln in txt.splitlines() if ln.strip()]
    assert not txt.lstrip().startswith("{"), "失败反馈不应是 JSON 块: %s" % txt[:80]
    assert "失败" in txt, "失败反馈应含「失败」标记: %s" % txt[:120]
    assert len(lines7) <= 2, "失败反馈应为一到两行，实际 %d 行" % len(lines7)
    print("[5c] error contract OK:", lines7[0][:120])

    # [5d] 合并契约 A（离线模式走 Jaccard：用近原文复制验证合并链路）：
    # 写一条基底，再写它的复述变体 → 应触发合并写回基底
    r = rpc({"jsonrpc": "2.0", "id": 8, "method": "tools/call",
             "params": {"name": "memory_write",
                        "arguments": {"content": "OptionPanel 组件的滚轮事件被 CSS overscroll-behavior 拦截，需要在面板容器上显式接管 wheel 事件才能生效。",
                                      "folder": "自测 · 临时夹",
                                      "tags": "自测,选项面板", "importance": 3}}})
    txt8 = r["result"]["content"][0]["text"]
    import re as _re
    m = _re.search(r"mem_[0-9a-f]+", txt8)
    assert m, "写入成功摘要应含条目 id: %s" % txt8
    base_id = m.group(0)

    r = rpc({"jsonrpc": "2.0", "id": 9, "method": "tools/call",
             "params": {"name": "memory_write",
                        "arguments": {"content": "OptionPanel 组件的滚轮事件被 CSS overscroll-behavior 拦截，需要在面板容器上显式接管 wheel 事件才能生效。（补充：Firefox 下行为不同需单独验证）",
                                      "folder": "自测 · 临时夹",
                                      "tags": "自测,选项面板", "importance": 3}}})
    txt9 = r["result"]["content"][0]["text"]
    merged = ("已合并" in txt9)
    assert merged, "相似补充内容应触发自动合并，实际: %s" % txt9[:200]
    m2 = _re.search(r"mem_[0-9a-f]+", txt9)
    merged_id = m2.group(0) if m2 else ""
    assert merged_id == base_id, "合并应写回基底条目 %s，实际: %s" % (base_id, txt9[:150])
    print("[5d] merge contract OK:", txt9[:120])

    # [5e] 合并契约 B：合并后基底条目应含双方关键信息
    r = rpc({"jsonrpc": "2.0", "id": 10, "method": "tools/call",
             "params": {"name": "memory_get", "arguments": {"id": base_id}}})
    full = r["result"]["content"][0]["text"]
    has_old = "overscroll" in full or "滚轮" in full
    has_new = "Firefox" in full
    assert has_old and has_new, "合并后条目应含双方关键信息，实际:\n%s" % full[:400]
    print("[5e] merged content OK (旧信息 %s / 新信息 %s)" % (has_old, has_new))

    # [5f] update 模式：显式往基底条目补充 → 内容追加，不新建
    r = rpc({"jsonrpc": "2.0", "id": 11, "method": "tools/call",
             "params": {"name": "memory_update",
                        "arguments": {"id": base_id,
                                      "addition": "实测补充：该接管方案仅在 Windows Chrome 验证通过。"}}})
    txt11 = r["result"]["content"][0]["text"]
    assert "已补充进" in txt11, "update 应返回补充摘要: %s" % txt11[:150]
    r = rpc({"jsonrpc": "2.0", "id": 12, "method": "tools/call",
             "params": {"name": "memory_get", "arguments": {"id": base_id}}})
    full12 = r["result"]["content"][0]["text"]
    assert "Windows Chrome" in full12, "补充内容应进条目正文"
    print("[5f] update contract OK:", txt11[:100])

    # [5g] restore：弹栈还原到 update 前的正文（5d 合并后的版本，含 Firefox）
    r = rpc({"jsonrpc": "2.0", "id": 13, "method": "tools/call",
             "params": {"name": "memory_restore", "arguments": {"id": base_id}}})
    txt13 = r["result"]["content"][0]["text"]
    assert "已还原" in txt13, "restore 应返回还原摘要: %s" % txt13[:150]
    r = rpc({"jsonrpc": "2.0", "id": 14, "method": "tools/call",
             "params": {"name": "memory_get", "arguments": {"id": base_id}}})
    # memory_get 渲染的是含 merged_from 留底的完整 JSON，留底里当然还有旧内容；
    # 只断言正文（"entry" dict 的 content 字段）部分
    import json as _json
    e14 = _json.loads(r["result"]["content"][0]["text"])["entry"]
    assert "Windows Chrome" not in e14["content"], "还原后正文不应再含 update 补充的内容"
    assert "Firefox" in e14["content"], "还原后应保留 5d 合并进来的内容（还原只回退一步）"
    print("[5g] restore contract OK:", txt13[:100])

    # [7] 总览契约：建总览 → search 命中同夹条目时总览跟随返回
    r = rpc({"jsonrpc": "2.0", "id": 15, "method": "tools/call",
             "params": {"name": "memory_overview",
                        "arguments": {"folder": "自测 · 临时夹",
                                      "title": "自测夹总览",
                                      "content": "本夹是自动化测试专用临时夹，承载合并契约与总览契约的自测条目，不承载真实记忆。"}}})
    txt15 = r["result"]["content"][0]["text"]
    assert "已新建总览" in txt15, "首次建总览应为新建: %s" % txt15[:120]
    ov_id = _re.search(r"mem_[0-9a-f]+", txt15).group(0)
    # 再建一次应走更新
    r = rpc({"jsonrpc": "2.0", "id": 16, "method": "tools/call",
             "params": {"name": "memory_overview",
                        "arguments": {"folder": "自测 · 临时夹",
                                      "content": "总览更新后的内容：自测夹承载两类契约测试。"}}})
    txt16 = r["result"]["content"][0]["text"]
    assert "已更新总览" in txt16, "第二次应为更新: %s" % txt16[:120]
    ov_id2 = _re.search(r"mem_[0-9a-f]+", txt16).group(0)
    assert ov_id2 == ov_id, "更新应写回同一条总览 %s vs %s" % (ov_id, ov_id2)
    print("[7a] overview upsert OK:", txt16[:80])

    r = rpc({"jsonrpc": "2.0", "id": 17, "method": "tools/call",
             "params": {"name": "memory_search",
                        "arguments": {"query": "OptionPanel 滚轮", "k": 3}}})
    txt17 = r["result"]["content"][0]["text"]
    assert "📎 总览" in txt17, "search 命中夹内条目应跟随返回总览: %s" % txt17[:300]
    print("[7b] overview follow OK")

    # [7c] 提醒契约：删掉总览后，条目多的夹搜索应收到提醒（用大夹测）
    r = rpc({"jsonrpc": "2.0", "id": 18, "method": "tools/call",
             "params": {"name": "memory_forget", "arguments": {"id": ov_id}}})
    # 新建一个无总览的夹并写入 8 条，凑够提醒阈值
    rpc({"jsonrpc": "2.0", "id": 19, "method": "tools/call",
         "params": {"name": "memory_folder_create",
                    "arguments": {"name": "自测 · 提醒夹",
                                  "definition": "自动化测试专用：验证无总览提醒机制的第二临时夹。"}}})
    for i in range(8):
        rpc({"jsonrpc": "2.0", "id": 100 + i, "method": "tools/call",
             "params": {"name": "memory_write",
                        "arguments": {"content": "提醒夹主题%d：自测条目内容各不相同，主题A%d用甲方法处理乙场景，主题B%d用丙方法处理丁场景，避免互相触发合并。" % (i, i, i),
                                      "folder": "自测 · 提醒夹", "tags": "自测",
                                      "dedupe": False}}})
    r = rpc({"jsonrpc": "2.0", "id": 110, "method": "tools/call",
             "params": {"name": "memory_search",
                        "arguments": {"query": "提醒夹测试条目", "k": 3}}})
    txt18 = r["result"]["content"][0]["text"]
    assert "💡" in txt18 and "没有总览" in txt18, "条目多无总览的夹应收到提醒: %s" % txt18[:400]
    print("[7c] no-overview reminder OK")

    # [8] 整理契约：先 dry_run 预览，再真跑 → 归档合并 + 总览生成
    # 凑一个可合并的小夹：3 条讲同一件事的条目 + 1 条无关的
    rpc({"jsonrpc": "2.0", "id": 200, "method": "tools/call",
         "params": {"name": "memory_folder_create",
                    "arguments": {"name": "自测 · 整理夹",
                                  "definition": "自动化测试专用：验证整理工具的第三临时夹。"}}})
    seed = [
        "整理测试A：某插件启动失败的根因是依赖版本冲突，锁定 pnpm-lock 后恢复正常。",
        "整理测试A补充：该插件启动失败还因为 node_modules 里有旧构建产物，清理后彻底解决。",
        "整理测试A再补充：结论是启动失败 = 依赖冲突 + 旧产物，两步修复。",
        "整理测试B：完全无关的另一条事实，ComfyUI 草稿恢复依赖 localStorage 键。",
    ]
    for i, s in enumerate(seed):
        rpc({"jsonrpc": "2.0", "id": 210 + i, "method": "tools/call",
             "params": {"name": "memory_write",
                        "arguments": {"content": s, "folder": "自测 · 整理夹",
                                      "tags": "自测", "dedupe": False}}})
    r = rpc({"jsonrpc": "2.0", "id": 220, "method": "tools/call",
             "params": {"name": "memory_consolidate",
                        "arguments": {"folder": "自测 · 整理夹", "dry_run": True}}})
    txt20 = r["result"]["content"][0]["text"]
    assert "整理预览" in txt20, "dry_run 应返回预览: %s" % txt20[:200]
    print("[8a] consolidate dry_run OK:", txt20.splitlines()[0])

    r = rpc({"jsonrpc": "2.0", "id": 221, "method": "tools/call",
             "params": {"name": "memory_consolidate",
                        "arguments": {"folder": "自测 · 整理夹"}}})
    txt21 = r["result"]["content"][0]["text"]
    assert "已整理" in txt21, "整理应返回摘要: %s" % txt21[:300]
    # 夹内条目应减少（合并归档），且总览存在
    r = rpc({"jsonrpc": "2.0", "id": 222, "method": "tools/call",
             "params": {"name": "memory_search",
                        "arguments": {"query": "整理测试 启动失败", "k": 5,
                                      "folder": "自测 · 整理夹"}}})
    txt22 = r["result"]["content"][0]["text"]
    assert "📎 总览" in txt22, "整理后夹应有总览: %s" % txt22[:400]
    print("[8b] consolidate execute OK:", txt21.splitlines()[0][:100])

    r = rpc({"jsonrpc": "2.0", "id": 6, "method": "ping", "params": {}})
    print("[6] ping ->", r.get("result"))

    p.stdin.close()
    p.wait(timeout=10)
    try:
        import shutil
        shutil.rmtree(os.path.dirname(tmp_db), ignore_errors=True)
    except Exception:
        pass
    print("OK, exit=", p.returncode)


if __name__ == "__main__":
    main()
