# 2026-12-14 动态图查询延迟诊断

命令：

```bash
.venv/bin/python scripts/benchmark_dynamic_graph_query.py \
  --postgres-url 'postgresql://graph_test@127.0.0.1:55439/aika_test_dynamic_graph' \
  --documents 4 --rounds 3 --allow-destructive \
  --output plan/dynamic-knowledge-graph/evaluation/runs/20261214-query01/query-latency.json
```

环境：`/tmp/aika-graph-services-hMDAKU` 下临时解压的 PostgreSQL 14.2（127.0.0.1:55439，独立 `aika_test_*` 数据库、每次独立 schema）与 Neo4j 5.26（bolt://127.0.0.1:57687，测试实例 auth 关闭）。脚本显式要求 `--allow-destructive`，只接受本机 `aika_test_*` 库与固定测试端口，结束后删除自建 schema 与 namespace。

数据与方法：4 份合成文档，每份 2 条已审核关系（公司→产品、产品→部件）；发布使用真实 `DynamicGraphStore`/outbox 与 `Neo4jDynamicWriter`。每轮顺序查询 4 份文档，分别测 1 跳与 2 跳；总耗时包含 PostgreSQL head/证据清单检查和 Neo4j 读取，不包含初始化与发布。交替 1/2 跳顺序减少固定顺序偏差。

结果（`query-latency.json`）：

| 指标 | 1 跳 | 2 跳 |
| --- | --- | --- |
| 单轮总耗时中位（4 文档） | 36.4 ms | 124.8 ms |
| 每文档中位 | 9.1 ms | 31.2 ms |
| 每轮返回行数 | 4 | 8 |

边界：仅本机隔离实例、合成小图、单次 3 轮、无并发；首轮包含冷启动，warm-up 已单独执行但未承诺稳定；不含真实模型、生产数据规模、网络延迟或缓存。该结果是开发期诊断，不是生产延迟承诺或性能验收。
