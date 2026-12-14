# 2026-12-14 默认交付门槛（最终配置轮）

命令：

```bash
export PATH="/home/sanmu/.nvm/versions/node/v24.15.0/bin:$PATH"
./docs/project-tracking/init.sh check
```

结果：

- 定向集合：992 passed / 29 skipped（597.06s）
- 风险触发完整 fault：209 passed / 1266 deselected（333.70s）
- 前端 eslint / tsc / Vite build 通过（保留既有 GraphExplorer >500 kB chunk 告警）
- 退出码：0

本轮相对 `20261214-check01` 的变化：

- `KNOWLEDGE_GRAPH_AUTO_ACCEPT` 默认开启与谓词白名单测试。
- `aika/dynamic_graph_view.py` 统一只读图谱视图与 `/api/graph/summary` 的 `dynamic_view` 状态。
- `llm_client` 在 SiliconFlow 且 thinking 关闭时发送 `enable_thinking=false`，避免 Qwen3.8 默认推理模式截断抽取 JSON。
- `init.sh offline` 清空 `KNOWLEDGE_GRAPH_ENABLED`、`KNOWLEDGE_GRAPH_VIEW_ENABLED`、`QA_DYNAMIC_GRAPH_ENABLED`，防止本机 `.env` 的启用配置泄漏进离线测试。

范围：只覆盖离线、fake 和本地进程测试；真实 PostgreSQL/Neo4j 需要显式 `--allow-destructive-postgres` 与专用实例，本机临时实例已清理，未执行；真实模型/embedding 调用为 0。入口哈希见 `entry.sha256`。
