# DTO 可选字段自声明（旧检查点兼容声明的住址）

[技术规格](spec.md) · 起始任务为 01。直接依赖以卡片为准。

| 任务 | 直接前置 |
| --- | --- |
| [01 DTO 可选字段自声明与旧检查点兼容声明归位](issues/01-dto-optional-fields.md) | 无 |

来源：架构扫描候选 06（`/tmp/architecture-review-20261215-055427.html`），扫描基线提交 `bf88bc6`；规划固定点 `e973b7c`（候选 05 收尾）。本批只做候选 06：把 `EvidenceCard.source_type` 的旧检查点兼容声明从通用 codec 的 `cls.__name__ == "EvidenceCard"`/`missing == {"source_type"}` 分支移回 DTO 类方法 `checkpoint_optional_fields()`，`decode_result` 只读取声明并 fail-closed 校验、删除旧分支且不留 shim，dataclass 与 BaseModel 同一路径，allowlist 不变；严格保真（旧检查点缺 `source_type` 仍解码为 `""`、新检查点/`encode_result`/`to_dict()` 不变、其余默认字段缺失与未知/多余字段仍拒绝、`schema v3`/runner v2/codec v1 与审计/计划/核验/发布/Web 不改），不迁移其他 DTO、不修既有债、不混入其他候选。测试放在既有 `tests/test_research_graph_state.py` 与 `tests/test_ai_business.py`，不新建测试文件或改 `conftest.py`/`init.sh` 登记。决策记录见 `DECISIONS.md` 的 D-075，术语见 `GLOSSARY.md` 的“检查点可选字段（checkpoint optional field）”；规划阶段已将 D-075、GLOSSARY、`docs/research-state.md`、`docs/ARCHITECTURE.md` 与 `docs/QUALITY.md` 草稿写入工作树，由卡 01 核对并定稿（`QUALITY.md` 的规划草稿须替换为实际实现/验证记录）。
