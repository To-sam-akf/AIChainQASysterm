# HR-03 r02 真实 H/FULL 预检结果（一次，成功但有边界 caveat）

- 执行时间：2026-11-30 15:40:39（Asia/Shanghai，trace `started_at_utc=2026-11-30T07:40:39.465389Z`）。
- 工作区：`/home/sanmu/AIQASYS-hybrid-retrieval-plan`；分支 `docs/hybrid-retrieval-plan-20261130`；HEAD `f0758d3a`。
- 授权：用户批准一次有界真实 H/FULL；本次只执行一次，未运行第二次 FULL、10×6、答案生成/评分、共享 DB 或 HR-04。

## 1. 任务选择

选择公开任务 `task_5003158d608aab019f12d2f3`（`HR01-10`）：生益科技→胜宏科技→浪潮信息→工业富联的三跳产业链/缺边边界题。理由：它同时要求跨公司、多跳、证据缺口和“不能确认的关系”，比单公司事实题更能覆盖 B/V/H/G 与缺边边界；不涉及评分或答案质量结论。

## 2. `.env` 与鉴权

- `.env` 存在、被 Git 忽略、未被跟踪；权限原为 644，本次改为 **600**。
- 文件使用 `LLM_*` 变量，而不是当前预检读取的 `ANTHROPIC_*`；`LLM_BASE_URL` 为 `/v1`，`LLM_MODEL=deepseek-chat`。
- 本次使用**预检专用映射**（不修改 `.env` 的应用配置）：
  - `LLM_API_KEY` → `ANTHROPIC_API_KEY`（值不打印、不持久化）；
  - `LLM_BASE_URL` 的 `/v1` → `https://api.deepseek.com`；
  - 预检模型固定为 `deepseek-v4-pro`（合同模型；不是 `.env` 的 `deepseek-chat`）。
- 已执行一次 `GET /models`：HTTP 200，返回 `deepseek-flash`、`deepseek-v4-pro`；`deepseek-chat` 不在该 key 的可用模型列表中。记录见 [logs/preflight-r02-models-probe.json](logs/preflight-r02-models-probe.json)。
- 没有打印、持久化或提交 key；trace 中也没有 `Authorization`。`LLM_API_KEY` 未写入新 trace/ledger/response。

> 结论：`.env` 的 **key 有效**，但文件本身**不直接符合**当前预检的变量名/模型要求；本次通过预检专用映射执行。应用配置若使用 `deepseek-chat`，在该 key 下可能不可用，需用户另行处理，不应由本次预检擅自修改。

## 3. 调用链与结果

**严格顺序：B → V(原问题) → H → V(假想段) → G；共 5 次后端调用，1 次远程 chat，无重试、无降级、无第二次 FULL。**

| 调用 | 状态 | 耗时 | 候选/记录 |
| --- | --- | --- | --- |
| B | completed | 2.603s | 20 candidates |
| V 原问题 | completed | 1.290s | 20 candidates |
| H | completed | 4.659s | 1 remote chat；`deepseek-v4-pro` |
| V 假想段 | completed | 0.045s | 20 candidates |
| G | completed | 0.029s | 20 candidates；`expanded_edges=500`、`cap_reached=true`、`matched_pages=111` |

- 总耗时：**8.629s**。
- 最终状态：`ok`；`effective_max_calls=5`、`variant_max_calls=5`。
- 证据：**3 个完整页**，上下文 **11,760 bytes**（≤12,000）；另有 1 页因整页超预算被跳过（`prospective_bytes=14,432`），未截断。
- 证据页：胜宏科技 2025 年报第 11 页；工业富联 2025 年报第 55、69 页。
- 完整 trace：[full-r02-v1.json](../../preflight/full-r02-v1.json)。

### H 输出边界

- H 返回 `finish_reason=length`，`completion_tokens=192`，假想段 306 字符；它在 **192-token 上限处被截断**，仅作为第二次 V 的查询，不是事实证据。
- 不能把该 H 文本称为完整、已核实的假想资料；这是本轮的真实边界，不是失败重试理由。

### G 边界

- `expanded_edges=500`、`expansion_cap=500`、`cap_reached=true`，图扩展在 500 次上限处被截断；匹配 111 页、最终返回 20 个候选。
- 这是有界图检索，不是九报告全图覆盖；不能据此评价图谱完整性或路径收益。

## 4. 证据来源隔离检查

- 3 个 evidence 页均可回查：`chunk_id`、PDF SHA、物理页、`text_sha256`、extracted page 全文完全一致；无 source trace 不匹配。
- H 假想段**没有**出现在 evidence 的完整文本中，也没有出现在 evidence 的 JSON 中；它只在 trace 的 `hypothetical_passage`，role 明确为 query expansion only。
- 证据上下文按 evidence 列表重新序列化为 **11,760 bytes**，与 trace 一致；无截断。
- 旧 r01 `hyde-ledger.jsonl`（2 条）及 `hyde-response-1/2.json` 哈希与封存值一致，**未被覆盖**；新 ledger/response 位于 `docs/hr03/runtime/r02/`，因为 HyDE 的 response 文件名按 index 生成，放在原 runtime 会覆盖旧 `hyde-response-1.json`。

## 5. Token、费用与未知字段

| 项 | 实际值 |
| --- | --- |
| prompt tokens | 109 |
| completion tokens | 192 |
| total tokens | 301 |
| cached tokens | 0 |
| 远程 chat 次数 | 1 |
| 估算费用 | `109/1e6*1.32 + 192/1e6*3.96 = $0.0009042` |
| 实际账单 | `null` / unknown |
| 预算上限 | `$0.02`；估算远低于上限 |
| 第二次 FULL | 未执行 |

费用是按合同记录的官方峰值价估算；`actual_billed_usd` 仍是 unknown，不能把未知账单写成 0。

## 6. 新增产物与保留

新增（post-seal，不修改 r02 已封存的 evidence/preservation/artifact）：

- [full-r02-v1.json](../../preflight/full-r02-v1.json) — SHA-256 `4ed371cd7b7f3da45a97a7bf1174a6c2e66d06ace71cc905e7f7bf1d11c59be4`
- `docs/hr03/runtime/r02/hyde-ledger.jsonl` — 1 条预留
- `docs/hr03/runtime/r02/hyde-response-1.json`
- `docs/hr03/runtime/r02/full-r02-summary.json`
- [logs/full-r02-result.json](logs/full-r02-result.json) — 本结果的结构化记录
- [logs/preflight-r02-models-probe.json](logs/preflight-r02-models-probe.json)
- [logs/preflight-r02-local-integrity.json](logs/preflight-r02-local-integrity.json)

保留：旧 r01 审查/旧 manifest/旧 verification/resource/preservation、旧 `full-v1/v2/v3`、旧 ledger、旧 response、旧失败全部未动；本次没有提交、推送或移动 Git 引用。

## 7. 状态与后续

- **一次 FULL 已完成并立即停止；没有第二次 FULL。**
- HR-03 仍为 **in_progress**；真实 H/FULL 工程链路已成功，但 H 被 max_tokens 截断、G 达到扩展上限，语义质量/覆盖收益未评估；独立复审和正式验收仍未完成。
- 未运行 10×6、答案生成/评分、共享 DB；未启动 HR-04。
- 建议用户决定：是否接受本次“有界成功”作为预检证据；是否调整 H 的 max_tokens（本次未调整实验参数）；是否处理 `.env` 的 `LLM_MODEL=deepseek-chat`（该 key 下不可用）以及重复的 `EMBEDDING_BATCH_SIZE`。
