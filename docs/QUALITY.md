# 质量与验证边界

更新时间 2026-11-30（Lightweight Harness V2）。本文件只回答“怎么验证、验证到哪”。结论以最近一次实际运行记录（HANDOFF 与原始日志）为准，旧结果不自动继承。

## 按模式验证

| 模式 | 默认验证 | 不要求 |
| --- | --- | --- |
| Explore | 与实验直接相关的定向测试；记录配置、数据、评分口径和样本量 | 全量回归、独立审查 |
| Standard | 受影响模块的定向测试 + `git diff --check`；`web/` 改动才 lint/build | 全量回归、多份证据文件 |
| Strict | 定向测试 + 独立审查（或用户指定的方式）+ 回滚与恢复演练 | —— |

- 定向测试优先：先跑能证伪这次改动的用例，再判断是否需要扩大范围。
- 全量 pytest 只在改动确实跨模块时执行；通过、跳过、失败都按实际记录。
- 独立审查只用于 Strict 任务或用户明确要求，不为普通任务默认开审查循环。
- 阻断性缺陷（错误结果、数据损坏、安全问题、伪造证据）必须修；性能、包体积、依赖升级、告警等记为技术债务，按用户优先级排期，不自动开启无限修复循环。

## 已观察到的真实边界

- 离线 QA 5 题 smoke 有告警；它是探索性程序评分，不是独立准确率。
- 前端 build 有图谱 chunk 大于 500 kB 的告警。
- 未验证：真实 PostgreSQL 动态资料完整生命周期、外部 LLM/embedding、Neo4j、真实浏览器到后端端到端、生产部署。
- 浏览器测试依赖单独启动的 Vite 与 Chrome/Chromium，且拦截 API，不是完整后端集成。
- 没有 Git 元数据的副本会让实验快照测试失败。

## 命令

`init.sh status|doctor|check|test|e2e|eval-smoke|eval-full|task-gate|web-check|offline-api|web`；`setup` 安装锁定依赖。

- `check`：默认交付门槛。task-gate + 定向 Python 回归 + `git diff --check`；`web/` 有改动时追加前端 lint/build。
- `test`：pytest 全量（外部集成按测试自身条件跳过），按需使用。
- `e2e`：需要 `AIKA_WEB_TEST_URL` 和浏览器。
- `eval-smoke` / `eval-full`：离线 demo/QA/Agent，不含付费 A/B/E/F 实验。
- 输出写临时目录，不迁移数据库。`check`/`test` 可能生成缓存与构建产物，介意时在隔离副本执行。

## 不可放宽的验证安全边界

- 离线命令显式清空 `TEST_DATABASE_URL`、`DATABASE_URL`、模型与 embedding 配置，防止 `.env` 把真实库带回来。直接跑 pytest 时，未显式启用破坏性测试也会清空数据库地址并禁用 PostgreSQL。
- 破坏性 PostgreSQL 测试默认跳过：只有显式 `--allow-destructive-postgres`，且启动前 `TEST_DATABASE_URL` 为本机、无 URL 参数、库名 `aika_test_*`，并显式提供名称不同且可解析的 `DATABASE_URL` 时才运行；普通目标未知或同名一律拒绝，即使主机或端口不同。名称检查不能证明库是空的，执行者仍须确认是专用临时库。本轮未连接真实数据库。
- QA CLI `--mode diagnostic` 只检查报告完整性，不把 fail/warn 当运行失败；`regression` 要求无 fail 且总分不低于 0.35，可保留 warn；`acceptance` 还要求无 warn、完整题集（无 limit）和可读取的持久报告。空、缺失、不一致或未识别结果均失败；其他套件仅支持诊断模式。smoke/full 是诊断，退出 0 不代表质量验收。
- 真实集成、正式对照实验和付费模型调用需要单独授权；正式对照必须冻结配置、数据与评分口径，并防止评测数据泄漏。

## 技术债务（记录，不阻塞）

- 图谱包体积告警、QA smoke 告警、依赖升级。
- 任务门禁只检查清单自述一致性，不能证明证据真实；它挡不住手工填写的记录。
