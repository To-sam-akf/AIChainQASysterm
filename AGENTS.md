# AIKA 项目说明

AIKA 是本地优先的证据研究与投研 Agent。用户指令优先。开发流程使用已配置的 Matt Pocock skills；本地需求规格与任务卡放在 `.scratch/<feature>/`，项目级约定见 [docs/agents](docs/agents/)。

## 项目约束

- 开工先查看 `git status --short --branch`，保留工作树中的既有改动。
- 不泄漏密钥；不提交或推送，不写共享/生产数据库，不调用付费或超预算远程服务，除非用户明确授权。
- 如实说明验证通过、失败、跳过和未覆盖范围。离线或模拟验证不等于真实集成验收。
- 会话默认单用户、单后端进程；事件持久化后再发送，重复请求幂等，读取和重连不得隐式重跑任务。
- 角色活动须对应真实执行；保留来源引用，并正确处理删除脱敏、失败和超时状态。
- 评测数据不得泄漏到模型上下文或训练流程。

## 常用入口

`./docs/project-tracking/init.sh` 提供状态、检查、测试、评测和前端命令；常用项为 `status`、`check`、`test`、`web-check`、`e2e`。命令边界见 [docs/QUALITY.md](docs/QUALITY.md)，系统结构见 [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)，长期决策见 [DECISIONS.md](docs/project-tracking/DECISIONS.md)。
