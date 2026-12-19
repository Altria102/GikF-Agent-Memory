---
name: verify-agent-memory-panel
description: 驱动 DSH 主窗口里的记忆库面板（agent-memory-panel 插件）做 UI 回归验证：打开面板、切夹、搜索、截图留证。改面板 UI（client.js）前后用它拍 before/after 对照。
description_zh: 记忆库面板 UI 回归验证。
description_en: UI regression for the agent-memory panel inside the DSH desktop window.
category: verification
version: 1.0.0
author: GikF-Agent-Memory
---

# verify-agent-memory-panel

面板宿主是 **DSH 桌面客户端**（Electron，无独立 Web 直连通道——`http://127.0.0.1:52468` 有 401 token 门禁，浏览器自动化不可用）。驱动方式：**CUA（computer-use）读无障碍树 + 元素操作 + 截图**，Level 4（不打扰用户）即可完成全部验证。

## Launch（准备面板）

面板寄宿在 DSH 主窗口里，无需单独启动：

1. `cua.getApp('F:\\【Deepseek Har】\\DeepSeek Harness.exe')` → `app.getWindows()` 取主窗口（标题含「DeepSeek Harness」，2560×1392）。
2. 读树（`getAccessibilityTree({ maxElements: 800, maxDepth: 20 })`）确认侧边栏有 Button「记忆库」。
3. `win.invoke('<记忆库按钮 elementId>')` 打开面板。面板已打开的判据：树里出现 Text「240 条 · 353 次命中」格式的统计行（数字随库变化）与 Edit「搜索记忆内容或标签」。

**Doctor（一键健康检查，只读）**：树里同时存在①统计行 Text ②搜索 Edit ③左栏 Button「全部记忆」→ 三者齐 = 面板活着。CSP 401 或找不到按钮 = 面板未加载，先确认插件注册再继续。

## Drive（已验证的操作配方，元素 id 必须从当次树读取，禁止复用旧 id）

| 动作 | 配方 | 成功判据 |
|---|---|---|
| 打开面板 | 树里找 Button「记忆库」→ invoke | 统计行 + 搜索框出现 |
| 切夹 | Button「<夹短名> <条数>」（如「插件与皮肤 32」）→ invoke | 列表头出现「<夹全名> · N 条」 |
| 搜索 | Edit「搜索记忆内容或标签」→ setValue(id, 词) | 树里出现命中高亮 Text（词本身） |
| 清空搜索 | 同一 Edit → setValue(id, '') | Edit value 回空 |
| 全部记忆 | Button「全部记忆最新 N」→ invoke | 列表头「全部记忆 · N 条」 |

注意：每次 invoke/setValue 前必须**当轮重新 getAccessibilityTree**（旧 id 会 INVALID_ELEMENT）。树很大（整个 DSH DOM），maxElements 800 / maxDepth 20 足够覆盖面板，别开太大（5000/40 会 60s 超时）。

## Evidence（截图留证）

- 每个验证动作后 `win.getScreenshot()`，把截图文件复制到本目录 `evidence/`：
  - `before-panel-overview.png` / `after-panel-overview.png` — 全部记忆视图
  - `before-folder-plugins.png` / `after-folder-plugins.png` — 切夹视图
  - `before-search.png` / `after-search.png` — 搜索命中视图
- 证据命名带 before/after 前缀；after 覆盖前先把 before 复制为 `archive/before-<日期>.png` 留档。
- 截图判读要点：总览条目是否置顶（UI 改造后）、三栏是否成立、写入按钮是否已移除（改造后不应存在）。

## Cleanup

验证不产生任何持久状态（搜索框已清空、夹切回、面板保持打开——它是宿主 UI 的一部分，不关）。唯一要清的是证据目录里的临时对照图（`archive/` 保留）。杀进程禁止：面板属于用户正在使用的 DSH 主窗口。

## Helpers

数据契约回归（面板之外的第二条腿）：`python data/tools/mcp_selftest.py`（在仓库根跑，用独立临时库，不污染真实数据），全绿 = MCP 工具层契约无损。UI 改造必须两条腿都绿：截图对照 + selftest。

## Gotchas

- CUA 首次访问 DSH 窗口会弹授权框，用户必须点同意；超时未点是 APP_ACCESS_TIMED_OUT，等待用户再试，不要绕过。
- 树里卡片全文都很长（总览条目数千字），过滤行时用正则抓关键行，不要整树 inspect。
- 面板统计行数字随库变化（240 条会涨），判活看格式不看具体数字。
- 验证时用户的 DSH 窗口可能正在使用：全程 Level 4（无系统输入、不抢焦点），setValue/invoke 都是窗口消息级操作。
