# HR-03 r02 真实 H/FULL 预检方案（待授权，不自动执行）

本方案只描述后续可授权的有界预检；**本轮没有执行任何远程模型请求**，也没有创建新的 FULL trace。旧失败轨迹继续保留，不覆盖。

## 前置条件

1. 用户提供有效的 DeepSeek 官方鉴权，并在**同一运行进程**中设置：
   - `ANTHROPIC_API_KEY`（DeepSeek key，不打印、不入库）；
   - `ANTHROPIC_BASE_URL=https://api.deepseek.com`（精确 `/anthropic` 可被当前代码归一）；
   - `ANTHROPIC_MODEL=deepseek-v4-pro`。
2. 先做本地/可选鉴权诊断（见 [deepseek-auth-diagnosis.md](deepseek-auth-diagnosis.md)）；若 `GET /models` 仍 401，停止，不进入 FULL。
3. 用户明确本次预检的额度；本方案默认只允许 **1 次 FULL**，最多 **2 次**（第二次需单独明确授权）。
4. 使用新 ledger `docs/hr03/runtime/hyde-ledger-r02.jsonl`；旧 `hyde-ledger.jsonl` 不重用、不覆盖。新 ledger 的全局上限仍为 2 个 chat 预留。

## 分步预检

| 阶段 | 动作 | 远程调用 | 模型 token | 预计费用 |
| --- | --- | --- | --- | --- |
| 0 | 本地 env/模型/索引检查、`diagnose_deepseek_auth.py` | 0 | 0 | $0 |
| 1（可选） | 一次 `GET https://api.deepseek.com/models` 鉴权探针 | 1 次 HTTP | 0 | 官方 models 端点不产生模型 token；按 $0 计，不保证账单为 0 |
| 2 | 一次 `HR_FULL`：B + V(原问题) + H + V(假想段) + G | 5 个后端调用（其中 1 个远程 chat） | 1 次 chat：输入 ≤4096 bytes，输出 ≤192 tokens；本地 query embedding 2 次 | ≤ $0.0062 |
| 2'（仅另行授权） | 第二次 `HR_FULL` | 再加 5 个后端调用（1 chat） | 再加 1 次 chat | ≤ $0.0062 |
| 合计上限 | 最多 2 次 FULL | ≤ 10 个后端调用；≤ 2 次远程 chat；≤ 4 次 query embedding；≤ 2 次图查询 | 最多 2 次 chat | **≤ $0.02** |

费用公式（按合同记录的官方峰值价：输入 $1.32/百万、输出 $3.96/百万，保守按 4096 input tokens 计）：

```text
单次 chat 上限 = 4096/1,000,000*1.32 + 192/1,000,000*3.96
              = 0.00540672 + 0.00076032 = 0.00616704 USD
两次 chat 上限 = 0.01233408 USD
方案硬上限 ≤ 0.02 USD
```

实际 r01 HyDE prompt 只有 526 bytes，因此真实费用通常远低于上述上限；但失败请求的 usage/账单仍可能是 unknown，不能写 0。

## 命令（授权后执行，替换 `<public-request-id>`）

```bash
cd /home/sanmu/AIQASYS-hybrid-retrieval-plan
python3 -B -m aika.hybrid_runtime \
  --task-file docs/hr02/prepared-v2/tasks.public.jsonl \
  --request-id <public-request-id> \
  --variant HR_FULL \
  --runtime docs/hr03/runtime \
  --context-bytes 12000 \
  --final-k 3 \
  --candidate-depth 20 \
  --max-calls 5 \
  --rrf-constant 60 \
  --output docs/hr03/preflight/full-r02-v1.json
```

- `--output` 必须是一个新文件；CLI 拒绝覆盖。
- 新 trace 的 `provenance` 应包含 `runtime_version=hr03_v2`、`runtime_code_sha256`、`preflight_protocol=hr03_r02` 和新 vector manifest 路径。
- 预期调用：`B, V, H, V, G`，`total_calls=5`；`H` 成功时 `usage` 与 `model_metadata` 有记录；`evidence` 1–3 个完整页，`context_bytes ≤ 12000`。

## 成功判据

1. `status=ok`，`evidence` 非空，`total_calls=5`，`effective_max_calls=5`。
2. `calls` 顺序为 B、V(原问题)、H、V(假想段)、G；B/G 的 query 等于原问题；H 文本只在 `hypothetical_passage`，不在 evidence。
3. H `usage` 非空或明确标记 unknown；`actual_billed_usd` 不伪造。
4. 新 trace 的上下文/证据页可回到 1711 页 corpus，tokens/代价记录可追溯。
5. 旧 `full-v1/v2/v3` 保持原样；不修改旧 ledger/response。

## 失败与停止

- 任一阶段失败：保留 trace/ledger/response，不自动重试，不降级成另一组成功。
- 401：停止，按鉴权诊断处理；不消耗第二次 FULL 额度。
- `URLError`/超时：记录；是否允许第二次 FULL 需用户另行明确，默认不重试。
- 任何一次 FULL 之后都必须停止并交付结果；第二轮 FULL 不作为自动回归。
- 不运行 10×6、不做答案生成/评分、不写共享 DB、不推进 HR-04。

## 调用/费用记录要求

执行后必须新增 `preflight/full-r02-v1.json`（以及可选的 `full-r02-v2.json`）、新 ledger/response 文件、`resource-usage-r02.json` 的实际结果字段，并保留失败。若 usage 缺失，写 `null`/unknown，不写 0。实际账单以 DeepSeek 账单为准。
