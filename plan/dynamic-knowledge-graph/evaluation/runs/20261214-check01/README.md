# 2026-12-14 默认交付门槛

> 后续最终轮（含 `.env` 配置与 SiliconFlow `enable_thinking=false`、离线环境清理）见 [`../20261214-check02/`](../20261214-check02/README.md)；本目录保留为中间轮证据。

命令（工作树代码冻结后运行；仅用 Linux nvm Node 路径，避免后台 shell 解析到 Windows npm）：

```bash
export PATH="/home/sanmu/.nvm/versions/node/v24.15.0/bin:$PATH"
./docs/project-tracking/init.sh check
```

结果：

- 定向集合：991 passed / 29 skipped（617.98s）
- 风险触发完整 fault：209 passed / 1265 deselected（350.50s）
- 前端 eslint / tsc / Vite build 通过（保留既有 GraphExplorer >500 kB chunk 告警）
- 退出码：0

范围：默认 check 只覆盖离线、fake 和本地进程测试；真实 PostgreSQL/Neo4j 用例需要显式 `--allow-destructive-postgres` 与专用实例，本轮本机临时实例已被清理，未执行。真实模型/embedding 调用为 0。`entry.sha256` 记录入口脚本身份，`check.log` 为原始输出。

本轮代码包含：`KNOWLEDGE_GRAPH_AUTO_ACCEPT` 默认开启及谓词白名单、`aika/dynamic_graph_view.py` 统一只读图谱视图、`/api/graph/summary` 的 `dynamic_view` 状态、GraphExplorer 新实体类型标签。
