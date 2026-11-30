# HR-03 修复轮 r02 阶段合同

日期：2026-11-30。用户明确要求继续 HR-03（保持 in_progress，不启动 HR-04），优先修复独立审查 r01 发现的 P2-01、P2-02，修复影响可观测性、资源预算和可复现性的关键 P3，其余列为技术债务；保留所有历史审查文件、失败记录和旧 manifest，以新轮次追加产物；不自动调用付费模型或共享数据库。

## 范围

1. 只改当前工作区 `/home/sanmu/AIQASYS-hybrid-retrieval-plan`；分支/HEAD 保持 `docs/hybrid-retrieval-plan-20261130` / `f0758d3a`，不提交、不推送、不合并、不移动引用。
2. 不操作 `/home/sanmu/AIQASYS`、`/home/sanmu/AIQASYS-rr01-p2` 的文件、解释器或运行产物；不写共享 PostgreSQL/Neo4j。
3. 不改写 `docs/hr03/independent-review-r01.md`、`docs/hr03/artifact-manifest.json`、`docs/hr03/verification.json`、`docs/hr03/resource-usage.json`、`docs/hr03/preservation.json`、旧 preflight、旧 HR-01/HR-02/RR-01 资料；修复只追加到 `docs/hr03/rounds/r02/`、新 manifest 和必要的新版实现文件。
4. 不启动 HR-04、不跑 10×6、不做答案生成/评分/正式基线冻结；不调用 DeepSeek 或其他付费模型，不连接共享数据库。
5. 旧 r01 实现哈希清单继续保留；因 r02 代码修复，旧 `docs/hr03/verify.py` 对旧 manifest 的最终哈希检查预期失败，作为历史差异记录，不以修改旧清单制造通过。

## 交付

1. **P2-01**：新增 r02 证据封存清单，覆盖 verification/resource/preservation/current/logs/preflight/bound private 及运行时资产哈希，并用新 verifier 只读复核。
2. **P2-02**：把 r01 opening snapshot 持久化到仓库 `docs/hr03/rounds/r02/baseline-before-hashes.json`，新增基于该基线的 `preservation-r02.json`，记录 r01 历史差异与 r02 授权差异，证明 HR-01/HR-02/RR 未改。
3. **关键 P3**：
   - 每路由最大后端调用由全局 5 收紧为路由级上限；
   - vector 身份补记 tokenizer 版本，新 manifest 不覆盖旧 manifest；
   - H 成功/失败的 model/usage/reservation/prompt 信息进入 trace；
   - G 的 500 次扩展上限增加 `cap_reached`/`expansion_cap`；
   - CLI 暴露 final_k/candidate_depth/wall/max_calls/rrf_constant/query_bytes；
   - `__main__` 记录 runtime 代码哈希，私有任务错误改为明确拒绝；
   - 新增 r02 verifier 覆盖 evidence/preservation/old-review 保持和关键反例；
   - 新 resource 记录补列 official-origin HEAD 诊断（非 chat、无 auth/model tokens）；
   - 新增构建/绑定 provenance 说明和可重放命令。
4. **技术债务**（本轮不改实现，只记录）：排除图边逐边台账、worktree 日志元数据、完整 corpus/graph/vector 一键重建、其他非阻断可观测性细节。
5. **鉴权诊断与预检方案**：输出 DeepSeek 401/URLError 的只读诊断、真实 H/FULL 的分步预检、预计调用次数与费用上限，供用户另行授权；本轮不执行任何远程请求。

## 验收

- 新 r02 契约测试通过；旧 31 项 HR-03 与 46 项 HR-02 契约测试不回归；15 个门禁 plain 函数、任务门禁、HR-01 回归、`git diff --check` 通过。
- 新 r02 verifier 通过；旧 r01 verifier 的预期失败被如实记录为历史差异。
- `preservation-r02.json` 对持久化基线复算通过，HR-01/HR-02/RR-01 变更数为 0；旧 review/manifest/失败记录哈希保留。
- 所有远程调用数为 0、共享 DB 连接数为 0；真实 H/FULL 仍未验证，HR-03 保持 in_progress，不能写 done。

## 停止

完成上述离线修复、证据封存和方案文档后停止；不自动执行真实 H/FULL、不自动重试模型、不扩大资源额度、不进入 HR-04。
