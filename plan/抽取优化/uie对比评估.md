# UIE 对比评估：用本地中文抽取模型替代部分 LLM 调用

日期：2026-12-05。模式：Explore（设计与评估方案；不修改产线、不调用付费模型）。上级文档：[抽取链路成本与可核验性优化](实施计划.md)。

状态：**设计待实施**。本文只定义实验，不表示 UIE 已接入或效果已达标。

## 1. 要回答的问题

1. PaddleNLP **UIE** 在本地零样本 / few-shot 条件下，能否在中文年报、研报、技术白皮书上抽出与现有 LLM 接近的实体与关系？
2. 若能，接管哪些关系类型；若不能，差距有多大、差在哪类样本？
3. 它的**证据偏移**和**模型概率**能否直接满足 `research_claims.evidence_span` 与 `confidence` 的要求？
4. **DeepKE** 是否值得作为后续定制训练方案，而不是现在就用？

## 2. 方法是什么（简述）

**UIE（Universal Information Extraction）** 把信息抽取统一成“结构生成”：

- 输入 = 原文 + schema（例如 `{"公司": ["披露指标", "属于环节"]}`）；
- 模型先在文本里定位候选片段（Spot），再建立关系（Associate）；
- 输出 = 嵌套结构 + 每个片段的 `start/end` 字符偏移 + `probability`。

```python
from paddlenlp import Taskflow

schema = {"公司": ["披露指标", "属于环节", "拥有产品", "涉及技术", "披露风险"]}
ie = Taskflow("information_extraction", schema=schema, model="uie-base")
ie("紫光股份2025年实现营业收入XX亿元，聚焦智算与国产化领域。")
```

返回形态（字段名以实际版本为准）：

```json
[{"公司": [{
  "text": "紫光股份", "start": 0, "end": 4, "probability": 0.98,
  "relations": {
    "披露指标": [{"text": "营业收入", "start": 17, "end": 21, "probability": 0.91}]
  }
}]}]
```

**关键差异**：UIE 是抽取式（只返回原文片段），不是生成式。这正好对应本项目两个短板——证据可核验、置信度来自模型概率。

**few-shot** 指用少量标注（几十到几百条）微调，而不是零样本直接上线。PaddleNLP 提供 finetune 脚本；本项目的弱标注构造见第 5 节。

**DeepKE** 是浙大开源的中文知识抽取工具包（PyTorch），包含 NER、RE、AE 等模块，支持标准/低资源/few-shot 设定。它更像“训练框架”，不是开箱即用的抽取器；本实验把它列为备选，不作为首选。

## 3. 适用范围：哪些关系交给 UIE

关系按“是否需要语义推理”分三档：

| 档位 | 代码关系 | UIE 适配度 | 处理建议 |
| --- | --- | --- | --- |
| A 结构化 | `HAS_METRIC`、`BELONGS_TO_CHAIN`、`HAS_PRODUCT`、`USES_TECHNOLOGY`、`DISCLOSES_RISK`、`SUPPORTED_BY_POLICY` | 高 | **本实验主要验证对象**，达标则接管 |
| B 半结构化 | `HAS_EXPOSURE`、`UPSTREAM_OF`、`DOWNSTREAM_OF`、`DEPENDS_ON` | 中 | 先做候选召回，再由 LLM/规则判定 |
| C 语义 | `ENABLES`、`DRIVES`、`CONSTRAINS`、`RELIEVES`、`BENEFITS_FROM` | 低 | **不交给 UIE**，保留 LLM |

## 4. schema 映射

UIE 的 schema 写法是「头实体类型 → 关系标签列表」，尾实体由关系标签隐式表示。因此中文标签用业务语义命名，抽完再映射回代码常量。

| 代码常量 | UIE 关系标签 | 头类型 | 尾类型 | 备注 |
| --- | --- | --- | --- | --- |
| `HAS_METRIC` | 披露指标 | Company | Metric / LeadingIndicator | 数值/单位仍走表格解析 |
| `BELONGS_TO_CHAIN` | 属于环节 | Company | IndustryChain / ValueChainSegment | 两个尾类型合并为一个标签 |
| `HAS_PRODUCT` | 拥有产品 | Company | Product | |
| `USES_TECHNOLOGY` | 涉及技术 | Company | Technology | |
| `DISCLOSES_RISK` | 披露风险 | Company | Risk | |
| `SUPPORTED_BY_POLICY` | 政策支撑 | Company | Policy | |
| `HAS_EXPOSURE` | 具有敞口 | Company | CompanyExposure 等 | 仅召回，不直接入库 |
| `UPSTREAM_OF` / `DOWNSTREAM_OF` | 上游 / 下游 | 链上实体 | 链上实体 | 方向易错，仅召回 |

按章节拆分 schema，不把 18 类实体、18 类关系塞进一次调用：

```python
# 年报「主营业务分析」
{"公司": ["披露指标", "属于环节", "拥有产品", "涉及技术"]}
# 年报「风险因素」
{"公司": ["披露风险"]}
# 技术白皮书
{"技术": ["使能", "依赖", "缓解", "上游", "下游"]}
```

## 5. 数据与弱标注

### 5.1 样本

- **正样本**：从 [`data/curated/claims.csv`](../../data/curated/claims.csv) 与 [`data/curated/relations.csv`](../../data/curated/relations.csv) 取 `evidence_span`，回到对应 chunk 原文做归一化匹配；命中者作为候选。
- **负样本**：从 [`data/extracted/extractions.jsonl`](../../data/extracted/extractions.jsonl) 的零关系块中分层抽样。
- **规模**：100～200 个 chunk，按 `kind`（annual / research / industry）、主题（9 类）、`content_type`（text / table）分层。
- **切分**：训练/验证**按 `report_id` 切分**，避免同一报告的段落同时出现在训练和验证中。
- **gold**：复用 [实施计划 E1](实施计划.md) 的 150～200 条人工复核 gold，不把 LLM 输出当 gold。

### 5.2 弱标注构造

对每条 claim/relation：

1. 取 `evidence_span`，在 chunk 内做归一化匹配（去空白、全半角、省略号）；
2. 匹配成功 → 用公司别名在 evidence 中定位 **head span**，用指标/环节/风险词定位 **tail span**；
3. 两者都找到才生成一条 span 标注；否则丢弃并计数；
4. 统计“evidence 原文命中率”和“span 可定位率”。

这一步同时得到三样东西：few-shot 训练数据、评测样本、**现有证据质量的量化指标**。如果命中率很低，说明当前 `evidence_span` 质量问题比预想严重，应先做 E3 再考虑 UIE。

## 6. 实验组

| 组 | 方法 | 是否新增调用 | 说明 |
| --- | --- | --- | --- |
| A | 现有 LLM 抽取结果 | 否 | 直接读 `data/extracted/extractions.jsonl`，不重跑 |
| B | UIE zero-shot | 否（本地） | 按第 4 节 schema 直接推理 |
| C | UIE few-shot | 否（本地训练） | 用第 5 节弱标注微调 |
| D（备选） | DeepKE few-shot RE | 否（本地训练） | 仅当 C 不达标且需要定制模型时启动 |

注意：A 组只读取现有结果，不重新调用付费模型；若需要重跑同一批 chunk 做公平对比，必须单独授权并记录预算。

## 7. 指标与判定

指标：

1. **实体 P/R/F1**：按 `(type, 归一化文本, chunk_id)` 匹配。
2. **关系 P/R/F1**：按 `(头文本, 关系, 尾文本, chunk_id)` 匹配；方向关系单独统计。
3. **evidence 命中率**：返回 span 是否落在原文、归一化后是否可回查。
4. **每千 chunk 耗时**：CPU / GPU 分别记录。
5. **成本**：API 成本为 0；记录本地算力与模型体积。
6. **置信度校准**（可选）：按概率分桶统计准确率，与 LLM 自评对比。

判定规则（建议，E1 后可校准）：

| 条件 | 结论 |
| --- | --- |
| C 组结构化关系 F1 ≥ A 组 − 5pt，且 evidence 命中率 100% | **接管 A 档关系**，LLM 只保留 C 档语义关系 |
| 差距 5～15pt | UIE 做**高召回候选**，LLM 做判定/补抽 |
| 差距 > 15pt | **不接管**；先补标注或转向蒸馏（E9） |

## 8. 环境与依赖

- 依赖：`paddlepaddle` + `paddlenlp`，几百 MB 级；**不加入** [`pyproject.toml`](../../pyproject.toml) 的必装依赖，使用独立 venv 或 `tools/uie/requirements.txt`。
- 先做兼容性探针：当前 Python 3.11 / WSL Ubuntu 22.04 是否有可用 wheel；不满足则记录并停止，不改主环境。
- 模型缓存放到仓库外（如 `~/.paddlenlp`），不提交权重。
- 首次运行需下载模型；离线环境需提前准备本地路径。
- 许可：PaddleNLP 与 UIE 权重以其模型卡/仓库许可为准，使用前核对。

## 9. 产物与目录

拟定：

```
tools/uie/
  schema.py              # 代码常量 ↔ 中文标签映射
  build_weak_labels.py   # 从 claims/relations 生成 span 标注
  run_uie.py             # zero-shot / few-shot 推理
  eval.py                # 指标计算与对比
data/eval_extraction/uie_20261205/
  manifest.json          # 样本清单、随机种子、模型版本
  predictions.jsonl      # B/C 组预测
  metrics.json           # 各组指标
  report.md              # 结论与建议
```

预测文件与权重不入库；只提交脚本、schema 与小型 manifest。

## 10. 风险与回滚

| 风险 | 说明 | 应对 |
| --- | --- | --- |
| 512 token 输入上限 | 当前 chunk 最长 2800 字 | 按句切窗 + 重叠 + 按偏移合并；记录窗口策略 |
| schema 爆炸 | 一次给太多类型会降精度 | 按章节拆分，单次 3～6 个关系 |
| 表格数值 | UIE 不懂“哪列是哪年” | 数值仍走 E5 表格解析，UIE 只抽指标名 |
| 方向关系 | 上下游方向容易反 | 仅召回，不直接入库 |
| 领域漂移 | “液冷/CPO/UCIe”等词 OOV | few-shot 微调 + 领域词表 |
| 依赖冲突 | Paddle 与主环境版本冲突 | 独立 venv；失败即停止，不污染主环境 |
| 评估泄漏 | 同报告段落跨训练/验证 | 按 report_id 切分 |

回滚：整个实验在独立目录与独立环境进行，删除目录/环境即可；产线代码零改动。

## 11. 预期结论与后续

- **乐观**：UIE few-shot 在 A 档关系上接近 LLM，接管后 LLM 调用量明显下降，证据质量提升。
- **中性**：UIE 只适合做候选召回，LLM 负责判定与语义关系；仍能降低 LLM 输入长度。
- **悲观**：UIE 在中文金融长文本上精度不足，结论是“不接管”，转向 E9 小模型蒸馏或继续优化 LLM 提示词。

无论哪种结论，E1 的 gold 集、E3 的证据索引、E5 的表格解析都会保留，不因 UIE 结论而回退。

## 12. 开放问题

1. 关系标签用中文还是英文？建议中文（与中文预训练更匹配），代码层再做映射。
2. `IndustryChain` 与 `ValueChainSegment` 是否合并为一个标签？建议实验时合并，入库时再分。
3. 窗口大小与重叠比例如何定？建议 400～480 token、重叠 80，先小样本调参。
4. 是否需要引入 UIE-X（文档/版面）处理表格页？建议等纯文本 UIE 有结论后再评估。
5. DeepKE 是否值得投入？仅在 C 组不达标、且团队愿意维护训练管线时启动。
