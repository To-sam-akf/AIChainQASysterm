# P15 独立审查终稿

日期 2026-12-12。以 `415eb15cfbd6b8d15b2fa20f624a6257d31112b9` 为初始提交，复核 P15 工作树修复。独立审查者 `/root/p15_review` 对业务代码只读。以下复验用临时目录、真实本地研究图和假服务，原始会话与业务数据未参与。

## 发布合同阻断项及闭环

初次探针保留真实最终成果和合同、仅替换 Store 发布写入参数中 turn 和 result 的答案。原提交落成 completed，发布对象的合同仍通过，公开正文却与对象不同，见 `review-publication-before.json`。修复在 Store 写入前将实际候选正文与本轮已验证最终成果比对，复用原校验读取，并要求 result.answer 同源。发布提交额外拒绝附带未核验正文事件及与真实 outcome 不符的事件。三个独立探针分别注入替换正文、错误 complete、同 generation 的额外正文事件，全部在落盘前被拒绝，观察到会话字节与状态未变。最终源码下分别复测正文替换、错误 complete、同 generation 附加正文。三种情形均返回 `store_rejected_before_write=true`，对应 [正文探针](review-publication-body-final-v2.json)、[终态探针](review-publication-outcome-final-v2.json)、[附加事件探针](review-publication-delta-final-v2.json)。正常的 complete 与 partial 发布实际通过，共 2 passed（7.10 秒），见 [正常发布日志](review-valid-publication-final-v2.log)。

## 其余审查边界

- 发布版本由配置与指纹冻结，CAS 和状态迁移不允许移除或降级。P3 审查链、P4 最终选证和 P5 独立核验依赖均参与发布检查。
- Store 按 active attempt/revision 写入，generation 替换保留历史，旧片段不能重新绑定或毒化有效缓冲。前后两层缓冲采用明确所有权转移，unknown 不重试。
- SSE 每次捕获重新计算来源策略。相同 revision 下撤销来源仍产生脱敏快照。通知在嵌套会话锁释放后产生，只作版本提示。读前版本与 compare/arm 共同覆盖等待竞态，兜底读盘与心跳保持。
- SSE 收尾取消等待者并释放连接，实际线程容量直到调用返回才释放。受管停机冻结新准入，跟踪 flusher，等待真实线程退出后才可 reopen。到期不会开始新的会话写入。
- 旧 Store 对不支持的冻结配置通过读取兼容状态和写入拒绝边界处理。完整目录恢复演练、旧格式 API/导出与完整回归结果由主执行者记录。
- 历史 Strict 闭环查阅 HANDOFF 的 P3、P4/P5 段，以及 P7、P8、P9/P10、P11/P12、P13 报告及当前可读复核材料。P2 与 P6 为 Standard，P14 为 Explore。

独立定向 11 passed（2.92 秒），包含通知竞态、嵌套锁、无通知磁盘补读、同 revision 来源变化、线程池关闭、历史 generation 及迟登记 flusher。见 `review-boundaries.log`。当前工作区的 15 个审查文件均通过最终 SHA-256 核对，上述审查范围无剩余阻断发现。初次审查文本及其当时源码哈希留存。终稿校准 `research_audit_store.py` 的哈希，覆盖移除临时原始图结果检查后的源码。真实模型、数据库、部署及生产负载不属本次审查结论。

## 审查收尾源码 SHA-256

- `aika/research_state.py` `9a7402ae6d1b80eade03423221b598bb2d7510e8d9c2a59470fda12e379b50da`
- `aika/research_checkpoint.py` `6f9d79b89f31cf46b6446b3f79b4081a5ccf20d990f27b6cf913b5feef6c9bb4`
- `aika/research_publication.py` `e3e52c68f9b64fa6d4b525eb69a2dac7d2ba611fa9ca657e0d2456682c3c1299`
- `aika/research_audit_store.py` `ca876096de9beb7b5bfc7e9df2ef464ac4bbf392155dcbd6dc18331daf214dc1`
- `aika/conversation_store.py` `5a190198d23930ad2b163ea914a1c90f330eaabdc7f913e86a41d52bee029f52`
- `aika/research_runtime.py` `7813ac1944fbb194ac5a3440a84ccb9c47cf10f9ddf7359365175d8e03a9ed10`
- `aika/research_protocol.py` `a9950bcc3ae7eced5c533b451cb6b4eef8675b9dbb3e13264ed77b50be7d1e60`
- `aika/api_projection.py` `10db26e6ce0cdc08d7ab294bebebfdc3032abcf02354ad6c992a2a6eeb5ca689`
- `aika/api_streaming.py` `c6923f3cacad8bc5299e833e9e1cd1dd6bf3baff6d42992f946996af345e3699`
- `aika/sse_workers.py` `21396e0892ad551f42ef6b606f368863a94e5ad283e00ddbe9d85c12f381b730`
- `aika/commit_notifications.py` `8344342e80e5405a3028c2eb91a7095e16794dcba09ffe3e737f1022f0e935e6`
- `aika/conversation_tasks.py` `4ef9ddb64acef7bf23b1ae9e3aafb330e78ec57584623a9280352ee10623d389`
- `aika/task_lifecycle.py` `8fbd81b92b18bd5f09149e5dc25513c7ef96f117029fbb6bd0cb710b29cde605`
- `aika/conversation_sink.py` `060583f5d25cf2580059f76d20a547b5d6f38d3b66a266b6a162c9040d92235b`
- `aika/stream_coalescer.py` `aaaf992c0d4bea671bf938ac45afe52281bdadd4e8e8838f12b7a99cf4f09af6`
