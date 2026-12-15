# DTO 可选字段自声明：把旧检查点兼容规则移回 DTO

2026-12-15 · 依据架构扫描候选 06（`/tmp/architecture-review-20261215-055427.html`）与 grilling 决定（Q1–Q7，全部按推荐项）。

## Problem Statement

通用 DTO codec `decode_result` 里有一个针对具体类型的例外：当缺失字段恰好是 `EvidenceCard` 的 `source_type` 时补空串，其余缺失一律拒绝。旧检查点兼容规则（D-062）本身是对的；问题在于这条规则住得离 DTO 最远：

- `EvidenceCard` 自己已经声明了 `source_type: str = ""`，并让 `to_dict()` 在空值时省略该键；但“旧检查点可以缺这个字段、缺失时解码为 `""`”只存在于通用 codec 的 `cls.__name__ == "EvidenceCard"` 与 `missing == {"source_type"}` 比较里。
- 下一个可选字段需要回到通用投影层改条件，并考虑多字段、默认值、声明与 allowlist 的关系；通用投影层持续知道具体 DTO 与具体字段名。
- 旧检查点兼容目前只在 `decode_result` 层有一条测试，没有旧图检查点中嵌套 `EvidenceCard`（`raw_cards`、`evidence_cards`、`candidate_entries`、`candidates` 等）缺失该字段的回归。
- `docs/research-state.md` 的 codec 契约仍写“校验缺失/多余字段”，未体现显式声明的旧检查点可选字段。

需要区分两件事：`result_types()` 的 allowlist 仍按类型名列出全部 DTO，它是 closed-types 安全边界，本候选不改；要移除的是 codec **行为**里对具体 DTO 类型名与字段名的分支。

## Solution

由 DTO 自己声明哪些字段允许在旧检查点里缺失、缺失时用什么值解码；`decode_result` 只读取该声明并做投影，不再出现具体 DTO 名或字段名的行为分支。`EvidenceCard` 声明 `source_type` 的缺失默认值为 `""`。

声明协议是 DTO 类方法 `checkpoint_optional_fields() -> dict[str, Any]`，返回 `{字段名: 旧检查点缺失时的解码默认值}`。dataclass 与 BaseModel 共用同一条 codec 路径；DTO 侧不 import codec，不新增模块。声明 fail-closed：声明必须指向真实字段；未声明缺失（即使字段有默认值）、未知/多余字段仍拒绝；声明默认值仍经过既有类型与计数校验。旧硬编码分支删除且不留兼容 shim。

对外行为与版本号严格不变：旧检查点缺 `source_type` 仍按 `""` 解码；新检查点（含字段）与 `encode_result` 写全字段的行为不变；`EvidenceCard.to_dict()` 空 `source_type` 省略不变；`decode_result` 的接受/拒绝除“声明字段缺失”外严格不变；只把“声明住址”从 codec 移回 DTO。变更面限定在候选 06，不顺手迁移其他 DTO 或修复既有债。

## User Stories

1. 作为维护者，我希望“哪些字段可在旧检查点缺失、缺失时用什么值解码”由 DTO 自己声明，以便下一个可选字段只改拥有该字段的 DTO，不回到通用 codec。
2. 作为维护者，我希望通用 codec 不再按 DTO 名或字段名做行为分支，以便 closed-types 投影层只做投影、不再积累按类型特判。
3. 作为维护者，我希望声明同时给出字段名和缺失时的解码默认值，以便旧检查点解码默认值可与字段当前默认值独立演进。
4. 作为维护者，我希望同一个 `checkpoint_optional_fields()` 协议同时适用于 dataclass 与 BaseModel，以便将来任一类 DTO 都能用同一语法声明，不必再发明第二套字段标记。
5. 作为维护者，我希望 DTO 不需要 import codec、也不新增模块，以便依赖方向保持为 codec 读取 DTO，而不是 DTO 依赖投影层。
6. 作为维护者，我希望声明有误（非 mapping、非字符串键、指向不存在字段、不可调用）时在每次解码该 DTO 时都抛 `ValueError`，即使本次 payload 字段齐全，以便拼错声明不会悄悄让旧检查点兼容失效。
7. 作为维护者，我希望缺失字段填入声明默认值后仍经过既有 `validate_type` 与计数校验，以便声明默认值类型不符时像坏 payload 一样被拒绝。
8. 作为维护者，我希望未声明的缺失字段仍被拒绝，即使该字段有 dataclass/BaseModel 默认值（如 `QuestionPlan.topics`），以便旧检查点兼容是显式 opt-in，而不是“有默认值就可缺”。
9. 作为维护者，我希望未知/多余字段仍被拒绝，以便 closed-types 安全边界不变。
10. 作为维护者，我希望 allowlist 与可解码 DTO 集合不变，只有显式列出的 DTO 类型可被解码，以便声明协议不扩大可解码类型面。
11. 作为维护者，我希望旧的 `cls.__name__ == "EvidenceCard"` 分支及其注释被删除且不留兼容 shim，以便代码里只剩一套旧检查点兼容机制。
12. 作为维护者，我希望本批只让 `EvidenceCard.source_type` 声明为旧检查点可选，不顺手把其他有默认值的 DTO 字段改成可缺，以便变更面严格限定在候选 06。
13. 作为维护者，我希望旧检查点缺 `source_type` 时解码结果仍为 `""`、新检查点解码结果不变、`encode_result` 仍写全字段，以便 D-062 兼容与 wire 形态逐字保真。
14. 作为维护者，我希望 `EvidenceCard.to_dict()` 在 `source_type` 为空时仍省略该键，且从 dict 重建卡片的其他路径（审计、重水化、导入）不变，以便 D-062 的展示与请求兼容不被波及。
15. 作为维护者，我希望 `schema v3`/`runner v2`/`codec v1` 与所有既有错误边界不变，以便旧数据兼容结论保持 D-062 所述。
16. 作为复核人，我希望旧图检查点中嵌套的 `EvidenceCard`（`raw_cards`、`evidence_cards`、`candidate_entries`、`candidates` 等）缺少 `source_type` 时仍能解码，且恢复结果等于原图、再编码包含该字段，以便真实旧检查点路径有回归保护。
17. 作为复核人，我希望既有 codec 严格性/损坏检查/往返测试与既有旧 `EvidenceCard` 用例断言一字不改并全部通过，以便保真由旧基线证明而非新实现自证。
18. 作为复核人，我希望用合成 dataclass 与合成 BaseModel（经测试内临时 allowlist 覆盖、生产 allowlist 不变）验证通用机制：声明字段缺失→声明默认值、未声明有默认值字段缺失→拒绝、多余字段→拒绝、声明指向不存在字段→拒绝、声明默认值类型不符→拒绝，以便证明机制不依赖 `EvidenceCard`。
19. 作为复核人，我希望有结构断言钉住 `aika/research_results.py` 不再出现 `source_type` 字面、`decode_result` 不再点名 `EvidenceCard`，以便“codec 不再认识具体类型”不会回退。
20. 作为复核人，我希望新测试放在既有 `tests/test_research_graph_state.py`（机制/合成/旧图/结构）与既有 `tests/test_ai_business.py`（旧 `EvidenceCard` 用例保留），不新建测试文件、不改 `tests/conftest.py`/`init.sh` 登记，以便测试组织与既定 seam 一致。
21. 作为复核人，我希望旧检查点中 `EvidenceCard` 除 `source_type` 外的其他默认字段缺失仍被拒绝，以便兼容白名单精确到唯一字段，而非整类宽松。
22. 作为未来 DTO 作者，我希望 codec 的模块/函数文档说明声明协议与约束（返回 mapping、只能声明真实字段、默认值要能被字段类型校验接受），以便以后新增可选字段照此声明。
23. 作为未来维护者，我希望 `DECISIONS.md` 新增 D-075 记录候选 06 的协议、删除旧分支、严格保真、测试与未验证范围，以便“旧检查点兼容规则住在 DTO”可追溯。
24. 作为未来读者，我希望 `GLOSSARY.md` 增加“检查点可选字段（checkpoint optional field）”术语，以便文档与代码使用同一词。
25. 作为复核人，我希望 `docs/research-state.md` 的 codec 契约、`docs/ARCHITECTURE.md` 的 D-062/codec 说明与 `docs/QUALITY.md` 的批次记录同步，以便文档不再说“codec 一律校验缺失字段”。
26. 作为交付复核人，我希望本批按单卡 TDD（先红后绿）、定向离线回归、`git diff --check`、批次收尾双轴 code-review、全量 `init.sh check`/`test` 与隔离 Vite 投资研究浏览器子集收尾，不推送、不改写历史，以便小重构也具备完整证据。

## Implementation Decisions

### 1. 声明协议（DTO 侧）

- 协议是 DTO 类上的类方法：`@classmethod def checkpoint_optional_fields(cls) -> dict[str, Any]`，返回 `{字段名: 旧检查点缺失时的解码默认值}`。
  - 字段未出现在映射中 → 该字段缺失仍视为损坏检查点。
  - DTO 未定义该方法 → 等价于无任何旧检查点可选字段（保持严格）。
  - 返回的 mapping 同时声明“哪些字段可缺”与“缺失时用什么值”；缺失时以 mapping 值为准，不要求等于字段自身的默认值，也不要求被声明字段带字段默认值（映射本身提供缺失值）。
  - 声明默认值应为可安全复用的值（本批唯一声明为不可变 `""`；未来如声明可变默认值，应由 DTO 在每次调用时新建或在文档中说明）。
- `EvidenceCard`（`aika/professional_qa.py`，result allowlist 中的 frozen dataclass）新增该 classmethod，返回 `{"source_type": ""}`；`source_type: str = ""` 字段定义与 `to_dict()` 均不改。
- 协议对 dataclass 与 BaseModel 相同；读取的是类方法本身（继承的类方法自然可用），不引入注册表、基类、模块或专用标记类型；DTO 侧不 import `aika.research_results`。
- 本批只声明 `EvidenceCard.source_type`；其他 DTO 的所有默认字段都不声明为检查点可选。
- 不新增模块；`aika/research_results.py` 不新增公开函数/常量，声明读取保持私有；公开协议只有 DTO 类方法。

### 2. codec 行为（`aika/research_results.py`）

- `result_types()` allowlist 原样保留（仍按类型名列出全部 DTO，包括 `EvidenceCard`）。
- `decode_result` 在解出 allowlisted DTO 后，从该 DTO 类读取声明，fail-closed 校验：
  1. 未定义 `checkpoint_optional_fields` → 声明为空。
  2. 同名属性存在但不可调用、返回值不是 mapping、或键不是字符串 → 抛 `ValueError`。
  3. 声明键必须全部是该 DTO 的真实字段（dataclass fields 或 BaseModel `model_fields`）；出现不存在的字段 → 抛 `ValueError`。该校验对该 DTO 的每次解码都执行，即使本次 payload 字段齐全。
  4. 声明默认值的类型不做独立的读取期校验；当缺失字段被填入声明默认值后，继续走既有 `validate_type` 与 `_validate_counts`，类型/计数不符时抛与坏 payload 相同的 `ValueError`。
- 缺失/多余判断：
  - `missing = 字段全集 - payload 键`；`extra = payload 键 - 字段全集`。
  - `extra` 非空，或 `missing` 中存在未声明字段 → 抛既有 `ValueError("Missing or unexpected DTO fields")`（错误信息保持不变）。
  - 仅声明字段允许缺失；把它们以声明默认值补入 payload 后再递归解码。
- 已存在于 payload 的声明字段使用 payload 值，声明默认值不生效；嵌套任意深度的 DTO 走同一路径。
- 补齐后仍按既有顺序执行：递归解码子值 → 逐字段 `validate_type` → `_validate_counts` → `cls(**decoded)` / `cls.model_validate(decoded)`。
- 删除 `cls.__name__ == "EvidenceCard"` 与 `missing == {"source_type"}` 分支及其注释，不留兼容分支或 shim；`aika/research_results.py` 中不再出现 `source_type` 字面，`decode_result` 不再点名任何具体 DTO。allowlist 中的 `EvidenceCard` 仍保留。
- 不修改 `encode_result`、`validate_type`、`_validate_counts`、`_hints` 的行为。
- 在 codec 的模块/函数文档中说明声明协议与约束（泛化措辞，不写具体 DTO 名），供未来 DTO 作者遵循。

行为矩阵（改造前后）：

| 场景 | 改造前 | 改造后 |
| --- | --- | --- |
| 旧检查点 `EvidenceCard` 缺 `source_type` | 解码为 `""` | 仍解码为 `""` |
| 新检查点 `EvidenceCard` 含 `source_type` | 按 payload 值解码 | 不变 |
| `EvidenceCard` 缺 `source_type` 之外的其他默认字段（如 `source`） | 拒绝 | 仍拒绝 |
| `QuestionPlan.topics`（有 `default_factory`）缺失 | 拒绝 | 仍拒绝 |
| 任意 DTO 多余/未知字段 | 拒绝 | 仍拒绝 |
| 声明指向不存在字段/声明形态错误 | 不适用 | `ValueError`（fail-closed） |
| 声明字段缺失且声明默认值类型不符 | 不适用 | `ValueError` |

### 3. 范围与保真边界

以下内容严格不变：

- 旧检查点兼容集合只含 `EvidenceCard.source_type`；缺失默认值仍为 `""`；其他任何字段缺失仍拒绝。
- `encode_result` 仍写全字段（含空字符串 `source_type`）；新检查点 wire 形态不变；`to_dict()` 在空 `source_type` 时仍省略键。
- `decode_result`/`decode_graph_state` 对既有合法/非法输入的结果、错误边界、返回类型、相等性不变；`validate_type`/计数校验/`_hints`/allowlist 不变。
- 从 dict 重建 `EvidenceCard` 的路径（`research_audit_store`、`research_runtime.rehydrate`/导入卡片、`to_dict` 消费方）不改。
- `schema v3`/`runner v2`/`codec v1`、审计/计划/核验/发布/Web/前端不改；D-062 的 `source_type` 语义不重开。
- 既有测试、fixture 与断言不改；不修任何既有缺陷；不混入候选 01–05 或新功能。
- 不新增模块、测试文件、公开 helper、测试分类或 `init.sh`/`conftest.py` 登记。

### 4. 文档与决策

- `DECISIONS.md` 新增 **D-075**：记录候选 06 的声明协议（`checkpoint_optional_fields()` 返回字段→缺失默认值；`EvidenceCard.source_type` 声明 `""`）、codec 删除具体类型/字段分支且 allowlist 不变、失败即拒绝的声明校验、严格保真与版本不变、为什么采用类方法声明、测试与未验证范围；引用 D-062 且不改写 D-062。
- `GLOSSARY.md` 新增“检查点可选字段（checkpoint optional field）”：DTO 显式声明的、允许在早期检查点缺失的字段及缺失时解码默认值；未声明缺失与多余字段仍视为损坏检查点；由 DTO 类方法声明、codec 只读声明；本批唯一实例为 `EvidenceCard.source_type`。
- `docs/ARCHITECTURE.md`：更新 D-062 相关旧检查点兼容说明与 P7 严格 codec 说明，写清旧检查点缺 `EvidenceCard.source_type` 由 DTO 声明补齐、codec 不再按类型名/字段名特判、其他缺失/多余仍拒绝、版本不变。
- `docs/research-state.md`：codec 契约句改为“除 DTO 显式声明的检查点可选字段外，校验缺失/多余字段；声明的缺失字段以声明默认值解码”，保持其余契约文字不变。
- `docs/QUALITY.md`：追加本批记录（TDD 红绿、定向命令与计数、保真证据、`git diff --check`、未验证范围与批次收尾安排）。
- 不改 D-062～D-074 既有文本；不重写与本批无关的决策或文档。

### 5. 交付与验证切分

- 单张任务卡 `01`：DTO 声明协议 + `EvidenceCard` 声明 + codec 改动 + 机制/严格性/旧检查点回归测试 + D-075/文档（规划阶段已写入的 D-075、GLOSSARY、`docs/research-state.md`、`docs/ARCHITECTURE.md` 与 `docs/QUALITY.md` 草稿由本卡核对并定稿）；无前置依赖。
- TDD：先写会红的测试（合成 DTO 声明机制、结构断言、`EvidenceCard` 声明），实现后转绿；既有旧检查点用例在改造前后都通过，作回归保护。
- 卡内运行定向离线测试（见 Testing Decisions）与 `git diff --check`，结束前保持工作树干净并提交 commit（不推送）。
- 批次收尾由 lead 统一执行：以规划提交为固定点的双轴 code-review、全量 `init.sh check`/`init.sh test`、隔离 Vite 投资研究浏览器子集；不改写历史、不推送。

## Testing Decisions

**好测试**：只经公开 seam 断言外部可观察行为（`decode_result`/`encode_result`、`decode_graph_state`/`encode_graph_state`、`EvidenceCard.checkpoint_optional_fields()`、既有公开入口）；不 import 私有名、不 import 其他测试模块；合成 DTO 只在测试内注入，不改变生产 allowlist；既有断言与 fixture 不改。

**测试 seam**（均为既有 seam，不新增模块或测试文件）：

1. **图检查点最高 seam**（`tests/test_research_graph_state.py`）：旧图检查点中嵌套 `EvidenceCard` 仍可解码。构造 `encode_graph_state(graph(), **META)`，递归删除所有 `{"dto": "EvidenceCard"}` 的 `fields` 中的 `source_type`（覆盖 `raw_cards`、`evidence_cards`、`candidate_entries`、`candidates` 等路径），JSON 往返后 `decode_graph_state` 应等于 `graph()`，所有恢复卡片 `source_type == ""`，再编码包含该字段。
2. **codec 公开 seam**：真实 `EvidenceCard` 旧 payload 经 `decode_result` 解码（既有 `tests/test_ai_business.py::test_old_evidence_card_dto_without_source_type_is_still_decodable` 保持不动即覆盖）；另验证 `EvidenceCard` 其他默认字段缺失仍被拒绝（例如从编码 payload 删除 `source`，期望 `ValueError`）。
3. **合成 DTO seam**（`tests/test_research_graph_state.py`）：测试内定义合成 dataclass 与合成 BaseModel，各自带 `checkpoint_optional_fields()`；用 `monkeypatch.setattr(aika.research_results, "result_types", lambda: {**原表, 合成类名: 合成类})` 临时进入 codec（注意 patch 的是 `aika.research_results.result_types` 模块属性，不是测试文件已导入的名字；monkeypatch 自动还原；生产 allowlist 与 `result_types()` 不变）。
   - 合成 dataclass：字段默认值与声明缺失默认值不同（如字段默认 `"current"`、声明 `"legacy"`），删除该字段后解码得 `"legacy"` 且类型保持；再编码包含该字段（证明声明值权威）。
   - 合成 dataclass：未声明但带默认值的字段缺失 → `ValueError`；未声明的必填字段缺失 → `ValueError`；多余字段 → `ValueError`。
   - 合成 dataclass：声明指向不存在字段 → 即使 payload 字段齐全也 `ValueError`；声明不可调用/非 mapping → `ValueError`；声明默认值类型不符且字段缺失 → `ValueError`。
   - 合成 BaseModel：声明字段缺失按声明默认值解码；未声明缺失/多余字段仍拒绝（至少各一例）。
4. **协议与结构 seam**（`tests/test_research_graph_state.py`）：
   - 断言 `EvidenceCard.checkpoint_optional_fields() == {"source_type": ""}`。
   - 结构断言：`aika/research_results.py` 源码不含 `source_type` 字面；`decode_result` 源码不点名 `EvidenceCard`；allowlist 仍包含 `EvidenceCard`（避免“为了去掉分支误删 allowlist 项”）。
5. **既有回归**：`test_corrupt_graph_checkpoint_is_rejected`（含 `pop('topics')`）、`test_allowlisted_dataclasses_roundtrip_without_type_loss`、`test_legacy_dto_imports_share_the_persisted_codec_identity`、`test_checkpoint_identity_and_configuration_are_bound`、`test_old_evidence_card_dto_without_source_type_is_still_decodable`、`test_query_result_codec_rejects_dynamic_types` 等断言不改并全部通过。

**TDD 红绿预期**：新增合成 DTO 用例（当前 codec 不读取声明，声明字段缺失会被拒）、`EvidenceCard.checkpoint_optional_fields()` 断言（方法不存在）与结构断言（当前 `research_results.py` 含 `source_type`/`EvidenceCard` 分支）先红；实现后转绿。既有旧检查点用例在改造前后都通过，不是红灯用例。

**放置与登记**：机制/合成/旧图/结构测试加入 `tests/test_research_graph_state.py`；`tests/test_ai_business.py` 保留既有旧 `EvidenceCard` 用例；不新建测试文件，不改 `tests/conftest.py` 与 `docs/project-tracking/init.sh` 的登记。

**卡内定向命令**（离线环境同 `init.sh` 的 `offline`）：

```
tests/test_research_graph_state.py tests/test_ai_business.py tests/test_research_query_reuse.py tests/test_source_metadata.py tests/test_qa_capabilities.py tests/test_research_resume.py tests/test_research_resume_integration.py tests/test_research_runtime.py tests/test_research_invalidation.py
```

（2026-12-15 基线收集 156 条；实现后记录实际 passed 计数与 `git diff --check` 结果。）

**未验证范围**：卡内不跑全量 `init.sh check`/`init.sh test` 与浏览器投资子集，留批次收尾统一执行；不连接真实模型、数据库或外部数据源；真实旧数据文件不重放（旧检查点由编码后删字段的合成 payload 模拟）。

## Out of Scope

- 任何行为变化：扩大旧检查点可缺字段集合；让新检查点省略字段或改变编码；改变空 `source_type` 的 `to_dict()` 省略；改变默认值（仍为 `""`）；改变错误信息/错误类型；提升 `schema`/runner/codec 版本；为旧代码读取新 DTO 做双向兼容。
- 审查或迁移其他 DTO 的任何默认字段（如 `QuestionPlan.topics`、`AgentResult.output`、`ArtifactEntry`/`SourceDependency` 的 pydantic 可选字段、`EvidenceCard` 其余 32 个默认字段）为检查点可选。
- 修改 allowlist、新增可解码 DTO、动态导入或放宽 closed-types 边界。
- 修改 `validate_type`、`_validate_counts`、`_hints`、`encode_result` 行为；新增公开 codec helper/常量。
- 修改从 dict 重建 `EvidenceCard` 的路径（`research_audit_store`、`research_runtime.rehydrate`/导入卡片、`to_dict` 消费方）、前端/Web、审计/计划/核验/发布、`data`/配置。
- 修复既有缺陷、重开 D-062～D-074、混入候选 01–05 或新功能。
- 新建模块/测试文件、改测试分类或 `init.sh`/`conftest.py` 登记、修改既有测试断言或 fixture。
- 卡内运行全量测试/浏览器测试、真实数据源、真实模型或真实浏览器验收。

## Further Notes

- 扫描基线 `bf88bc6`；规划固定点 `e973b7c`（候选 05 收尾，工作树干净、领先 origin 55 个提交；规划新增文件未提交）。队列次序 02 → 01 → 04 → 03 → 05 → 06，本批只做候选 06。
- 候选 06 标 Speculative：它没有复利效应，一条的收益就是一条；因此只搬这一条声明，不做通用“旧检查点迁移框架”。
- 现状事实（2026-12-15 核对）：
  - 唯一针对具体 DTO 的 codec 分支在 `aika/research_results.py` 的 `decode_result`（`cls.__name__ == "EvidenceCard"` 且 `missing == {"source_type"}`），含注释“EvidenceCard.source_type was added after schema v3/codec v1”。
  - `EvidenceCard` 定义在 `aika/professional_qa.py`：frozen dataclass，37 个字段，4 个必填 + 33 个有默认值；`source_type: str = ""`；`to_dict()` 使用 `asdict` 并在空 `source_type` 时 `pop` 该键。
  - `result_types()` allowlist 含 24 个 dataclass 与 2 个 BaseModel（`ArtifactEntry`、`SourceDependency`，共 26 个 DTO）；`QuestionPlan.topics` 带 `default_factory=list`。
  - 现有旧检查点测试只有 `tests/test_ai_business.py::test_old_evidence_card_dto_without_source_type_is_still_decodable`（`decode_result` 层）；`tests/test_research_graph_state.py::test_corrupt_graph_checkpoint_is_rejected` 用 `pop('topics')` 钉住“未声明、有默认值的缺失仍拒绝”；当前没有直接断言“多余字段拒绝”或“旧图嵌套缺失 source_type 可解码”的用例。
  - `docs/research-state.md` 的 codec 段写“校验缺失/多余字段、类型、负计数及非有限值”；本批更新该句。
  - `research_audit_store`、`research_runtime.rehydrate`/导入卡片、`to_dict` 消费方均从 dict 重建 `EvidenceCard`，不经 codec；本批不动。
- 为什么选类方法声明（Q1 A）：dataclass 与 BaseModel 同一语法，不必为 Pydantic 另设 `Field`/`Annotated` 约定；DTO 不 import codec，依赖方向干净；声明同时给出字段与缺失默认值，语义与扫描候选一致；不需要 `validate_type` 理解新标记类型。备选的 dataclass `field(metadata=...)` 只覆盖 dataclass 且依赖字段默认值；仅返回字段名会让 `default_factory`/必填字段的处理复杂化。
- 为什么声明默认值可以不同于字段默认值：旧检查点的解码默认值属于兼容合同，字段当前默认值属于构造合同，二者可能独立演进；本批两者恰好都是 `""`。
- 既有 `test_old_evidence_card_dto_without_source_type_is_still_decodable` 在改造前后都通过；它保护旧兼容行为，新机制的 TDD 红灯由合成 DTO、声明方法与结构断言提供。
- 2026-12-15 基线收集：`tests/test_research_graph_state.py` 53 条、`tests/test_ai_business.py` 23 条、`tests/test_source_metadata.py` 4 条、`tests/test_research_query_reuse.py` 6 条；上述定向 9 文件共 156 条。
- 批次收尾（lead）：固定点规划提交的双轴 code-review、全量 `init.sh check`/`init.sh test`、隔离 Vite 投资研究浏览器子集；不推送、不重写历史。
- 规划阶段已把 D-075、GLOSSARY“检查点可选字段”、`docs/research-state.md` 的 codec 契约句、`docs/ARCHITECTURE.md` 的 D-075 记录与 D-062 句、`docs/QUALITY.md` 的本批规划草稿写入工作树（`QUALITY.md` 明确标记“规划草稿”）；卡 01 须核对并定稿，把 `QUALITY.md` 草稿替换为实际实现/TDD/命令与计数/保真/未验证记录，并让这些文档修改随卡 01 的实现提交，使固定点之后的审查可见。若实现与规划文档不一致，以本 spec 与用户已确认的 Q1–Q7 为准并在卡 01 修正文档。
