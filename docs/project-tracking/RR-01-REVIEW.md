# RR-01 独立审查（2026-11-29）

## 本轮审查验收合同

本轮仅独立审查当前工作树的 RR-01 答案审核及相关交互，不修复业务代码，不提交或推送。先保护起始 Git 差异；读取 RR-01 合同和上下文实验计划第 13 节；在排除凭据、个人配置及运行数据的独立副本，以临时 HOME、清空服务配置的环境验证。

逐项核对陈述、原文引句和任务清单校验，局部修订对正确事实/数字/表格/引用的保留，反证主体/次数/调度超时，失败提示与流式终稿一致性，以及来源删除后的初稿/短引文/修订记录脱敏。独立重跑相关回归及必要统一入口；对新增边界使用审查专用可控复现，不调用付费模型、真实数据库、迁移或破坏性操作。

交付逐项 PASS/FAIL、问题严重性、文件行号、复现输入与实际输出、命令退出码及未验证事项，更新交接和状态证据。离线工程验证与真实服务/模型质量验收分开记录；RR-01 未完整验收前，CE-01～CE-05 保持未开始。

## 结果

**FAIL：发现 5 项 P1、1 项 P2。** 当前实现不满足 RR-01 合同；不能将 RR-01 标记 done，CE-01～CE-05 继续未开始。本轮未修复实现。

这里的结论是独立代码审查与可控工程验证结论；没有进行真实模型、数据库或答案语义质量验收。原工作树包含多项既有业务、数据及文档改动，不能将全部 diff 归为 RR-01。本报告仅对相关审核路径及其与现有代码的交互作判断。

| 用户要求 | 结论 | 证据与边界 |
|---|---|---|
| 逐项判断、原文引句、任务要求校验 | FAIL | 单元 ID 唯一完整、引用 ID、任务 ID/文本绑定等已有保护；不完整引句仍可触发替换，缺失答案要点仍可通过；空白归一化可拼出新数字，见 R5、R6 |
| 保留正确事实、数字、表格及引用 | FAIL | 未列出的连接词绕过复合句保护；旧兜底删除正确子句与整行表格，见 R2、R3 |
| 反证主体过滤、预算和超时 | FAIL（部分通过） | 两家公司分别单主体过滤、实际 top_k=5、次数限制及模拟时间窗口通过；新增反证不一定进入确定性复核，见 R4 |
| 失败/不可用时如实提示、终稿一致 | PASS（可控路径） | 无模型、预算耗尽、审核异常及迟到均不因这些原因单独放行；核验异常不泄露草稿；answer_delta、result.answer 与审核 final 一致。R4 的过期判定仍可错误显示 pass |
| 删除来源后审核副本完整脱敏 | FAIL | 证据池含文档标识时可脱敏；预算省略该来源时初稿/终稿仍泄露，见 R1 |

## 独立验证环境与实际结果

- 起始 HEAD：`0739f0b9bc837b52f6c4e6d6588bc82b8fb1ce1f`，分支 `main`，工作树有未提交差异。先执行了 `git status --short --branch` 和 `init.sh status`。
- 新副本：`/tmp/aika-rr01-independent-icde_xai/repo`；临时 HOME：同级 `home`。复制可见工作树文件和独立 Git 元数据，排除 `.env*`、`.codex` 及会话/任务运行数据；复用 `.venv`、`web/node_modules`。保留当前 curated_merged 和样例数据。没有复制历史测试副本作为验证环境。
- 以 `env -i`、副本 `PYTHONPATH`、空数据库/模型密钥、`QA_DISABLE_POSTGRES=true`、CSV 后端运行。未启用破坏性 PostgreSQL 开关，未调用付费模型、迁移或真实数据库。
- `source-manifest.json`、`initial-status.txt` 及原始日志保存在上述临时目录。临时产物不保证长期存在；审查复现代码和关键输出另保存在仓库文档目录。

| 本轮命令 | 退出码 | 实际结果 |
|---|---:|---|
| `init.sh test` | 0 | **602 passed、3 skipped，21.10s**；数据库 1、浏览器 2 跳过。这是本轮独立运行，与历史数量相同 |
| `init.sh check` 首次 | 127 | task-gate 通过、38 passed；隔离 PATH 缺 npm，在前端步骤失败 |
| `init.sh check` 重跑 | 0 | 补入已安装 Node 路径后，task-gate、38 passed、lint/build、diff 检查通过；图谱 chunk 1509.01 kB、超过 500 kB 告警保留 |
| `init.sh eval-smoke` | 0 | demo completed；QA 3 pass/2 warn/0 fail；Agent 2/2；产物 `/tmp/aika-smoke-ufv5Wo`。离线诊断不等于质量验收 |
| 独立 `rr01-review-probes.py` | **1** | **7 项合同负例 FAIL、1 项防御检查 PASS**；负例归并为下面 6 个问题。不是将预期失败计入 pytest 的 602 项 |

原始日志为同级 `test.log`、`check.log`、`check-rerun.log`、`eval-smoke.log`、`probes.jsonl`；`probes.err` 为空。专项脚本使用独立编写的可控审核响应和假检索/只读数据库查询对象；除纯校验负例外，使用实际 `verify_answer_support`，没有把确定性核验伪造为 pass。

可复现脚本：[rr01-review-probes.py](rr01-review-probes.py)；本轮关键输出：[rr01-review-probes.jsonl](rr01-review-probes.jsonl)。脚本退出 1 表示合同不变量被违反，不是启动故障。以下命令在本轮副本重放；若临时目录失效，应先按上述约束重新建立当前代码的隔离副本。

```bash
cd /tmp/aika-rr01-independent-icde_xai/repo
env -i HOME=/tmp/aika-rr01-independent-icde_xai/home \
  PATH=/home/sanmu/.nvm/versions/node/v24.15.0/bin:/usr/local/bin:/usr/bin:/bin \
  PYTHONPATH=/tmp/aika-rr01-independent-icde_xai/repo \
  TEST_DATABASE_URL='' DATABASE_URL='' LLM_API_KEY='' EMBEDDING_API_KEY='' \
  QA_DISABLE_POSTGRES=true QA_GRAPH_BACKEND=csv \
  .venv/bin/python /home/sanmu/AIQASYS/docs/project-tracking/rr01-review-probes.py
```

审核主要文件 SHA-256（对应本次工作树，不是 HEAD 中的版本）：

| 文件 | SHA-256 |
|---|---|
| `aika/agents/research_review.py` | `4b5aa3e76b7fd9766c70f5faccc132f0fc3c7a088e05e21af78311c35f0b566e` |
| `aika/langgraph_runner.py` | `363ad27a8029e6f319d84abdb15787bad819cb3213f2a25fd8f17458ef43ae67` |
| `aika/api.py` | `e4e1070b077a6d3cb82509a696491fbe9616c37f344941b787d349d30058c788` |
| `aika/agents/verification.py` | `3d5c27e9089c25090fae28e98e287ec7ac147618a96b224b181f7c4ea123d238` |

## 问题（按严重性）

### R1 · P1：来源被审核预算排除后，删除来源不能清除审核中的初稿和终稿

位置：[api.py:291](../../aika/api.py#L291)、[research_review.py:130](../../aika/agents/research_review.py#L130)、[research_review.py:218](../../aika/agents/research_review.py#L218)。

`_pool` 省略超出卡片/字符预算的整份来源，审计只保存入池来源；`redact_deleted_sources` 却仅在审核对象自身含已删除文档 ID 时清空整份审核。因此，外层证据卡已经正确关联、识别和脱敏，并不能保证审核副本也清除。

复现 `deleted_source_outside_pool`：使用默认 60000 字符预算；E1 为公开短证据，E2 为含 `knowledge:aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa:1:0` 的私有来源，正文为 `公司甲私有研发投入为10亿元。` 加 30000 次 `附注`。初稿为 `公司甲私有研发投入为10亿元[E2]。`。审核记录已有 `evidence_review_budget_exhausted`，但没有保存 E2 的文档标识。模拟只读查询确认该文档已删除后：

```text
original_card_scrubbed = true
pool_contains_document = false
audit_source_deleted = false
audit_draft = 公司甲私有研发投入为10亿元[E2]。
audit_final = 公司甲私有研发投入为10亿元[E2]。 + 审核边界
```

影响：来源预算耗尽时仍返回已删除来源派生的审核文本，违反完整脱敏合同。该路径无需模型异常或真实数据库；预算省略来源的关联信息必须独立于模型证据正文保留，删除时覆盖整份相关审核。

### R2 · P1：复合句连接词保护不完整，自动替换会丢失正确事实并最终 pass

位置：[research_review.py:318](../../aika/agents/research_review.py#L318)、[research_review.py:351](../../aika/agents/research_review.py#L351)。

整句替换的排除规则只识别逗号、顿号和 `并且/同时/而且/以及`；常见的 `且` 不在其中。审核模型判定一个复合单元存在矛盾，并不能证明该单元中的所有事实都应删除。

复现 `compound_fact_loss`：初稿 `公司甲研发投入10亿元且收入99亿元[E1]。`；E1 原文为 `公司甲研发投入10亿元。公司甲收入20亿元。`。首次可控响应判整项 contradiction，定位引句 `公司甲收入20亿元。`；修订后返回 supported。实际结果：

```text
initial = fail
final = 公司甲收入20亿元。 [E1]
correct_fact_lost = true
final_status = pass
audit_status = pass
```

正确的研发投入 10 亿元与原引用所在语句一同被替换，第二轮审核无法发现被删除的正确事实。需要在局部修订前后验证事实/任务覆盖的保留；单靠有限连接词列表不能提供合同保证。

### R3 · P1：旧确定性兜底绕过新保护，删除表格行和包含正确数字的整句

位置：[research_review.py:367](../../aika/agents/research_review.py#L367)、[verification.py:228](../../aika/agents/verification.py#L228)、[verification.py:242](../../aika/agents/verification.py#L242)。

新模型修订分支虽然跳过表格及部分复合句，但初始/修订后的确定性检查 fail 时，仍无条件调用旧 `build_evidence_limited_answer`。其中 `prune_rejected_statements` 对表格删除整行，对文本删除含不支持数字的整个句子；该分支不受新模型修订保护限制，也不要求完整矛盾引句。

复现 `table_fallback_row_deletion`（不提供审核模型）：

```markdown
| 公司 | 研发投入 |
| --- | --- |
| 公司甲 | 10亿元[E1] |
| 公司甲 | 99亿元[E1] |
```

E1 仅支持 10 亿元。实际输出只保留表头、分隔行和 10 亿元行，表格从 4 行变为 3 行；edits 原因为 `deterministic_verification_failed`，最终 warn。虽有失败边界提示，仍违反“表格不自动改行列”。

复现 `fallback_compound_deletion`：初稿 `公司甲研发投入10亿元，收入99亿元[E1]。公司甲开展研发[E1]。`，来源支持研发 10、收入 20。无模型时正确的 10 亿元也被删除，只剩 `公司甲开展研发[E1]。` 和边界提示。此处逗号本应使新修订分支保守保留，但旧兜底仍会整句删除。

这属于新增 RR-01 与现有核验的交互问题；不是将旧函数的全部实现归为本轮新增。保留旧核验规则并不意味着可以绕过本合同的修订保留约束。

### R4 · P1：反证只进入模型证据池，未修改答案时沿用检索前的确定性 pass

位置：[research_review.py:256](../../aika/agents/research_review.py#L256)、[research_review.py:365](../../aika/agents/research_review.py#L365)、[research_review.py:381](../../aika/agents/research_review.py#L381)；调用顺序见 [langgraph_runner.py:577](../../aika/langgraph_runner.py#L577)。

确定性 verification 在反证检索前生成。新增命中加入 `raw` 后，仅答案发生修改才 `recheck()`；原文未改时，最终 pass 条件仍引用旧 verification。这样模型判 pass 可覆盖新增证据本应触发的规则告警。

复现 `stale_deterministic_verification`：问题 `公司甲未来产品前景？`；初稿 `公司甲CPO产品存在风险[E1]。`，E1 同文，初始规则 pass。反证返回 `公司甲LPO路线存在替代风险。`；可控模型支持原句，答案未改变。结果：

```text
counter_searches[0].status = completed
rechecks = 0
final_status = pass
audit_status = pass
```

将相同终稿、原卡和新反证立即交给实际 `verify_answer_support`，得到 `warn` 和 `technical_route_conflict`。这证明最终保存的规则状态过期；不据此宣称 CPO/LPO 本身一定存在事实矛盾。证据集合变化也必须触发确定性复核。

### R5 · P1：不完整引句可替换完整事实，任务覆盖只有模型标签，残缺答案仍通过

位置：[research_review.py:168](../../aika/agents/research_review.py#L168)、[research_review.py:193](../../aika/agents/research_review.py#L193)、[research_review.py:351](../../aika/agents/research_review.py#L351)。

校验只要求引句归一化后至少 4 字且包含于原文，没有验证它是足以支持整项矛盾/修订的完整陈述。任务清单绑定了 ID 与原始文本，但 `covered` 不要求定位到终稿单元；它不能发现替换造成的要点缺失。

复现 `partial_quote_replacement`：问题 `公司甲研发投入是多少？`；初稿 `公司甲研发投入99亿元[E1]。`；来源 `公司甲研发投入10亿元。`。第一次模型响应 contradiction，并仅引用 `公司甲研发`；第二轮返回 supported、任务全部 covered。实际输出：

```text
final = 公司甲研发。 [E1]
final_status = pass
audit_status = pass
```

原文确实含有这 5 个字，但既没有完整矛盾事实，也没有回答金额。该负例验证的是错误模型输出会如何被代码接受，不是测量真实模型出错频率。完整可定位引句与任务到终稿的覆盖依据仍不足，不能把 schema 合法和 covered 标签当作充分保证。

### R6 · P2：删除所有空白进行引句匹配，可把分离数字拼成原文没有的数值

位置：[research_review.py:100](../../aika/agents/research_review.py#L100)、[research_review.py:168](../../aika/agents/research_review.py#L168)、[research_review.py:351](../../aika/agents/research_review.py#L351)。

`_norm` 删除所有空白，再判断子串；修订时却直接使用模型给出的字符串，并未从原文位置提取文本。空白归一化没有保留数字 token 边界。

复现 `numeric_whitespace_quote`：实际 evidence 为 `公司甲研发投入1 0亿元。`，响应 quote 为 `公司甲研发投入10亿元。`；精确原文包含检查为 false，但 `_validated_round` 返回 pass。该例只证明引句校验层允许拼数，不声称完整管线中的数字核验必然也通过。PDF/OCR 或表格转文本中的分隔数值不应被静默合并为新的“原文引句”。

## 已验证保护与未验证事项

本轮现有测试及独立防御负例支持下列工程判断：陈述 ID 缺失/重复、非法引用、伪造不存在的引句、替换任务要求、缺推理记录均不能正常通过；非法 JSON 字段类型降级为 warn；未知/冲突有编号边界；跨主体/年份自动替换保护存在；中央 answer_reviewer 预算、最多两次逻辑审核、两次单主体 top_k=5 检索及超时停止新调度有可控覆盖。缺模型、预算耗尽、异常和迟到不伪造成功；流式只发核验后的终稿。这里没有证明这些规则对自然语言的语义判断完备。

未验证：真实 LLM/embedding 的响应质量、提示注入鲁棒性及错误率；真实 PostgreSQL/删除事务与历史会话闭环；真实浏览器→后端→数据库服务链路；真实网络超时/重试和在途调用行为；实际调用费用/Token；独立模型与人工质量评审。30 秒仍是停止新调度的窗口，不能硬取消同步请求；本轮只使用模拟时钟验证边界，没有把它写成真实服务 30 秒硬截止。

RR-01 保持 in_progress；需按用户后续安排处理本报告问题，再独立复审，并另行完成获授权的真实集成与质量验收。CE-01～CE-05 均未开始，不能据本轮离线回归冻结已验收的审核基线。原开发记录和失败历史保留；本轮不新增设计决策或 Git checkpoint。

交付文档检查：`init.sh task-gate`、最终 `git diff --check` 退出 0；起始文件哈希核对表明，除本轮审查报告、HANDOFF、PROGRESS、features 状态证据外，快照内原文件内容均未改变或缺失。新增文件为报告、独立复现脚本和关键输出。首次文档差异检查曾发现新增进度末尾空行，清理后通过；未据此重跑无关业务测试。
