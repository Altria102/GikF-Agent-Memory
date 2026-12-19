# GikF-Agent-Memory

ZF 的 DSH 记忆库插件独立仓库（原 `【工具】/04-dsh-agent-memory-panel` + `【==个人项目==】/记忆库`）。

## 结构

| 路径 | 内容 |
|---|---|
| `index.js` | 插件服务端（面板 Service：浏览/检索/写入记忆库） |
| `client.js` | Web 面板前端 |
| `cordis.patch.yml` | 插件装载补丁，config.dbPath 指向 `data/memory.db` |
| `locale/` | zh / en 文案 |
| `icon.svg` | 插件图标 |
| `data/memory.db` | 记忆库主库（SQLite） |
| `data/backups/` | 历史备份 |
| `data/server.py` | agent-memory MCP 服务器源码（`mcp__agent-memory__*` 工具本体） |

## 安装（DSH）

安装位 junction/symlink 指到本仓库，DSH 按 `@local/agent-memory-panel` 加载：

```
New-Item -ItemType Junction `
  "C:\Users\altria\.dsh\profiles\desktop\node_modules\@local\agent-memory-panel" `
  -Target "F:\【GikF-Agent-Memory】"
```

改完插件重启 DSH 生效。
