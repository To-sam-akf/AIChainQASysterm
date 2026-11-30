# 本次实际阅读与执行清单

规则与任务资料：根AGENTS.md、docs/project-tracking/AGENTS.md、docs/QUALITY.md全文；HANDOFF.md当前交付和历史边界；features.json结构与RR/CE状态；reviewer-completion-contract.md顶部统一数字边界及历轮R1/R5/R6合同；RR-01-FIX-02.md最新统一修复节与followup7差异/冻结哈希；PROGRESS.md和DECISIONS.md相关边界及现有状态说明。

代码：aika/agents/research_review.py全文；aika/api.py:270来源删除函数全文；aika/langgraph_runner.py最终核验节点及诊断接入；aika/agents/verification.py:446指标证据规则；tests/test_rr01_review09_regressions.py全文及test_rr01_review02_regressions.py的真实规则/可控响应帮助函数；原09/08/07脚本及原实际LangGraph脱敏脚本。

历史工件：rr01-review09-evidence原workspace、prepare/run、源文件与复制哈希、全部commands和对应完整日志、新增数字边界脚本/原输出/numeric-audit；workspace所指历史代码关键文件与原源哈希/followup6冻结哈希；旧04～08封存哈希清单及所列133份实际文件；RR-01-FIX.md原错误摘要与更正。原始smoke日志13份逐项路径、完整原始summary和sha256见smoke-audit.json。

当前执行与输出：原09/08/07脚本；全部tests/test_rr01_review*_regressions.py和test_research_review.py共10文件pytest；原实际LangGraph探针；独立41项边界脚本；当前冻结/原脚本哈希、旧封存与原始smoke核对；历史09副本脚本原样重放。每次完整命令与环境见commands.jsonl，原始完整输出逐条独立保存。未把“执行测试”混同为“逐行审阅全部测试源码”。

范围复核：Git HEAD/index/status、源文件基线变化、09原工件不变/报告只追加、当前冻结10文件不变；root同期明确声明的验证文档/证据变化单列scope-check.json。
