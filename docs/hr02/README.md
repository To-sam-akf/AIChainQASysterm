# HR-02 指标、证据组合与评分契约

当前协议hr02_v1，当前阶段实现和验收以[阶段合同](../project-tracking/HR-02-contract.md)、[评分说明](SCORING.md)、[实际验证](verification.json)为准。代码为独立标准库包aika/hybrid_eval，保留既有rag评测器和业务检索/审核不变。

交付包括：OR/AND及多充分组合、共同必答事实、完整/部分/N/A、可信逐边路径、grade0/1/2与未标注、固定K、重复/冲突、失败/配置无效、答案判断表和未决上下界；公开任务输入及匿名审查导出。

## 当前真实资料与运行准备

[适配清单](prepared-v2/manifest.json)：HR-01十题仍dev，4事实组，23个真实来源锚点、36单元、9份原PDF核对，旧题/证据/实际人审完全不改。HR01-09默认人民币元仅在assumptions，不作为原文单位证据。运行chunk绑定0：judgments为空/mapping_status=unbound，因此当前不是可运行正式检索评测集，CLI会实际拒绝打分。后续应以真实索引块及原源映射补齐qrels，不复制旧chunk声明或新编块号。

这不阻塞本阶段评分契约验收；真实检索开关/索引和模型连通验证属于HR-03，六组开发试跑属于后续HR-04。此处没有运行方案比较或给架构收益结论。

## 可直接运行

```bash
python3 -B -m unittest discover -s tests -p test_hybrid_eval.py -v
python3 -B -m aika.hybrid_eval validate docs/hr02/prepared-v2/cases.private.jsonl
python3 -B docs/hr01/validate.py
python3 -B docs/project-tracking/task_gate.py
```

生成新的版本目录，已有输出不会覆盖：

```bash
python3 -B -m aika.hybrid_eval prepare-hr01 --root . --output /tmp/hr02-prepared-new
python3 -B -m aika.hybrid_eval score --cases docs/hr02/fixtures/cases.jsonl --runs docs/hr02/fixtures/runs.jsonl --k 4 --output /tmp/hr02-fixture-new
python3 -B -m aika.hybrid_eval blind-review --records docs/hr02/fixtures/review-records.jsonl --seed 20261130 --output /tmp/hr02-review-new
```

[fixtures](fixtures/README.md)与[fixture-scores-v1](fixture-scores-v1/summary.json)是合成契约探针，不是十题的真实检索结果或模型评测。[blind-fixture-v1](blind-fixture-v1/review.public.jsonl)是合成匿名导出样例，不冒充真实作答/人审。N/A、未判定、超时及无效配置在逐题JSON中保留；不能拿fixture分数宣称实验收益。

prepared-v2为当前适配版本；prepared-v1保留初版导出。两者是同十题，不计为20题。v2澄清09不得因模型不知道私有人审默认而扣分，原文单位仍不获默认信用。

## 权限与费用

用户明确授权本阶段按需使用模型、embedding及数据库，并授权启动HR-02；本流白名单现只增加HR-02，不自动开放HR-03。实际资源调用见[resource-usage.json](resource-usage.json)：核心规则用确定性样例即可验收，本阶段模型/embedding/数据库调用均0、相应实际模型费用0。未读取密钥、连接共享DB、迁移、写索引或调用模型；没有把授权当作已验证真实集成。

所有工作在当前文档分支/工作区，原/P2工作区不读不写；不提交、推送或移动Git引用。正式实验基线仍未冻结。本轮是实施自查，独立审查按后续阶段合同安排。
