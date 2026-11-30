# HR-03 独立审查 R01

## 0. 审查性质、身份与时间依据

- 审查主体：本会话的**独立审查上下文**（DSH 会话，root agent 名称 `lead`）。本上下文不是 HR-03 实施会话；本次没有人类审核者参与，也没有使用、借用或虚构任何真实姓名/机构名。本文件不冒充人类签字或用户批准。
- 时间依据：`date -u` 与 `date` 实际返回 `2026-11-30T06:22:33Z` / `2026-11-30T14:22:33+0800`；本次审查命令集中在 2026-11-30 14:14–14:25（Asia/Shanghai）执行。实施者 `verification.json` 记录的观察时间为 `2026-11-30T05:38:23Z` 起（即 13:38+08），与本审查相隔约 44 分钟；文件 mtime 与日志时间一致，见 [verification.json](verification.json) 与 [logs](logs)。没有把审查时间倒填为实施时间。
- 工作区：`pwd` 为 `/home/sanmu/AIQASYS-hybrid-retrieval-plan`；分支 `docs/hybrid-retrieval-plan-20261130`；HEAD `f0758d3a042dde9eb7f32229df44a16b229d9565`；`git status --short --branch` 的既有修改/未跟踪文件与实施记录一致。本审查未提交、未推送、未合并、未移动 Git 引用，也未覆盖既有文件。
- 范围限制：本次没有调用任何模型、embedding 服务或共享数据库；没有重跑真实 HyDE/FULL；没有访问或操作 `/home/sanmu/AIQASYS`、`/home/sanmu/AIQASYS-rr01-p2` 的文件、解释器或运行产物；没有修改实现、测试、状态清单或旧清单。唯一写入是本文件 `docs/hr03/independent-review-r01.md`。为核对保护范围，读取了本阶段在 `/tmp/aika-hr03-k0ldj_x6/before-hashes.json` 留下的任务本地快照（不在被保护工作区）；这是本审查对 `/tmp` 的唯一实质读取，已在下文标注其可复现性限制。

## 1. 冻结哈希与本审查实际核对的资产

审查时 [artifact-manifest.json](artifact-manifest.json) 自身 SHA-256：

```text
b0133042b17dc349a92282f33cd78ad3689d95f2ff7bb2a3873e239baea754e0
```

manifest 内 27 个文件逐一计算 SHA-256，**27/27 与清单一致**，包括 [runner.py](../../aika/hybrid_runtime/runner.py)、[providers.py](../../aika/hybrid_runtime/providers.py)、[corpus.py](../../aika/hybrid_runtime/corpus.py)、[binding.py](../../aika/hybrid_runtime/binding.py)、[__main__.py](../../aika/hybrid_runtime/__main__.py)、[test_hybrid_runtime.py](../../tests/test_hybrid_runtime.py)、[verify.py](verify.py)、[review-packet.md](review-packet.md)、[README.md](README.md)、[ROUTES.md](ROUTES.md)、[corpus-v3-manifest.json](corpus-v3-manifest.json)、[vector-current-manifest.json](vector-current-manifest.json)、[bound-v2/manifest.json](bound-v2/manifest.json)、[HR-03-contract.md](../project-tracking/HR-03-contract.md) 及五份 preflight。manifest 不含自身哈希，故单列上述值。

审查时另计算的主要证据文件哈希（这些文件未全部纳入 artifact-manifest，见 P2-01）：

| 文件 | SHA-256 |
| --- | --- |
| [verification.json](verification.json) | `eff5acca8b18f409028856f3266cfb2709ccb740c5240f0f3adddbb5877aa52f` |
| [resource-usage.json](resource-usage.json) | `2a0c29d0b9b41ad79917eafd7ea75f66c3818ea15e157e1c9c9fc43e2ab7038f` |
| [preservation.json](preservation.json) | `c49add4de1fdfeb735d6bbf3de7c98b6304c5110273312ca69466601b50fedd9` |
| [current.json](current.json) | `cbc0f78fe228ce7e9ff493019d30a369379049ef15861fac7e5fcc777a379284` |
| [review-packet.md](review-packet.md) | `9a660d2cf30de894c05edde8f478af736cab7e9ae48754f768e83f5d1fb9af63` |
| [README.md](README.md) | `5c3464af91706d090ec8cf289b009dab60d55ade5e443db9e621090d52105fe8` |
| [ROUTES.md](ROUTES.md) | `7e87128628ef4e161ba127af968f8c3c5a8cffdc0e14758c80f97a0e7578c761` |
| [corpus-v3-manifest.json](corpus-v3-manifest.json) | `bb67144b6f816055fffa225c4aa2d192df7e30d60e6ed56c154a7b2e38a64eb0` |
| [vector-current-manifest.json](vector-current-manifest.json) | `fa51544cd9cf4a9e63c605b5d9b6a7d2791695d94a6480523854f0230635545f` |
| [bound-v2/manifest.json](bound-v2/manifest.json) | `8cf58753516403b3ad2d56bf7d030ca417f1033bccceaeb6fb858157a16bacce` |
| `/tmp/aika-hr03-k0ldj_x6/before-hashes.json` | `90705b20b1fa11e5122de92c1c7cebeb9a63d5fd4766d6b5b3a291d5ed75c8ac` |

运行资产核对：`docs/hr03/runtime/corpus-v3.sqlite` 哈希 `55d07285625597e35372bc4123c7f2ab53e75a2342ef6a66631b381e054ee852`（与 manifest 一致）；`corpus-v3.graph.sqlite` 哈希 `50caa4948470f882080a0b56b62947f479e7c9f882b6599cbf5cd2a21ff4beb8`；`vectors.npz` 哈希 `f9de344d129a4ba28e47440aef36c104a4b1e883dbcf8ab885b0f5a49a755b96`；模型缓存 16 个文件哈希全部匹配 [vector-current-manifest.json](vector-current-manifest.json)。`vectors.npz` 独立解析结果为 **1711 × 512 float32**，1711 个 id 与 corpus pages 完全一致，L2 范数 min/max `0.999999971... / 1.000000021...`，`segment_counts` 合计 **14897**、单页最大 **31**；模型 `config.json` 的 `hidden_size=512`、`max_position_embeddings=512`。这只能证明资产身份/完整性，**不等于重跑了 BGE 推理**。

## 2. 实际复现命令与结果

以下均由本审查实际执行；退出码通过 `subprocess.run` 或独立 shell 复核，不沿用实施者摘要。未设置 `pytest`，未连接远程服务。

| 命令 | 退出码 | 实际结果 |
| --- | --- | --- |
| `python3 -B -m unittest discover -s tests -p test_hybrid_runtime.py -v` | 0 | `Ran 31 tests ... OK`（0.21s） |
| `python3 -B -m unittest discover -s tests -p test_hybrid_eval.py -v` | 0 | `Ran 46 tests ... OK`（0.29s） |
| `python3 -B docs/hr03/verify.py` | 0 | `PASS_HR03_SOURCE_AND_TRACE_CONSISTENCY`，1711 页/9 报告/918 边/14897 段/10 绑定/23 锚点/14 页；`independent_review: pending` |
| `python3 -B docs/project-tracking/task_gate.py` | 0 | `Task gate: OK` |
| `python3 -B docs/hr01/validate.py` | 0 | `PASS_HR01_DEV_SOURCE_CHECKS_AND_HUMAN_ADJUDICATION`；9 PDF 哈希、23 项来源、36 单元、09 默认单位 |
| `python3 -B docs/hr02/verify.py` | 1（预期） | `AssertionError: tests/test_task_gate.py`；仅共享门禁测试文件差异，其余封存文件未报差异 |
| 15 个门禁 plain 函数 `runpy` 直接调用 | 0 | `plain gate functions: 15 (not pytest)`，全部 `PASS` |
| `git diff --check` | 0 | 无输出 |
| 独立 CLI `HR_B` 真实运行（同一公开题） | 0 | `status=ok`，3 页，10931 字节；与保存的 `preflight/b-v1.json` 的 evidence/calls/candidates/fusion **逐项相同** |
| 独立 runner 探针（六组、禁用工厂、H 失败、调用上限、整页预算、候选深度、graph seed/500 上限、方向） | 0 | 见第 3 节逐项证据 |
| 独立 HyDE 探针（mock URL，无网络） | 0 | 2 次预留后第 3 次拒绝；timeout=45；max_tokens=192；thinking disabled；ledger 不含密钥 |
| 独立 preservation 复算（对 `/tmp` before-hashes） | 0 | 994 个文件；7 个变更、57 个新增，与 [preservation.json](preservation.json) **集合完全一致**；HR-01/HR-02/RR 变更数为 0 |

## 3. 逐项结论

| # | 审查项 | 结论 | 关键文件/行 | 复现依据与说明 |
| --- | --- | --- | --- | --- |
| 1 | 六组允许/禁止调用；H 只扩展 V；关闭 H/G 不实例化/不读取 | **PASS** | [runner.py](../../aika/hybrid_runtime/runner.py) 12–13、62–134；[test_hybrid_runtime.py](../../tests/test_hybrid_runtime.py) 56–79 | 六组 `VARIANTS` 固定；`call()` 先查 `enabled`（88 行）并预留（91 行）再访问工厂（94–95 行）；独立探针用“禁用键一访问即 AssertionError”的映射，六组 factories/calls 与表一致；H 仅用于第二次 V（126–128 行），B/G 查询始终原问题；H 文本只放 `hypothetical_passage`（129–130 行），未进入 evidence；H 失败时 V 只查一次且整体 failed（独立探针与 `full-v1/v2/v3` 一致）。 |
| 2 | 公开任务白名单；gold/filters/匿名 ID/评分端隔离 | **PASS** | [runner.py](../../aika/hybrid_runtime/runner.py) 64；[exports.py](../../aika/hybrid_eval/exports.py) 32–36；[binding.py](../../aika/hybrid_runtime/binding.py) 1–9；测试 81–89 | `validate_public_task` 要求键集合恰为 `{request_id, question, task_instructions}` 且指令为统一公开文本；独立探针对 `case_id/group_id/gold/filters/anchors/paths/judgments/category/source_report_id` 逐一确认在工厂前拒绝；CLI 载入含 `gold` 的私有任务时退出 1 且不产出 trace；后端只收到 query，`request_id` 不发给 backend；runner/corpus/providers 不导入 `binding`，grep 未发现 retrieval 端读取 `cases.private`/`bound-v`/gold/filters。 |
| 3 | B 为真实 BM25；V 为固定真实模型/512 维；长页全参与；错误身份/哈希/维度拒绝 | **PASS（实现/资产）；真实推理未在本审查重跑** | [corpus.py](../../aika/hybrid_runtime/corpus.py) 146–161；[providers.py](../../aika/hybrid_runtime/providers.py) 17–115；测试 204–209、244–251 | BM25 公式为 Okapi（k1=1.5,b=.75，`corpus.py` 160 行）；独立 CLI `HR_B` 结果与保存轨迹逐项相同；`VectorSearch` 在加载前校验 model/dimension/index/corpus/model-file 哈希（94–101 行），并在维度/norm/重复 id 异常时拒绝（104–107 行）；`vectors.npz` 独立解析为 1711×512、范数≈1、segment 合计 14897/最大 31；`Embedder` 固定 `fastembed==0.9.1`、`local_files_only=True`、`no_truncation()`（21–30 行），长页分段全参与并按字符权重均值池化（32–58 行）。**未重跑实际 BGE 推理**，故模型输出本身不是本审查新产生的证据。 |
| 4 | G 引文落页、方向、时间；自动语义不冒充真值；缺边不补 | **PASS** | [corpus.py](../../aika/hybrid_runtime/corpus.py) 76–101、164–207；[verify.py](verify.py) 50–72 | 独立重算 CSV：10539 行 → 918 条可定位边 + 8801 条范围/页码不符 + 820 条引文未定位，合计 10539，与 manifest 完全一致；918 条 relation_id 唯一、chunk 均在 1711 页内、time_key 与页一致、`automatic_not_human_verified` 全为真；`SourceGraph` 最多 8 seed（177–180）、最多 2 跳、累计扩展 ≤500（181–205），扩展继续同 time_key（188 行），返回原始 head/tail 不反转（195–202 行）；独立探针确认 incoming 也保持源方向、跨年边不延续、seed=8、扩展到 500 截止；G 返回页 chunk，不返回“交易成立”结论；构建器不读取 HR-01 standard path。线上 Neo4j 快照 1219 边全部 `annual_000938_2025`，隔离 CSV 图 918 边，不冒充线上覆盖。 |
| 5 | 证据原文追溯；整页不截断；来源/哈希/页/偏移 | **PASS** | [corpus.py](../../aika/hybrid_runtime/corpus.py) 132–143；[runner.py](../../aika/hybrid_runtime/runner.py) 143–154；[verify.py](verify.py) 94–106；测试 138–154 | `PageStore.get` 同时校验 `digest(text)==text_sha256` 与 `page_id(pdf_sha,physical_page,text)==chunk_id`（141 行）；独立探针确认篡改页/未知 chunk 均 failed 且 evidence 清空；整页超预算时记录 `whole_page_over_context_budget` 并继续（147–150 行），保留下来的 evidence 文本与源页逐字相同，未截断；`verify.py` 检查 evidence 整页对象、context_bytes 精确序列化字节；B/BVG 轨迹分别 10931/11980 字节、3 页，BVG 另有 21 页因预算跳过。 |
| 6 | 08 的 AND、09 单位默认边界、10 缺失交易边；未标页不判 0 | **PASS** | [bound-v2/cases.private.jsonl](bound-v2/cases.private.jsonl)；[binding.py](../../aika/hybrid_runtime/binding.py) 24–43；[verify.py](verify.py) 79–93；[HR02 verify](../hr02/verify.py) 44–50 | 08 `r2.evidence_sets==[["E21","E11"]]`（单组内 AND），09 `a1.metric_scope.unit is None` 且 `source_unit_explicit=False`，10 `paths==[]` 且 b1–b3 无 evidence；10 题 judgments 只出现 grade 2，**无 grade 0**，所有 `judgment_pool_status=pending`；`binding.py` 仅给 direct anchors 记 grade 2，其他页保持未判（40–42 行）；HR-02 的 fixture `unjudged` 仍为 None（HR02 verify 62 行），未标页没有自动判 0。 |
| 7 | 调用/候选/图扩展/字节/墙钟/HTTP/H 额度的约束与失败处理 | **PASS（核心）；有 P3 观测/配置项** | [runner.py](../../aika/hybrid_runtime/runner.py) 16–33、86–163；[providers.py](../../aika/hybrid_runtime/providers.py) 118–170；[ROUTES.md](ROUTES.md) 20–22 | 每次调用先预留再访问工厂（91/94 行）；`max_calls` 上限实测（FULL `max_calls=4` 时 G 前失败、4 次预留、evidence 空）；候选深度 20、final_k=3、上下文 12000 可用 `Budget` 配置；整页超预算跳过；墙钟软检查（`deadline_type` 明示）；HyDE 独立探针确认 45 秒、192 tokens、thinking disabled、无重试、2 次全局预留、第 3 次拒绝、失败也占额度、密钥不入 ledger；失败/超时 trace 清空 evidence（156–160 行），不降级为另一组成功；`full-v1/v2/v3` 均保留 failed 且 evidence=0。**P3**：ROUTES 的每路由最大调用（1/1/2/4/3/5）只靠固定代码路径保证，`Budget.max_calls` 对六组统一为 5；见 P3-01。 |
| 8 | 实测范围准确性：B/BVG 成功、FULL 三次失败、线上图 0、512 与 2048 区分 | **PASS（记录与资产）；真实 H/FULL 未验证** | [preflight/b-v1.json](preflight/b-v1.json)、[preflight/bvg-v1.json](preflight/bvg-v1.json)、[preflight/full-v1.json](preflight/full-v1.json)、[full-v2.json](preflight/full-v2.json)、[full-v3.json](preflight/full-v3.json)；[resource-usage.json](resource-usage.json)；[service-discovery.json](service-discovery.json) | B 轨迹 `ok` 且独立重跑逐项相同；BVG 轨迹 `ok`，调用恰为 B/V/G，各 20 候选、3 页/11980 字节；FULL v1 为 `ValueError`、0.0001s（配置检查，未发 HTTP），v2 `URLError`、v3 `HTTPError 401`，三者 evidence 均空；HyDE ledger 恰 2 条预留，response 1 为 URLError、response 2 为 401，usage 均为 null；Neo4j 快照 1219 边全部 `annual_000938_2025`，初始 corpus-manifest 0 条落页，v3 隔离 CSV 图 918 条；PG 只读记录 6189 块/61 报告/Qwen 2048 维；本地 BGE 512 维不冒充线上 2048 维。**真实 H→V2→融合的完整 FULL 未成功，属于未验证，不是 PASS。** |
| 9 | 历史文件、RR-01、其他任务、Git 与共享 DB 保护 | **PASS** | [preservation.json](preservation.json)；[features.json](../project-tracking/features.json)；[HANDOFF.md](../project-tracking/HANDOFF.md)；[PROGRESS.md](../project-tracking/PROGRESS.md) | 对 `/tmp` before-hashes 复算：994 个文件 → 7 个变更（AGENTS/DECISIONS/HANDOFF/HYBRID-RETRIEVAL-HANDOFF/PROGRESS/features/tests/test_task_gate.py）+ 57 个新增，与 preservation 的集合**完全一致**；`docs/hr01/`、`docs/hr02/`、RR-01 相关路径变更数 0；features 仅 HR-03 任务和 HR 流白名单增加 HR-03，其余任务逐项不变；`tests/test_task_gate.py` 仅 `test_real_inventory_allows_only_...` 一个函数变化，其余函数与门禁实现未变；HANDOFF/PROGRESS/DECISIONS/HYBRID 均为前置追加或末尾追加；HEAD/分支未变；DB 脚本为 `BEGIN READ ONLY`/只读 MATCH；无 10×6、无模型评分、无 HR-04 启动。 |
| 10 | 独立审查是否完成、是否可作为验收 | **PASS（本文件完成独立审查）；验收未验证** | 本文件；[review-packet.md](review-packet.md) 3、28–30 | 本审查由独立上下文执行，未采信实施者自查或“已有测试通过”作为唯一依据，另行做了六组探针、CLI 重放、向量/npz 解析、CSV 重算、HyDE mock、预算边界、preservation 复算。**但这不是人类审核、不是用户批准、不是正式验收**；README/current/artifact-manifest 的 `pending` 未被本文件改写；真实 HyDE/FULL 与人审仍未完成，故不能写 done。 |

## 4. 发现的问题（未改代码，仅报告）

### P2-01：artifact-manifest 未封存关键证据记录

- 事实：manifest 的 27 个文件包含实现、测试、README/ROUTES/review-packet、五份 preflight 和三类数据 manifest，但**不包含** [verification.json](verification.json)、[resource-usage.json](resource-usage.json)、[preservation.json](preservation.json)、[current.json](current.json)、[service-discovery.json](service-discovery.json)、[corpus-manifest.json](corpus-manifest.json)、[corpus-v2-manifest.json](corpus-v2-manifest.json)、[vector-manifest.json](vector-manifest.json)、[logs](logs) 以及 bound-v2 的 private cases/anchor-map。
- 影响：这些文件承载“实际用量/失败/保护范围/绑定内容”等审查结论；manifest 不能证明它们在审查后未被改写。虽然 corpus/v3、vector、bound-v2 的关键数据通过各自 manifest 形成传递哈希（我核对了 `bound_cases_sha256`、`input_cases_sha256`、corpus/index 哈希均匹配），但属性为“用量、失败、保护”的记录没有传递封存。
- 最小修复建议：新增 `docs/hr03/evidence-manifest.json`（或扩展 artifact-manifest），封存上述证据文件与 logs 的 SHA-256；重跑时只读校验，不改旧文件。

### P2-02：preservation 依赖 `/tmp` 快照，仓库内无持久摘要

- 事实：[preservation.json](preservation.json) 只引用 `/tmp/aika-hr03-k0ldj_x6/before-hashes.json`，没有把该快照的摘要或 994 项清单存入仓库；本次审查读取后计算其 SHA-256 为 `90705b20...`。`/tmp` 清理/重启后，该证据不可复核。
- 影响：`all_existing_HR01_HR02_bytes_unchanged` 等结论失去可重复的基线来源；当前只能依赖本次审查的临时复算和 HR-02 旧清单（后者不含 HR-01 文件）。
- 最小修复建议：在 `docs/hr03/` 下保存 before-hashes 的摘要 + 统计/差异清单（或直接保存压缩后的清单），并在 preservation.json 中记录该文件哈希与生成命令；不要重写旧 HR02 清单。

### P3-01：每路由最大调用未单独强制

- 事实：[ROUTES.md](ROUTES.md) 表列 1/1/2/4/3/5，但 [runner.py](../../aika/hybrid_runtime/runner.py) 23 行 `max_calls=5` 为全局默认；实际调用序列固定，六组实际次数正确，但 `trace.budget.max_calls` 对所有组都是 5。若未来代码路径多一次调用，BVH 可能在未触发预算前超过 4。
- 影响：文档承诺与运行时约束有间隙；当前无实际越界。
- 最小修复建议：按 `VARIANTS` 派生每路由上限（并对每次 `call()` 断言不超过该组上限），或在 trace 记录 `variant_max_calls`。

### P3-02：vector manifest 未记录 tokenizer 库版本

- 事实：契约要求“模型身份、文件哈希、维度、分段/聚合及 tokenizer 版本记录”；[vector-current-manifest.json](vector-current-manifest.json) 记录了 fastembed/numpy/onnxruntime、模型文件哈希、512 维和分段/池化，但没有 `tokenizers` 版本。`tokenizers 0.23.3` 只出现在 [logs/runtime-dependencies.json](logs/runtime-dependencies.json) 的未封存运行环境记录里。
- 影响：模型身份在 tokenizer 库升级后仍可能显示同一 manifest；可复核性不足。
- 最小修复建议：把 `tokenizers` 版本加入 vector manifest（模型文件哈希保留）。

### P3-03：G 的 docstring 仍称 Neo4j，当前实际为 CSV 隔离图

- 事实：[corpus.py](../../aika/hybrid_runtime/corpus.py) 165 行 docstring 写 “actual Neo4j source snapshot”，而 [corpus-v3-manifest.json](corpus-v3-manifest.json) 的 `graph.backend` 明确为 “isolated curated_merged CSV source graph; not live Neo4j”。
- 影响：读者可能误以为 G 查询的是线上 Neo4j；不影响实际行为，但与“不冒充线上图”的声明有文字冲突。
- 最小修复建议：把 docstring 改为“实际来源图快照（CSV 或 Neo4j 快照）”，并明确当前 backend。

### P3-04：被排除图边只有聚合计数，无逐边排除台账

- 事实：`build_corpus` 记录 `outside_scope_or_invalid_page=8801`、`unlocated_quote=820` 的聚合数（[corpus.py](../../aika/hybrid_runtime/corpus.py) 85–99），没有为 9621 条被排除边保存逐边原因/关系 ID。918 条纳入边有逐边 [graph-source-audit.jsonl](runtime/graph-source-audit.jsonl)（918 条，relation_id 唯一）。
- 影响：纳入边可逐条追溯；排除边只能复核总数；“无出处/未匹配边排除并记账”若被解释为逐边记账则不完整。
- 最小修复建议：为排除边追加 `excluded-edge-audit.jsonl`（relation_id、原因、页码/引文哈希），或在 manifest 明确“仅聚合记账”的边界。

### P3-05：H 失败调用缺少 model/prompt/ledger 关联字段

- 事实：`full-v1/v2/v3` 的 `calls[H]` 只有 `channel/query/hash/status/provider/error_type/elapsed`（例如 full-v1 的 H 记录无错误信息、无 prompt_bytes、无 reservation）；模型/用量/401 在 [runtime/hyde-ledger.jsonl](runtime/hyde-ledger.jsonl) 与 `hyde-response-*.json`，两者未在 trace 中直接关联。
- 影响：跨文件追溯需要人工对应；失败原因（配置/URL/401）只能从 ledger/narrative 推断。
- 最小修复建议：在 H call 记录中写入 `prompt_bytes`、`requested_model`、`reservation`、`ledger` 路径/哈希；失败时保留 error message（脱敏后）。

### P3-06：G 的 500 次扩展上限被触发时没有显式标记

- 事实：独立探针构造 600 条边，`last_usage.expanded_edges` 恰为 500，但没有 `cap_reached` 字段；`trace.calls[G].usage` 只含 `matched_seed_names/expanded_edges/matched_pages`（[corpus.py](../../aika/hybrid_runtime/corpus.py) 206 行）。
- 影响：读者无法区分“正好 500 次”与“因上限截断”；可能误判图检索覆盖面。
- 最小修复建议：在 `last_usage`/trace 增加 `expansion_cap=500` 与 `cap_reached` 布尔值。

### P3-07：构建/绑定入口没有保存可直接重放的 argv

- 事实：[operation-ledger.json](operation-ledger.json) 以叙述方式记录 “build_corpus ... / build_vectors for corpus-v2 / finalize_indexes / binding.bind”，但没有保存 `build_corpus(root,target,snapshot)` 的 snapshot 参数、`bind` 的 input/output 参数或可执行脚本；仓库内的 [finalize_indexes.py](finalize_indexes.py) 只做 v2/v3 对齐检查。
- 影响：可依据 manifest 校验现有资产，但不能从仓库一键重建 corpus/graph/vectors/bound-v2；重放需要读源码和叙述。
- 最小修复建议：新增只读/一次性构建脚本或在 operation-ledger 中记录精确 argv；不覆盖旧产物。

### P3-08：CLI 只暴露 `--context-bytes`，final_k 等仅代码级可配

- 事实：[__main__.py](../../aika/hybrid_runtime/__main__.py) 17 行只提供 `--context-bytes`；`Budget` 的 final_k/candidate_depth/wall_seconds/max_calls/rrf_constant 只能在 Python 调用层配置。契约第 5 条要求“最终 K 和统一上下文预算可配置”。
- 影响：工程预检只能使用默认 K=3；若要改变 K 需写自定义调用。
- 最小修复建议：增加对应 CLI 参数并写入 trace budget（保持默认值不变）。

### P3-09：私有任务文件被拒时是 traceback 而非友好错误

- 事实：独立 CLI 测试把含 `gold` 的任务放入临时文件，退出 1 且不产出 trace（安全行为正确），但 stderr 是 `ContractError: public task contains private/unexpected fields` traceback，而不是 `parser.error`。
- 影响：拒绝路径正确，只是可读性/运维体验问题。
- 最小修复建议：在 `__main__` 捕获 `ContractError`，输出明确错误并退出 2。

### P3-10：`verify.py` 的覆盖仍小于本次人工复核范围

- 事实：[verify.py](verify.py) 已检查 corpus/graph/vector/binding/preflight/links/AST/manifest，但没有断言：
  - [resource-usage.json](resource-usage.json) 的 4 次 V 查询与轨迹一致；
  - bound-v2 manifest 的 `bound_cases_sha256`/`input_cases_sha256`；
  - 排除边 8801/820 的独立重算；
  - `full-v1` 的 H 为配置失败且无 ledger 预留、`full-v2` 为 URLError（只断言最后一条 401）；
  - `service-discovery.json` 的 PG/Neo4j 记录与 runtime 快照一致。
- 影响：这些点若被单点改动，现有 `verify.py` 仍可能通过；本次审查已逐项另行核对。
- 最小修复建议：把上述检查加入 `verify.py`（只读），并在输出中区分“结构一致”与“真实集成”。

### P3-11：`logs/git-worktrees.json` 暴露其他 worktree 的 branch/HEAD（仅元数据）

- 事实：[logs/git-worktrees.json](logs/git-worktrees.json) 记录 `/home/sanmu/AIQASYS` 与 `/home/sanmu/AIQASYS-rr01-p2` 的 branch/HEAD。该命令是 `git worktree list`，只读本仓库 `.git` 元数据，未读取/操作目标目录文件、解释器或产物；preflight 脚本中也没有对这两个路径的访问。
- 影响：不构成文件访问越界，但会把另一会话的 branch/HEAD 写进本阶段日志；若对外分享日志需注意。
- 最小修复建议：保留该记录但在 ROUTES/README 明示“仅 git worktree metadata，不读取目标 worktree 内容”；或对日志做路径脱敏。

### P3-12：preflight trace 未记录生成时的实现哈希；v1 失败属“适配前”历史

- 事实：五份 preflight 的 `provenance` 只有 corpus/task 文件哈希；没有 runtime/artifact hash。`full-v1.json`（13:28）在 H 适配前生成，H 为 `ValueError` 且 0.0001s；`full-v2`（13:29）和 `full-v3`（13:31）在适配后生成。当前 [providers.py](../../aika/hybrid_runtime/providers.py) 129–131 行会把官方 `/anthropic` 归一为官方 OpenAI 端点，因此用当前代码重放 v1 不会得到同一配置失败，而会尝试 HTTP。README/PROGRESS 已写明“适配前”，但 trace 本身不携带该版本标识。
- 影响：v1 失败不能由当前实现原样重放；若读者不结合 operation-ledger，会误以为当前代码仍会配置失败。失败记录本身保留正确。
- 最小修复建议：在 trace `provenance` 增加 `runtime_version` + `artifact_manifest_sha256`（或 code hash），并在 v1 记录中注明“pre-normalization”；不覆盖旧 trace。

### P3-13：resource-usage 未单列 official origin HEAD 连通性诊断

- 事实：[operation-ledger.json](operation-ledger.json) 93–96 行记录一次 “official origin HEAD diagnostic (escalated, no auth/model tokens)” 返回 HTTP401；[resource-usage.json](resource-usage.json) 的 `http_attempts_reserved`/`results` 只列两次 HyDE chat 请求，未把这次非 chat 诊断单列。
- 影响：若读者把“两次远程请求上限”理解为全部网络请求，会低估实际远程 HTTP 次数；该诊断无 auth/model tokens，通常不计模型费用，但仍是第三个远程 HTTP 观察。
- 最小修复建议：在 resource-usage 增加 `diagnostic_http_requests`（类型、无凭据、无模型 usage、是否计费未知），并说明不计入 HyDE chat 配额。

## 5. 总体结论与未验证项

- **核心离线合同：PASS（限定范围）**。六组路由/H 语义/禁用通道/公开输入/证据追溯/图方向与时点/08 AND/09 单位边界/10 缺边/预算与失败处理/历史保护，在本审查的代码阅读、独立探针、CLI 重放、资产生成核验和 preservation 复算范围内均未发现 FAIL 级功能缺陷。
- **未验证（不能写成 PASS）**：
  1. 真实 HyDE 成功、真实 H→第二次 V→两级融合的 FULL 端到端；当前只有 `full-v1/v2/v3` 失败记录。
  2. 真实 BGE 推理未在本审查重跑；本审查只验证了模型/索引/向量的身份、维度、哈希、分段统计和保存的 V 轨迹。BVG 轨迹未重放（无模型调用授权/环境）。
  3. 共享 PostgreSQL/Neo4j 未由本审查重新连接；只核对了只读快照与 `service-discovery.json`/`postgres-readonly.txt`。线上九报告图谱覆盖为 0 的结论来自快照，不是新一轮线上查询。
  4. 人类/用户对 HR-03 的验收、正式实验基线、费用/token 政策、10×6 效果比较均未执行。
- **不是验收通过**：本文件不把“31 项测试通过”或“B/BVG 成功”当作 HR-03 完成；不把 `verify.py` 的结构一致性当作真实集成；不把本独立审查当作人类批准。HR-03 应保持 **in_progress**，不推进 HR-04。
- 本审查未修改 `features.json`、`current.json`、`artifact-manifest.json`、`README.md`、`verification.json`、`preservation.json` 或任何实现/测试文件；README/current/manifest 仍显示 `independent_review: pending` 是实施记录的历史状态，需由用户/授权流程决定是否更新。

## 6. 待用户/实施会话处理

1. 若要使 HR-03 进入真实集成验收：在有效 DeepSeek 鉴权环境，以**新的预检版本和明确额度**重跑 FULL/HyDE；保留本轮三次失败，不使用旧 trace 冒充成功。不要在本审查后自动重试模型请求。
2. 决定是否接受/修复 P2-01（证据封存）、P2-02（preservation 持久化）及 P3 列表；若修复，按新轮次追加，不覆盖本文件或旧失败记录。
3. 由用户或授权流程处理 `review_status`/`independent_review` 字段与 HR-03 状态；本审查不自行改 done。
4. 若要对外发布日志，先处理 P3-11 中其他 worktree 的 branch/HEAD 元数据暴露。
5. 任何“通过”的决定仍需人类/用户明确表达；沉默、未回复或本文件本身都不构成批准。

## 7. 附：本审查使用的主要文件

- 合同/入口：[HR-03-contract.md](../project-tracking/HR-03-contract.md)、[README.md](README.md)、[ROUTES.md](ROUTES.md)、[review-packet.md](review-packet.md)、[current.json](current.json)。
- 实现：[runner.py](../../aika/hybrid_runtime/runner.py)、[providers.py](../../aika/hybrid_runtime/providers.py)、[corpus.py](../../aika/hybrid_runtime/corpus.py)、[binding.py](../../aika/hybrid_runtime/binding.py)、[__main__.py](../../aika/hybrid_runtime/__main__.py)。
- 测试/核验：[test_hybrid_runtime.py](../../tests/test_hybrid_runtime.py)、[test_hybrid_eval.py](../../tests/test_hybrid_eval.py)、[verify.py](verify.py)、[checks.py](checks.py)、[HR02 verify](../hr02/verify.py)、[HR01 validate](../hr01/validate.py)。
- 数据/轨迹：[corpus-v3-manifest.json](corpus-v3-manifest.json)、[vector-current-manifest.json](vector-current-manifest.json)、[bound-v2/manifest.json](bound-v2/manifest.json)、[preflight](preflight)、[verification.json](verification.json)、[resource-usage.json](resource-usage.json)、[preservation.json](preservation.json)、[service-discovery.json](service-discovery.json)、[operation-ledger.json](operation-ledger.json)。
- 既有约束：[features.json](../project-tracking/features.json)、[HANDOFF.md](../project-tracking/HANDOFF.md)、[PROGRESS.md](../project-tracking/PROGRESS.md)、[DECISIONS.md](../project-tracking/DECISIONS.md)、[AGENTS.md](../project-tracking/AGENTS.md)。
