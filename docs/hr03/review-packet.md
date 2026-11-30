# HR-03 独立审查入口

本包已具体到代码、来源索引清单、真实失败与成功轨迹。[冻结内容哈希](artifact-manifest.json)限定本阶段实现，不冻结正式实验基线。实施者自查、31项契约测试和来源一致性检查均不属于独立审查；当前独立审查pending，没有审核者/审核时间/结论。

先读[阶段合同](../project-tracking/HR-03-contract.md)、[路由](ROUTES.md)、[当前状态](README.md)、[验证](verification.json)、[保护](preservation.json)，再按清单查看`aika/hybrid_runtime/{corpus,providers,runner,binding,__main__}.py`及`tests/test_hybrid_runtime.py`。`binding.py`仅是评分端，主运行器和构建器不得导入它。

审查者需逐项给PASS/FAIL/未验证、具体行和复现证据：

1. 六组允许/禁止调用；关闭H/G时连工厂、缓存、图文件、路径或特征都不得访问；H只扩展V，不污染B/G或原文。
2. 所有输入为公开白名单；源语料/图/静态向量不读题目、gold、人工filters；绑定/评分端与检索端隔离；随机匿名ID映射不传后端。
3. B是真BM25，V是真实固定模型/维度且长页全部参与；错误身份/哈希/维度拒绝。G引文实际落页，有方向/时点/来源；自动语义不冒充审核真值，缺边不能补成交易链。
4. OR/AND和共同事实留评分侧；08两项AND、09人审默认非原文单位、10缺失交易边/拒绝路径保持。未标页不直接判0。
5. 调用、候选、图扩展、字节、墙钟/HTTP时间及全阶段H额度是否真正约束并留轨迹；超限/失败不能伪造另组成功。全页超预算跳过，无截断伪称全文；说明字节与token、软时限与硬取消差异。
6. 实测范围是否准确：B/BVG通过；FULL三次失败均保留，其中第1次无HTTP、后两次URLError/401且usage未知。线上Neo4j九报告覆盖为0，918边仅隔离CSV图；本地512维不是线上Qwen2048维。
7. 既有HR-01/HR-02字节、RR-01对象/历史/证据、其他任务及受保护目录保持原样；没有业务重构、正式效果、模型评分、共享DB写入、Git引用移动或HR-04启动。

只读复现命令：

```
python3 -B -m unittest discover -s tests -p test_hybrid_runtime.py -v
python3 -B -m unittest discover -s tests -p test_hybrid_eval.py -v
python3 -B docs/hr03/verify.py
python3 -B docs/project-tracking/task_gate.py
python3 -B docs/hr01/validate.py
git diff --check
```

门禁15个plain函数通过[本轮记录器](checks.py)中的runpy命令直接调用，不称pytest。HR02旧verify预期失败只涉及共享门禁测试演进，本轮脚本逐项检查其他封存文件；不能删除旧清单或重写旧PASS掩盖差异。

本轮两次远程额度已用完，审查不得再次调用模型、改配额、重建向量、写DB或修改实现。新HyDE预检须在有效鉴权和追加预检版本/明确上限下执行，保留旧失败。审查需记录真实主体、实际时间依据、所审manifest哈希和复现输出；不能凭沉默或实施者自查写通过。用户若授权一个只读子Agent，可启动一次独立上下文审查；否则交由用户/另一独立会话审阅。发现问题先报告，不自动进入反复修复循环。
