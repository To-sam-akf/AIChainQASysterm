# AIKA 开发入口（Lightweight Harness V2）

用户指令优先。开工先读本文件和 [当前交接](docs/project-tracking/HANDOFF.md)；需要时再查 [功能状态](docs/project-tracking/features.json)、[架构](docs/ARCHITECTURE.md)、[质量与验证](docs/QUALITY.md)、[接手规则](docs/project-tracking/AGENTS.md)、[决策](docs/project-tracking/DECISIONS.md)、[里程碑](docs/project-tracking/PROGRESS.md)。历史全文在 [归档](docs/project-tracking/archive/INDEX.md) 和原有实验目录，不默认阅读。

## 授权

- 目标级授权：用户就一个任务目标授权后，你在该目标范围内自主完成子任务，不必逐阶段重新申请许可。
- 仍需单独授权的只有：付费模型调用、共享或生产数据库写入/迁移、超预算远程调用、提交或推送、删除或改写历史实验结果、其他破坏性操作。
- 超出授权范围的猜测性扩张，先问一句，不要先做再说。

## 风险分级

开工时按任务性质选一个模式，并在当前交接里写一行 `模式：Explore|Standard|Strict`。可自行上调，上调到 Strict 时说明理由。

| 模式 | 适用 | 默认要求 |
| --- | --- | --- |
| Explore | 算法实验、评测、消融实验、原型开发 | 记录配置、数据与评分口径；定向验证；不做独立审查 |
| Standard | 普通功能开发、Bug 修复 | 定向测试 + 自检 diff；必要时再扩大范围 |
| Strict | 高风险安全改动、数据迁移、核心架构调整 | 独立审查或用户明确要求；准备回滚；费用与数据库单独授权 |

模式只是默认值，不引入状态机，也不新增审批表格。

## 最小闭环

1. 开工：明确目标与边界，看一眼工作树（`./docs/project-tracking/init.sh status`）。
2. 执行：直接实现；不确定性高时先做最小探针，不要先造流程。
3. 验证：按模式跑定向测试；只有影响面确实全局时才跑全量回归。
4. 收尾：更新 HANDOFF 的最新状态；有长期影响的技术决策写入 DECISIONS；里程碑写入 PROGRESS；功能状态变化时更新 features.json。

普通任务不要求独立验收合同、独立复审或多份证据封存文件；每轮修改也不必生成固定套装的记录文件。

## 不可省略的安全约束

- 不得伪造、推测或美化实验结果与测试结果；未运行、跳过、告警、未验证都要如实写明。
- 不得泄漏密钥，不得覆盖用户已有改动，不得删除或改写历史实验结果与哈希清单。
- 不得未经授权提交或推送、写共享数据库、执行超预算远程调用。
- 正式对照实验的配置、数据与评分口径必须可比；不得让评测数据泄漏进上下文或训练流程。
- 离线或模拟验证不能替代真实集成验收。

## 命令

`./docs/project-tracking/init.sh` 提供 `status|doctor|check|test|e2e|eval-smoke|eval-full|task-gate|web-check|offline-api|web`，`setup` 会安装依赖。`check` 是默认交付门槛，`test` 是全量 pytest，按需使用。具体边界见 [QUALITY.md](docs/QUALITY.md)。
