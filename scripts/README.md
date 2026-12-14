# 开发与数据处理脚本入口

这些脚本都是显式工具，不会被 `init.sh`、服务启动或 pytest 自动执行。运行前先阅读脚本头部说明并检查 `--help`；涉及数据库写入、模型/embedding 调用、历史产物或远端下载时，仍按项目规则单独授权。

## 数据准备与索引

- `prepare_stage1_data.py`：准备阶段 1 数据（夹具/本地文件），不连接远端。
- `bootstrap_postgres_retrieval.py`、`migrate_postgres.py`：PostgreSQL 检索库初始化/迁移；只对显式本地测试库操作。
- `parse_pdfs.py`、`extract_knowledge.py`：PDF 文本与结构化 Claim 抽取。
- `build_curated_graph.py`、`build_verified_graph.py`：构建/核验 CSV 知识图谱。
- `build_rag_index.py`、`build_embedding_index.py`：构建关键词/语义索引。
- `load_neo4j.py`：导入 Neo4j；需要显式配置与授权。

## 评测、诊断与实验

- `evaluate_qa.py`、`evaluate_agent_tasks.py`：离线/真实评测入口，真实模型调用需另获额度授权。
- `benchmark_qa_speed.py`：耗时诊断，不构成质量验收。
- `run_experiments.py`、`score_experiments.py`、`report_experiments.py`：实验运行、评分与报告；历史结果不覆盖。
- `validate_eval_benchmark.py`：评测集/报告完整性检查。
- `plot_pilot_evaluation.py`：试点评测图表。

## 证据、审校与成果

- `build_pending_review_packet.py`、`apply_judgments.py`、`auto_judge_review.py`、`apply_scoped_reviews.py`：Claim 审校包与审校结果回写。
- `map_expert_coverage_014.py`、`prepare_expert_review_snapshot.py`：专家覆盖与快照准备。
- `build_research_artifacts.py`：研究产物构建。
- `validate_postgres_cutover.py`：数据库切换前核对。
- `build_sample_pack.py`：示例知识包打包，产物写到新目录。

## 验收与支持

- `verify_p5_integration.py`、`verify_p12_integration.py`：历史阶段验收工具；真实模式需要模型额度、专用数据库和单独授权，普通测试不运行。
- `support/`：纯本地观察、哈希和完整目录备份辅助，由测试与验收脚本共同引用；不加载 pytest 或假模型。

## 常用检查

```bash
.venv/bin/python scripts/<name>.py --help
.venv/bin/python -m pytest -q -m eval
```

轻量安装只需要核心依赖；完整 Web、开发和可选 PDF 的安装边界见根 README 的“安装边界”一节。

### 动态图谱维护

`dynamic_graph_admin.py --help` 不初始化数据库或模型。`init-constraints` 显式创建动态图专用库的唯一约束；`collect-obsolete --limit 20` 在 PostgreSQL 文档锁下复核旧投影再清理 Neo4j，保留仍有引用的实体。两项写操作均须按项目规则取得目标库授权，只在专用隔离库验收后使用；不由服务启动或研究查询触发。

`dynamic_graph_catalog.py --help` 提供实体目录 `show|correct|revert`；`correct` 明确指定完整别名列表、外部标识、expected-revision 与理由，`revert` 只允许撤销当前修订，保留新的反向审计记录。命令不连接 Neo4j、不调用模型；数据库写入仍需按项目授权边界执行。别名修订不等于实体合并/拆分。

实体目录命令另支持 `merge --entity-id <来源> --target-id <目标> --expected-revision <来源修订> --target-revision <目标修订> --reason <依据>` 与 `revert-merge --merge-id <记录ID> --reason <依据>`。合并保留历史身份，不覆写既有断言和证据；受影响任务须显式重建并审核新的实体解析结果。后续目录修订会阻止旧合并被直接撤销，以免覆盖新操作。

`export_dynamic_graph_audit.py --output <新文件> [--document-id <ID>] [--limit 5000]` 只读导出一份脱敏审计快照（任务/head/证据/断言/实体/outbox 状态/预算/操作/审核/目录修订/合并/版本原文块计数）。默认拒绝覆盖已有文件，需显式 `--force`；省略 `--document-id` 时导出全部任务并受 `--limit` 限制，超限在 `limits.truncated` 标出。导出不含抽取快照、outbox payload、模型响应、版本原文和证据引用原文；它不是 `pg_dump` 的替代，回滚前仍须备份数据库与图 namespace。脚本不连接 Neo4j、不调用模型、不写数据库。

`benchmark_dynamic_graph_query.py` 是查询延迟诊断：只接受本机 `aika_test_*` PostgreSQL、固定 `bolt://127.0.0.1:57687` 与显式 `--allow-destructive`，在独立 schema/namespace 发布少量合成关系后测量 1/2 跳查询，结束删除自建对象，输出拒绝覆盖。当前带结果的一次运行见 `plan/dynamic-knowledge-graph/evaluation/runs/20261214-query01/`；它不代表生产规模或并发性能。
