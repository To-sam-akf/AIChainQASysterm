# HR-03 r02 修复轮说明

本轮按用户要求继续 HR-03（保持 **in_progress**，不启动 HR-04），修复独立审查 r01 的 **P2-01/P2-02** 及影响可观测性、资源预算和可复现性的关键 P3。r01 审查、旧 artifact/verification/resource/preservation、旧 preflight 和旧失败全部保留；r02 只追加新文件和新 manifest。

入口：[阶段合同](contract.md)、[鉴权诊断](deepseek-auth-diagnosis.md)、[H/FULL 预检方案](preflight-plan-r02.md)、[构建 provenance](build-provenance.md)、[持久化基线](baseline-before-hashes.json)、[保护记录](preservation-r02.json)、[证据封存](evidence-manifest-r02.json)、[实现清单](../../artifact-manifest-r02.json)、[验证](verification-r02.json)、[资源记录](resource-usage-r02.json)、[r01 审查](../../independent-review-r01.md)。

## 修复内容

| 项 | 状态 | 落点 |
| --- | --- | --- |
| P2-01 关键证据哈希封存 | 已修复 | [evidence-manifest-r02.json](evidence-manifest-r02.json) + [verify_r02.py](verify_r02.py) |
| P2-02 持久化历史差异基线 | 已修复 | [baseline-before-hashes.json](baseline-before-hashes.json) + [preservation-r02.json](preservation-r02.json) + [capture_preservation_r02.py](capture_preservation_r02.py) |
| P3-01 每路由调用上限 | 已修复 | `aika/hybrid_runtime/runner.py`：`VARIANT_MAX_CALLS`、`effective_max_calls` |
| P3-02 tokenizer 版本 | 已修复（不覆盖旧 manifest） | [vector-manifest-r02.json](../../vector-manifest-r02.json) + `tokenizers=0.23.3` |
| P3-05 H 失败/成功可观测性 | 已修复 | `providers.HyDE.last_metadata/last_usage` + `runner` call 记录 |
| P3-06 G 扩展上限标记 | 已修复 | `SourceGraph.last_usage.expansion_cap/cap_reached` |
| P3-08 CLI 预算参数 | 已修复 | `__main__.py`：final_k/candidate_depth/query_bytes/wall/max_calls/rrf_constant |
| P3-09 私有任务拒绝 | 已修复 | `__main__.py` 捕获 `ContractError`，明确 `parser.error` |
| P3-10 verifier 覆盖 | 部分修复 | 新 [verify_r02.py](verify_r02.py) 覆盖证据/preservation/旧审查保留/关键反例；旧 `docs/hr03/verify.py` 不改 |
| P3-12 preflight 代码哈希 | 已修复 | `RUNTIME_VERSION=hr03_v2`、`runtime_code_sha256()` 写入 trace/provenance |
| P3-13 HEAD 诊断记账 | 已记录 | [resource-usage-r02.json](resource-usage-r02.json) 的 `diagnostic_http_requests` |

## 技术债务（本轮不扩大范围）

- P3-04：9,621 条被排除图边仍只有聚合计数，没有逐边 `excluded-edge-audit.jsonl`；918 条纳入边有逐边 audit。
- P3-07 剩余：没有一键重建 corpus/graph/vector/binding 的脚本；[build-provenance.md](build-provenance.md) 记录了当前只读重放命令、资产身份和未来重建边界。
- P3-11：`logs/git-worktrees.json` 仍包含其他 worktree 的 branch/HEAD 元数据；只读元数据，不含文件内容。
- 其他非阻断项：G 的 seed 匹配/路径重复的可观测性、H 失败的响应体省略、旧 r01 verifier 与新 manifest 的并存说明。

## 离线验证

- 旧 31 项 `test_hybrid_runtime.py`、46 项 `test_hybrid_eval.py`、新 6 项 `test_hybrid_runtime_r02.py` 通过。
- 15 个门禁 plain 函数、`task_gate.py`、`docs/hr01/validate.py` 通过；`docs/hr02/verify.py` 保持历史预期退出 1（共享 `tests/test_task_gate.py`）。
- 新 [verify_r02.py](verify_r02.py) 通过；旧 `docs/hr03/verify.py` 因 r02 代码改动对旧 manifest 的最终检查**预期失败**，日志保留在 [logs/old-verify-r02.json](logs/old-verify-r02.json)，不修改旧 manifest 制造通过。
- 模型/embedding/共享 DB/远程 HTTP 调用 0；真实 H/FULL 未执行。

## 状态

HR-03 保持 **in_progress**；真实 HyDE/FULL 和独立复审仍未完成，不能写 done、不推进 HR-04。预检默认 1 次 FULL、最多 2 次需另行明确授权，费用硬上限 $0.02，详见 [preflight-plan-r02.md](preflight-plan-r02.md)。
