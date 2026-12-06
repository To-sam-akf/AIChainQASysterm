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
