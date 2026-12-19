---
name: memory-write-discipline
display_name: 记忆库写入纪律
display_name_en: Memory Write Discipline
description: 使用 agent-memory 记忆库（memory_* 工具）写入任何记忆前的强制流程：先分类再落笔、先检索再写入、补充优于新建。装了 agent-memory 插件的会话在写记忆时使用。
description_zh: 记忆库写入前的分类与去重决策流程。
description_en: Pre-write classification and dedup workflow for the agent-memory store.
category: productivity
version: 1.0.0
author: GikF-Agent-Memory
---

# 记忆库写入纪律

本技能约束所有 `memory_write` / `memory_update` / `memory_overview` / `memory_consolidate` 调用。
目标：让记忆库保持高信息密度——补充优于新建，事实优于偏好，每一条都能被检索命中。

## 1. 写入前三问（顺序执行，不可跳过）

**第一问：这是偏好还是事实？**

- **偏好**（用户的喜好、习惯、沟通方式、雷区、称呼）→ **不写记忆库**。偏好的唯一权威源是会话注入层（distilly profile / 全局 AGENTS.md）。去更新那份文件；找不到对应文件时告知用户由用户决定放哪。记忆库里存偏好 = 永远不会被检索命中的死条目。
- **事实**（环境事实、踩坑结论、项目决定、操作记录、可验证的状态）→ 进记忆库，继续第二问。
- 判断不了 → 问用户一句，不要猜。

**第二问：库里是不是已经有这件事？**

调 `memory_search`（用内容的主题关键词，不是全句），看有没有同一件事/同一主题的既有条目：

- **同一件事的新进展 / 补充细节** → 用 `memory_update`（指定目标条目 id）追加。不要新建。
- **讲的是同一个坑，但角度不同** → 也用 `memory_update`——一条讲透一个主题，好过三条各讲一半。
- **确实是新事实** → `memory_write` 新建。
- 拿不准是否同一主题 → 新建也行：写入端有自动合并兜底（相似度达标的写入会被 LLM 改写合并进旧条目），宁可多写不可漏记。但 `memory_update` 永远是首选。

**第三问：该进哪个夹？**

- 先 `memory_folders` 看夹清单（或用 `memory_write` 报错里返回的最近夹提示）。
- 夹的定义（definition）说了什么该进什么不该进——按定义归，不按字面相似归。
- 现有夹都不合适 → `memory_folder_create` 建新夹（definition 必填且要能当判据用），不要硬塞进近义夹。

## 2. 写入格式

- 一条记忆只讲一个独立事实主题，正文 ≤200 字。
- 带tags（3~5 个，标签是检索的第三条通道）。
- 来源（source / source_path）能给就给：来源决定这条记忆将来能不能被信任。

## 3. 整理时机

- 检索返回 `reminder` 字段（💡 夹内条目多但无总览）→ 提醒用户可以整理该夹：`memory_consolidate` 先 `dry_run: true` 出预览，用户点头再去掉 dry_run 真跑。
- 用户说「整理 XX 夹」→ 直接 `memory_consolidate`（dry_run 先行）。
- 整理永远带快照（工具自动做），失败可整体回退；单条合并出错用 `memory_restore` 弹栈还原。

## 4. 底层机制速查（写给需要理解行为的 agent）

- 写入相似度达阈值（向量余弦 0.75，实测同主题 ~0.79 / 异主题 ~0.45）会自动触发合并：LLM 改写融合，原文进 `merged_from` 留底（不参与检索）。
- `merged_from` 是栈：`memory_restore` 弹一层回退一步。
- 每夹可有 1 条总览条目（entry_type=overview），检索命中夹内条目时跟随返回，不占 top-k 名额。
- 归档是软删除（status='archived'），可查回。
