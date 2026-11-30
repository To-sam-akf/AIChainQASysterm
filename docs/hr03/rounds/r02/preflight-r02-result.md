# HR-03 r02 真实 H/FULL 预检结果：鉴权前置失败，未发送远程请求

- 授权：用户批准 HR-03 r02 进行**一次**有界真实 H/FULL 预检；本次不授权第二次 FULL、10×6、答案生成/评分、共享 DB 写入、提交/推送或 HR-04。
- 实际观察时间：`2026-11-30T07:07:07Z` / `2026-11-30T15:07:07+0800`。
- 工作区/分支/HEAD：`/home/sanmu/AIQASYS-hybrid-retrieval-plan` / `docs/hybrid-retrieval-plan-20261130` / `f0758d3a042dde9eb7f32229df44a16b229d9565`。
- 结论：**预检在鉴权前置检查处停止**，未发送 `GET /models`，未执行 `HR_FULL`，未创建 r02 ledger 或 trace。没有伪造成功，也没有把未知费用/Token 写成 0。

## 1. 鉴权前置检查

- 检查了 WSL shell 与 Windows PowerShell 两个当前进程环境；`ANTHROPIC_API_KEY`、`ANTHROPIC_BASE_URL`、`ANTHROPIC_MODEL` 均不存在。
- 工作区只有 `.env.example`，没有 `.env`；本检查没有读取、打印、持久化或提交任何密钥。
- 因此无法确认“当前进程已加载有效 DeepSeek 鉴权信息”；按用户要求立即停止，不进入远程探针或 FULL。

详细记录：[logs/preflight-r02-auth-stop.json](logs/preflight-r02-auth-stop.json)。

## 2. GET /models

**未发送。** 在无 key 的情况下发送只会得到 401，不构成有效鉴权确认，也浪费一次远程请求。若后续在有效环境中运行，可显式授权：

```bash
python3 -B docs/hr03/rounds/r02/diagnose_deepseek_auth.py --probe-models
```

该脚本无重试、超时 10 秒、0 模型 token，不记录响应体或密钥。

## 3. 本地模型/索引完整性（已完成）

状态：`LOCAL_INTEGRITY_OK`。详见 [logs/preflight-r02-local-integrity.json](logs/preflight-r02-local-integrity.json)。

| 检查 | 实际值 |
| --- | --- |
| runtime interpreter | `/tmp/aika-hr03-runtime-venv/bin/python` |
| fastembed / tokenizers / onnxruntime / numpy | `0.9.1` / `0.23.3` / `1.32.0` / `2.4.6` |
| 模型 / 维度 | `BAAI/bge-small-zh-v1.5` / `512` |
| vector manifest r02 tokenizers | `0.23.3` |
| vector source manifest match | true |
| vectors.npz index hash match | true |
| corpus hash match | true |
| model file hash mismatches | `[]` |
| 页面 / 报告 | `1711` / `9` |
| 图边 | `918` |
| 向量形状 / 分段 / 单页最大分段 | `[1711, 512]` / `14897` / `31` |
| 向量 L2 范数范围 | `0.9999999403953552`–`1.0` |

## 4. 实际调用、Token、耗时与费用

| 项 | 实际值 |
| --- | --- |
| 后端调用 | 0 |
| 远程 chat | 0 |
| query embedding | 0 |
| 图查询 | 0 |
| 共享 DB 调用 | 0 |
| 远程 HTTP 请求 | 0 |
| prompt/completion/total tokens | `null`（未发送请求，不是 0） |
| elapsed | 无 FULL trace |
| 实际费用 | `null`（无请求；不是“确认 0 费用”） |
| 本次已花估算 | `$0`（未发送请求） |
| 预算上限 | `$0.02`，未被消耗 |
| r02 ledger / trace | 均未创建 |

## 5. 任务选择

未选择公开任务，因为前置鉴权失败、FULL 未执行；不能事后声称某题已被预检。后续执行时，计划从 `docs/hr02/prepared-v2/tasks.public.jsonl` 选择一条跨公司多跳任务，并在新 trace 中记录选择理由；默认仍使用一次 FULL、5 个后端调用、1 次远程 chat、2 次 query embedding、1 次图查询，预算上限 $0.02。

## 6. 待用户处理

1. 在**同一预检进程**中注入有效 DeepSeek key/base/model（不打印、不入库），使本地诊断显示 `key_present=true` 且 base/model supported。
2. 再确认是否沿用“一次 FULL”的授权；本次因前置条件不满足而未执行，不能当作已消耗或已完成。
3. 可选授权一次 `GET /models` 探针（0 模型 token、无重试）；若仍 401，先更换/轮换 key。
4. 执行后按 [preflight-plan-r02.md](preflight-plan-r02.md) 记录 trace/ledger/usage/费用，并立即停止；真实 H/FULL 成功前 HR-03 保持 **in_progress**，不推进 HR-04。

## 7. 保留与未改动

- 旧 r01 审查、旧 artifact/verification/resource/preservation、旧 `full-v1/v2/v3` 和旧 ledger 全部保留；本次没有覆盖任何实验资产。
- 没有修改 r02 封存的 artifact/evidence/preservation/verification；本次结果只是新增 post-seal 日志/说明。
- 没有提交、推送、合并或移动 Git 引用。
