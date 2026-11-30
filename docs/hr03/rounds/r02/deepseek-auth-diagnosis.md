# DeepSeek 鉴权问题诊断（r02，只读）

## 结论

当前真实 H 预检的阻塞点是**鉴权被服务端拒绝（HTTP 401）**，不是本地路由、H 语义或图/向量代码错误。`full-v3` 已经到达 DeepSeek 并收到 401；同一轮另一次 `official origin HEAD diagnostic` 也收到 401。`full-v2` 的 `URLError` 是更早的传输层失败，不能与 401 混为一谈。`full-v1` 是归一化之前的本地配置检查失败，未发送 HTTP。

**本轮没有有效的 DeepSeek 凭据可复测**：本审查/修复 shell 的 `ANTHROPIC_API_KEY` 为空（本地诊断见 `logs/auth-diagnosis.json`），因此下列判断基于已保存的失败轨迹，不是新一次 401 的结论。

## 已保存证据

| 轨迹 | 结果 | 关键字段 |
| --- | --- | --- |
| `preflight/full-v1.json` | failed，未发 HTTP | H `ValueError`，0.0001s；发生在官方 `/anthropic` 地址归一化之前 |
| `preflight/full-v2.json` | failed | H `URLError`，10.02s；`usage=null`；HyDE 第 1 次预留 |
| `preflight/full-v3.json` | failed | H `HTTPError`，0.98s；HyDE 第 2 次预留 |
| `runtime/hyde-response-2.json` | failed | `http_status=401`、`usage=null`、`actual_billed_usd=null` |
| `docs/hr03/operation-ledger.json` | 诊断记录 | official-origin HEAD diagnostic 返回 HTTP401；非 chat、无 auth/model tokens |
| `docs/hr03/rounds/r02/logs/auth-diagnosis.json` | local_only | 当前 shell 没有 API key/base/model；未发网络请求 |

## 判断

1. **401 的含义**：请求已通过 DNS/TLS 到达服务端，但服务端不接受凭据。常见原因按可能性排序：
   - 使用了 Anthropic 风格 key（`sk-ant-...`）而不是 DeepSeek 官方 key；
   - key 过期、被撤销、复制错误或属于另一个账号/环境；
   - key 所在账号没有 `deepseek-v4-pro` 的调用权限/余额；
   - 运行进程没有真正加载更新后的环境变量（例如在另一个 shell 启动），或仍使用旧值；
   - base URL 不是官方 origin（但当前代码只接受官方 origin 或精确 `/anthropic`，这一点已排除为 401 主因）。
2. **URLError 与 401 是两类问题**：v2 在 10 秒后 `URLError`，没有 HTTP 状态；这是连接/代理/TLS/超时类失败。v3 随后到达服务端并 401，说明端点最终可达；不能把 v2 的重试当作鉴权修复。
3. **v1 不是鉴权失败**：当时官方 `/anthropic` 路径在本地被配置检查拒绝，未发送 HTTP；当前实现已将精确 `/anthropic` 归一为官方 OpenAI 端点，因此用当前代码重放 v1 会进入 HTTP，而不是复现同一个 `ValueError`。这是历史轨迹，不应覆盖。
4. **usage 未知**：两次失败请求的 usage 均为 null；不能据此写“0 费用”或实际账单。401 通常不产生 token，但仍需以服务端账单为准。

## 建议的鉴权修复步骤（需要用户授权后执行）

1. 在**同一个运行进程的环境**中设置：
   - `ANTHROPIC_API_KEY=<有效的 DeepSeek 官方 key>`（不要打印、不要写入仓库或日志）；
   - `ANTHROPIC_BASE_URL=https://api.deepseek.com`（精确 `/anthropic` 也会被当前代码归一）；
   - `ANTHROPIC_MODEL=deepseek-v4-pro`（当前代码只接受这个精确值）。
2. 先运行本地诊断（0 网络）：
   ```bash
   python3 -B docs/hr03/rounds/r02/diagnose_deepseek_auth.py
   ```
   确认 `key_present=true`、`key_prefix_category` 不是 `anthropic_style`、base/model supported。
3. 如仍需区分 401 与网络，可显式授权一次 `GET /models` 探针（**不产生模型 token**）：
   ```bash
   python3 -B docs/hr03/rounds/r02/diagnose_deepseek_auth.py --probe-models
   ```
   该脚本无重试、超时 10 秒，不记录响应体/密钥。若仍 401，应更换/轮换 key，而不是重试 FULL。
4. 鉴权通过后再执行一次新的、有界的 `HR_FULL` 预检；使用新 ledger（`docs/hr03/runtime/hyde-ledger-r02.jsonl`）和新 trace 路径，不覆盖旧失败。详细调用/费用方案见 [preflight-plan-r02.md](preflight-plan-r02.md)。

## 禁止事项

- 不把 key 写入文件、日志、命令行参数或 Git。
- 不自动重试 401；每次重试都需要新的明确额度/版本记录。
- 不把 401 写成“额度用完”或“费用 0”；usage 未知。
- 不连接共享数据库来“修复”鉴权；数据库与本问题无关。
