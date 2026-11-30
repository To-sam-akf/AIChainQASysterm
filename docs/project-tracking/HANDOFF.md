# 当前交接

## 2026-11-30用户授权保存独立分支checkpoint

用户已授权将当前完整工作区成果保存到`checkpoint/rr01-offline-20261130`，包含此前业务/数据依赖及本轮审核成果；明确文件清单和Git验收合同见[CHECKPOINT-20261130.md](CHECKPOINT-20261130.md)。本地提交后核对Git实际分支/提交号，main不前移、不推送；为下一会话准备独立P2分支/worktree。RR-01保持in_progress，CE未开始，定向离线PASS不代表完整验收。下方“未暂存/未提交”为各历史时点记录。

## 2026-11-30本轮已收口：定向独立复审PASS，RR-01未完整验收

2026-11-30本轮收口：新独立上下文复审10已完成并封存，统一数字边界修复在定向离线范围PASS；原09/08各10 PASS，独立补充41 PASS，审查者自己的核心185 passed（9.48s），真实LangGraph无泄漏/模型0。09中断工件已由独立上下文重放旧版本5 PASS/5 FAIL并追加封存，不追认原上下文完成。实施侧全量747 passed/3 skipped、专项277 passed/3 skipped、check退出0（38 passed/lint/build）、smoke原始QA1 pass/4 warn/0 fail（0.7093）、Agent2/2，完整命令和失败历史保留。剩余既有P2：定性营业收入来源被要求数值，原07仍9 PASS/1 FAIL/退出1；真实LLM/embedding/数据库/浏览器完整链路、语义质量和费用未验收。RR-01保持in_progress，CE-01～CE-05未开始，不冻结已验收实验基线，未暂存提交推送；本轮到此交付，不自动再开修复/审查循环。

[独立报告10及剩余清单](RR-01-REVIEW-10.md)、[修复交付](RR-01-FIX-02.md)。后续如继续RR-01，应从剩余P2和真实集成/质量边界接手；本轮不自行开始后续任务。以下均为历次记录。

## 2026-11-30最新：统一数字边界收口，最后一次独立复核中

2026-11-30统一数字边界收口：共享最大原始数字片段用于分句、合法数值、量值和分母归属；非法片段整体unknown，原文/来源偏移/表格不变，货币分母不当裸总额。新副本/tmp/aika-rr01-numeric-boundaries-n4kkb7b9/repo先原样重现09的5 PASS/5 FAIL和固定矩阵14 fail/10 pass，修复后原09 10 PASS、矩阵及核心185 passed，专项277 passed/3 skipped（9.82s），统一test退出0（747 passed/3 skipped，30.86s）。真实LangGraph脱敏PASS、无泄漏/模型0；smoke退出0，原始JSON QA1 pass/4 warn/0 fail（0.7093）、Agent2/2、demo completed。命令及原始日志在rr01-fix02-evidence/followup7/。业务代码冻结，独立复审10正在新上下文执行并接续封存09中断历史事实；本轮该次复核后交付通过/未通过及剩余清单，不自动新开循环。RR-01/in_progress，CE未开始，全部旧FAIL和原07 9/1既有限制保留，真实服务/完整质量验收未执行，无付费模型/真实DB/迁移/破坏，未暂存提交推送，不冻结已验收实验基线。

[当前修复说明](RR-01-FIX-02.md)、[本轮真实命令](rr01-fix02-evidence/followup7/commands.jsonl)。以下为历史，最终独立结论另记。

## 2026-11-30最新：最终实现冻结，交独立复核

2026-11-30交付补记：第七次修复补查空格数字分母，spaced-count-before实际退出1并保留误pass输出；按原始分母数值片段保守归属，不合并或输出新数值，增加空格/另一数字分隔写法正反对照。最终核心161 passed（8.14s），专项253 passed/3 skipped（9.81s），统一test退出0（723 passed/3 skipped，30.94s）；原08实际10 PASS/退出0，原07实际9 PASS/1既有规则FAIL、退出1。最新smoke退出0，原始JSON仍QA1 pass/4 warn/0 fail（0.7093）、Agent2/2、demo completed；当前冻结哈希followup6/code-hashes.json，补查前另存code-hashes-before-spaced-count.json。业务代码已冻结，交独立复核；RR-01保持in_progress，CE-01～CE-05未开始，未冻结已验收实验基线。所有历史失败、3项跳过、QA/构建告警及未验证真实服务边界不变，未暂存提交推送。

[最终修复说明](RR-01-FIX-02.md)、[当前真实命令](rr01-fix02-evidence/followup6/commands.jsonl)；独立结论另记，下面均为历史。

## 最新：复审08后第七次修复完成，交独立复核

2026-11-29复审08后第七次修复实施与离线验证完成，交独立复核。R5-08数字内部ASCII/中文逗号保留原文，不作分句边界；数字分母完整归属，非法金额分组不从逗号后截取部分数值。新副本/tmp/aika-rr01-review08-fix-9v2n7p0z/repo先重现独立8 PASS/2 FAIL和新增8 fail/1 pass；首修因分母定位器旧边界仍7 fail/150 pass，全量7 fail/712 pass/3 skip（退出1）已保留，修正后核心157 passed、专项249 passed/3 skipped、统一test退出0（719 passed/3 skipped，30.07s）。原08脚本10 PASS/退出0；原07既有定性收入来源限制仍保留为9/1及退出1，不称全过。实际LangGraph脱敏PASS、leaked_paths=[]、模型0；smoke退出0且原始JSON QA1 pass/4 warn/0 fail（0.7093）、Agent2/2、demo completed。命令/退出码/失败/跳过/告警见rr01-fix02-evidence/followup6/。全部封存历史FAIL保留，RR-01/in_progress、CE-01～CE-05未开始；无付费模型/真实数据库/迁移/破坏，未暂存提交推送；真实服务与完整质量验收未执行。

详见[修复说明](RR-01-FIX-02.md)最新节和[本轮真实命令](rr01-fix02-evidence/followup6/commands.jsonl)。以下为历史，独立最终结论另记；未冻结已验收实验基线。

## 最新：复审07后第六次修复完成，交独立复核

2026-11-29复审07后第六次修复实施与离线验证完成，交独立复核。R5-07a允许每10名员工等数字分母，并按完整带单位量值区分已完成前项与待绑定分母；R5-07b保留设备采购额等明确金额要求，不走默认计数跳过。新副本/tmp/aika-rr01-review07-fix-fbo4o1ts/repo先原样重现7 PASS/3 FAIL与新增4 fail/1 pass，修复后核心148 passed、专项240 passed/3 skipped，统一test退出0（710 passed/3 skipped，29.82s）。原07脚本9 PASS/1 FAIL、退出1：仅剩定性收入来源在初始真实metric_support即fail的既有限制，保留原判据与失败，不称十项全过。实际LangGraph脱敏PASS、leaked_paths=[]、模型0；smoke退出0，原始JSON QA1 pass/4 warn/0 fail（0.7093）、Agent2/2、demo completed。完整命令/退出码/失败/跳过/告警见rr01-fix02-evidence/followup5/，全部历史FAIL和封存材料保留。RR-01/in_progress、CE-01～CE-05未开始；无付费模型/真实数据库/迁移/破坏，未暂存提交推送；真实服务与完整质量验收未执行。

详见[修复说明](RR-01-FIX-02.md)最新节、[第六轮命令](rr01-fix02-evidence/followup5/commands.jsonl)、[复审07 FAIL](RR-01-REVIEW-07.md)。以下为历史记录，实施者未宣布完整验收。

## 最新：复审06后第五次修复完成，交独立复核

2026-11-29复审06后第五次修复实施与离线验证完成，交独立复核。R5-06a以已识别量化指标或明确数量/数额请求约束整个复合问题，未解析任务逐项unknown，纯已冻结话题和主体上下文独立处理；R5-06b用通用每…识别分母，不枚举每人/每股单位。另补设备金额优先于默认计数的实际失败及正反对照。新隔离副本/tmp/aika-rr01-review06-fix-8frxbi8c/repo：先重现独立7 PASS/3 FAIL及新增2 fail/2 pass，修复后原10项PASS、核心141 passed；补设备金额失败后修复，最终专项235 passed/3 skipped、统一test退出0（705 passed/3 skipped，26.79s）。实际LangGraph脱敏PASS、leaked_paths=[]、模型0；smoke退出0且原始JSON QA1 pass/4 warn/0 fail（0.7093）、Agent2/2、demo completed。日志见rr01-fix02-evidence/followup4/；所有独立FAIL、原始日志/哈希保留。RR-01/in_progress、CE-01～CE-05未开始；无付费模型/真实数据库/迁移/破坏，未暂存提交推送；真实服务和完整质量验收未执行。

详见[修复说明最新节](RR-01-FIX-02.md)、[第五轮命令](rr01-fix02-evidence/followup4/commands.jsonl)。以下均为历次实施/审查，独立FAIL保留，实施者未宣布完整验收。

## 最新：复审05后第四次修复完成，交独立复核

2026-11-29复审05后第四次修复实施与离线验证完成，待独立复核。R5-05a按整问题数值请求保留各未解析任务片段为独立unknown，仅排除已识别主体/年份/礼貌上下文；不再枚举未知费用名称。R5-05b保守保留分母起点至指标边界的非数值修饰语，覆盖每股的/人均的/调整后的写法，第二指标不丢分母且正确邻项不误降。第四个新副本/tmp/aika-rr01-review05-fix-ayroqbh9/repo：先原样重现复审05的5 PASS/5 FAIL和新增4 fail，再修复；复审05原脚本10 PASS，核心136 passed；另补“分别几元”先重现fail后修复并纳入回归，最终专项229 passed/3 skipped、统一test退出0（699 passed/3 skipped，25.86s）。实际LangGraph脱敏PASS、leaked_paths=[]、模型调用0；smoke退出0，QA1 pass/4 warn/0 fail（0.7093）、Agent2/2、demo completed。完整命令/退出码/失败/跳过/告警见rr01-fix02-evidence/followup3/；复审03/04/05 FAIL原报告及证据全部保留。RR-01保持in_progress，CE-01～CE-05未开始；无付费模型/真实数据库/迁移/破坏性操作，未暂存提交推送，真实服务与完整质量验收未执行。

详见[修复说明最新节](RR-01-FIX-02.md)、[第四轮命令](rr01-fix02-evidence/followup3/commands.jsonl)、[复审05 FAIL](RR-01-REVIEW-05.md)。下面均为历次记录，实施者未宣布验收通过。

## 最新：复审04后第三次实施完成，交独立复核

2026-11-29复审04后第三次实施完成，交独立复核。R5-04a对未识别复合指标保留独立unknown，仅纯维度省略允许继承；R5-04b将每股/人均修饰语绑定对应指标，第二指标前也保留且不污染前一正确总额。第三个新副本/tmp/aika-rr01-fix02-final-gjyshdxi/repo先原样重现复审04的17 PASS/5 FAIL及新增2 fail；修复后复审04原脚本22 PASS，核心132 passed，专项224 passed/3 skipped，统一test退出0（694 passed/3 skipped，25.19s）。原实际LangGraph脱敏PASS、leaked_paths=[]、模型调用0；smoke退出0，原始JSON QA1 pass/4 warn/0 fail（0.7093）、Agent2/2、demo completed。全部命令/失败/跳过/告警见rr01-fix02-evidence/followup2/，复审03/04 FAIL原报告和证据保留。RR-01持续in_progress，CE-01～CE-05未开始；未调用付费模型/真实数据库、未迁移/破坏、未暂存提交推送，真实服务与完整质量验收未执行。

详细[修复说明](RR-01-FIX-02.md)、[第三轮命令](rr01-fix02-evidence/followup2/commands.jsonl)。以下交付/复审文字均为历史；复审03与04 FAIL保留，不作为当前修复的独立通过结论。

## 最新：复审03 FAIL后第二次修复已实施，交再次独立复审

2026-11-29复审03后同RR-01第二次修复实施与离线验证完成，待再次独立复审。R1-03对同turn明确删除关联无条件清空整份审核，覆盖空/仅公开来源清单；R5-03分别冻结净利润/归母/扣非/毛利润/营业利润/利润总额和营业/主营/其他业务收入，拒绝每股等分母替代总额；未识别金额指标unknown。新隔离副本/tmp/aika-rr01-fix02-followup-560_x47d/repo：先重现独立23项16 PASS/7 FAIL，新增回归4 fail/10 pass，修复后独立脚本23 PASS、新增回归合计56 passed；专项222 passed/3 skipped，全量init.sh test退出0（692 passed/3 skipped，24.90s），smoke退出0（原始JSON QA1 pass/4 warn/0 fail，0.7093，Agent2/2，demo completed）。原探针8 PASS、原真实集成PASS且leaked_paths=[]。日志/命令见rr01-fix02-evidence/followup/，复审03 FAIL原报告与证据保留。无付费模型、真实数据库、迁移、破坏性操作及暂存提交推送；RR-01保持in_progress，CE-01～CE-05未开始，真实服务和完整质量验收未执行。

详见[修复说明最新节](RR-01-FIX-02.md)、[复审03 FAIL](RR-01-REVIEW-03.md)、[第二次命令](rr01-fix02-evidence/followup/commands.jsonl)。下方首轮交付与审查为历史记录。

## 2026-11-29 RR-01复审02残留修复：实施与离线验证完成，交独立复审

2026-11-29 RR-01复审02残留修复已实施并完成离线验证，交独立复审（未宣布验收通过）。R1-02按同turn来源关联清空所有层级规则核验与终稿/事件副本，覆盖预算省略来源、历史审核及无审核旧规则；R5-02从问题冻结指标/量纲，在答案与已锚定来源中匹配同指标量值，缺金额保持unknown/warn并保留完整事实与表格。A1已核对并更正历史修复smoke为QA1 pass/4 warn/0 fail，0.7093，保留旧报告及错误摘要。新隔离副本/tmp/aika-rr01-fix02-bayz3hbo/repo：修复前独立补充20 PASS/4 FAIL、集成泄漏1 FAIL；最终新增42项回归通过，专项208 passed/3 skipped，统一test退出0（678 passed/3 skipped，22.58s），check退出0（38 passed、lint/build、1509.01kB/npm告警），smoke退出0（demo completed、QA1 pass/4 warn、Agent2/2）。原探针8 PASS，补充展示兼容版24 PASS，原集成脚本PASS且leaked_paths=[]；e2e缺地址退出2。中间失败、跳过及实际命令见RR-01-FIX-02.md及rr01-fix02-evidence/。无付费模型/真实数据库/迁移/破坏性操作、未暂存提交推送；真实服务与完整质量验收未执行。RR-01保持in_progress，CE-01～CE-05未开始。

详细[修复说明](RR-01-FIX-02.md)、[合同](reviewer-completion-contract.md)、[命令与证据](rr01-fix02-evidence/commands.jsonl)。历史复审02 FAIL及下面实施/审查记录保留；本段为本轮最新实施状态，独立复审结论另记。

## 2026-11-29 RR-01 R1～R6 独立复审：FAIL，残留两项 P1

本轮只审查和验证，未改业务代码或既有测试。先写 [独立复审合同及报告](RR-01-REVIEW-02.md)，在新隔离副本 `/tmp/aika-rr01-review02-8jf5jdd1/repo` 自行重放；结论 **R1 FAIL、R5 FAIL，R2/R3/R4/R6 在离线复审范围内 PASS**。R1-02：整份审核及答案虽脱敏，实际 LangGraph 结果的 verification、研究输出、diagnostics 和角色事件仍含已删除私有反证的冲突短引文；R5-02：金额问题只答占比10%或10个成员，完整来源/当轮定位下仍可双pass。各为P1，未修复。另发现P2：历史修复smoke摘要写3/2，原始日志实际1 pass/4 warn，与本轮一致；历史报告保留，不能沿用错误摘要。历史报告与goldfish实施记录保留，其“已修复”不代表本轮独立复审通过。

本轮实际运行：原适配探针8 PASS；专项163 passed；统一test退出0（**636 passed、3 skipped，21.17s**，数据库1/浏览器2）；check退出0（38 passed、lint/build，图谱1509.01kB及npm提示）；eval-smoke退出0（demo completed，QA 1 pass/4 warn、Agent2/2）。独立新增24项约束探针为20 PASS/4 FAIL，实际LangGraph漏脱敏复现另1 FAIL；e2e缺地址退出2。另重放哈希匹配的未改动原始脚本，前7项PASS，末项因正确拒绝非法引句的ValueError未捕获而退出1，不能称八项完成。完整命令、失败/跳过/告警、旧断言diff和源码见报告及 [证据目录](rr01-review02-evidence/)。

**独立复审已执行且未通过；真实LLM/embedding/数据库/浏览器完整链路和完整质量验收未执行。** 未调用付费模型、连接真实数据库、运行迁移或破坏性操作，未暂存、提交或推送，起始业务与数据差异保留。下一步处理R1-02/R5-02并重新独立复审，真实服务及独立质量验收仍待安排。RR-01保持唯一in_progress，CE-01～CE-05未开始，不冻结已验收基线。下方实施结果和旧复审文字均为历史记录。

## 2026-11-29 RR-01 R1～R6 修复：实现与离线验证完成，待独立复审

本轮作为实施 Agent 按用户授权处理 [独立审查报告](RR-01-REVIEW.md) 的全部 R1～R6，先补充 [修复合同](reviewer-completion-contract.md)。修复说明、失败历史与重放命令见 [RR-01-FIX.md](RR-01-FIX.md)，EGM 分类报告见 [goldfish_review_report.md](../../goldfish_review_report.md)。原始审查报告及历史 JSONL 保留，不代表修复后的独立复审结果。

来源清单独立于模型证据预算保存；省略来源及旧审核均可按关联脱敏，终稿及事件副本同步处理。局部修订限定为完整引句与全部文本结构对齐的单个数值变化，其他原文字节保留；无法证明时保留正文并标明 fail/warn。研究路径移除会删除整句/表格行的旧兜底。反证新增后必做规则复核；引句按精确来源切片定位，任务 covered 绑定当轮答案与来源，拒绝跨空白拼数。

新隔离副本 `/tmp/aika-rr01-fix-wdhg_peq/repo` 排除 `.env*`、个人配置和运行数据，以临时 HOME、env -i、空服务变量运行；复用依赖，独立 Git 元数据导入原有本地 HEAD（没有新建提交）。修复前原始探针退出1（7 FAIL/1 PASS），新增首批回归退出1（19 failed/3 passed）；最终原始探针退出0（8 PASS），专项77 passed，全量 `init.sh test` 退出0（**636 passed、3 skipped**：数据库1/浏览器2）。`check` 退出0（38 passed、lint/build，图谱1509.01kB告警，首次有npm版本提示）；`eval-smoke` 退出0（demo completed，QA 3 pass/2 warn、Agent 2/2）。交付前另补真实公司名覆盖负例，先重现1 fail再修复，最终已重跑全量。中途失败均记录于修复说明和 [原始日志](rr01-fix-evidence/commands.jsonl)，不是沿用历史602。

**仅实现和离线验证完成；本轮未执行独立复审或真实模型/embedding/数据库/浏览器完整链路及独立质量验收。** 未调用付费模型、连接真实数据库、运行迁移或破坏性操作，未暂存、提交或推送用户仓库。起始无关业务/数据改动保留；本轮文件范围与哈希见修复说明。RR-01 仍为唯一 in_progress 任务；下一步交独立实施上下文之外的审查者复核，然后按用户安排真实集成及质量验收。RR-01 完整验收前 CE-01～CE-05 均未开始，不冻结已验收基线。

下方是历史记录。

## 2026-11-29 RR-01 独立审查：FAIL，尚未真实服务验收

本轮仅独立审查，未修复实现。结论 **FAIL：5 项 P1、1 项 P2**，详见 [RR-01-REVIEW.md](RR-01-REVIEW.md)；可重放负例及关键输出见 [脚本](rr01-review-probes.py)、[结果](rr01-review-probes.jsonl)。主要问题：证据预算省略来源时审核初稿/终稿无法随来源删除脱敏；复合句局部替换会丢失正确事实；旧确定性兜底会删除表格行和正确子句；新增反证未必触发规则复核；不完整引句可形成残缺答案并 pass；空白归一化可拼接数字。

新隔离副本 `/tmp/aika-rr01-independent-icde_xai/repo` 排除 `.env*`、`.codex` 和会话运行数据，使用独立 Git 元数据、临时 HOME、`env -i` 与空服务配置，复用依赖。本轮独立 `init.sh test` 退出 0（**602 passed、3 skipped**，数据库 1/浏览器 2）；`check` 首次因隔离 PATH 缺 npm 退出 127（38 passed 后停止），补入现有 Node 路径后退出 0（38 passed、lint/build 通过，图谱 1509.01 kB 告警）；`eval-smoke` 退出 0（demo completed，QA 3 pass/2 warn，Agent 2/2）。独立负例脚本退出 **1**，7 项合同不变量 FAIL、1 项防御检查 PASS，归并为上述 6 项问题；没有将历史“602 passed”直接作为本轮证据。

**独立代码审查已经执行但未通过；真实模型、embedding、数据库、浏览器完整链路和独立语义质量验收仍未执行。** 本轮全部新增负例为可控响应/本地规则验证，不证明真实模型错误率或调用费用。未调用付费模型、连接真实数据库、运行迁移、暂存、提交或推送。起始业务与数据改动保留，本轮只新增审查材料、更新交接/进度/状态证据。

RR-01 保持 **in_progress**；按后续用户安排处理审查问题并重新独立审查，真实服务及质量验收需另行授权安排。完整验收前 **CE-01～CE-05 保持未开始**，不得冻结“已验收”审核基线或宣称上下文优化收益。下方实施及测试文字均为历史记录。

## 2026-11-29 上下文实验实施：先完成 RR-01 审核前置任务

用户确认完整协议并要求实施，明确选择**先完成答案审核任务并独立验收，再冻结实验基线**。最新协议为 [实验计划第 13 节](../context-engineering-experiment-plan.md)，本轮唯一任务与边界见 [RR-01 合同](reviewer-completion-contract.md)。CE-01～CE-05 尚未开始；记忆优化继续暂缓。

已新增 `aika/agents/research_review.py` 并接入 LangGraph 最终核验：研究触发、固定任务清单、按原位置审核文本/完整表格行、原文引句校验、未知/冲突保留、矛盾局部修订及再次审核、投资答案生成后按公司限次反证检索、推理链检查、完整审计记录和来源删除脱敏。新增审核使用中央 `answer_reviewer` 预算，最多两次逻辑审核；底层请求尝试不等于此计数。反证最多两次、实际 top_k=5；30 秒窗口停止新调度，不能硬取消已在途的同步调用，超时结果不得使审核通过。无模型、缺证据、预算耗尽和审核异常均保留 warn/fail。历史关闭最终核验路径不增加此流程。

隔离副本 `/tmp/aika-review-completion-coydwi0u/repo` 排除 `.env` 与 `.codex`，含独立 Git 元数据、临时 HOME，复用依赖，以 `env -i`、空数据库变量运行。专项及相关回归 **215 passed**；`init.sh check` 退出 0（38 passed，前端 lint/build 通过，保留图谱 1.51 MB 告警）。首次收集遇到 Python 3.11 f-string 表达式含反斜杠的语法错误，已修正；首轮回归 212 passed，随后补充任务要求绑定、原文引用提升和反证 top_k/主体过滤的测试，最终定向为 215 passed。

当前实现及离线验证不能替代独立审查或真实模型、数据库和质量验收；RR-01 保持 in_progress，不标 done。原始工作树改动均保留，未提交/推送，未调用外部模型或数据库。后续需独立审查本轮增量及其与已有改动的交互，完成真实集成验证后才能冻结前置基线；不得直接跳到 CE-01。下方内容为历史记录。

最终补充：`init.sh test` 退出 0，**602 passed、3 skipped**（数据库 1、浏览器 2）；`eval-smoke` 退出 0，demo completed、QA 3 pass/2 warn、Agent 2/2。首次全量有 1 个旧流式分块断言失败，已按终稿缓冲合同更新并复测；后续补强免责声明、事实性标题、表头、跨主体/年份及复合陈述保护，最终全量覆盖。详细失败记录、复现环境及审查重点见 RR-01 合同末尾；不存在真实模型效果或上下文优化收益。

## 上下文工程实验计划已记录（2026-11-29，待实施）

用户要求先保存完整计划供后续对话接续，明确暂不做记忆优化。入口：[上下文工程实验计划](../context-engineering-experiment-plan.md)。先补齐各 Agent 节点及模型请求的输入/输出 Token、耗时、流式/并行/重试归属，再建立真实基线并确定单一证据选择对照；文档含 CE-01～CE-05 工作单、数据口径、验收和接手提示。

本次仅新增计划并更新交接、进度和 F08 记录；未实施观测或选择策略、调用模型、连接数据库、提交或推送。下方答案审核任务仍未完成，本计划没有关闭或暂停它；后续依用户届时指令与 WIP=1 安排任务，先写当前阶段合同。F08 保持原有未完成及阻塞状态。

## 答案审核 Agent 实现任务（未完成，2026-11-28）

用户授权实现和验证讨论中的后台自动审核，验收合同与进度见 [实现合同](../eval-pilot/bad-case-20261128/reviewer-implementation-contract.md)。已实现 LangGraph 流式缓冲与核验失败提示、无引用告警，以及投资问题生成前风险覆盖和限轮补检；定向测试 173 passed、check 通过。真实只读 PostgreSQL 后端及 Chrome→前端→后端→数据库的链路跑通，未调用模型，核验为 warn；不能替代完整审核能力的端到端验收。研究类完整触发、逐项审核与修订、生成后的反证检索、推理链检查及审计记录尚未实现，合同未满足，尚未独立审查。保留用户原有工作区改动，不提交；继续本任务前先核对工作树。

## 本会话接手入口（2026-11-28）

历史 Bad Case 分析和答案审核 Agent 候选设计见 [报告及会话交接](../eval-pilot/bad-case-20261128/reviewer-design.md)。本次任务仅整理文档及清理本会话生成的临时脚本；不改业务代码、调用模型、连接数据库或提交。设计为待讨论方案，不代表已授权实施。20 题开发实验、30 份答案待核、报告独立复审和独立测试的限制见该文档。

开始下一任务前依用户指令和 WIP 规则确定范围与验收合同；保护 Git 中已有业务及数据差异。本会话新增报告与台账、交接设计，并修改本目录 HANDOFF.md、PROGRESS.md、features.json；未提交。下方 Harness checkpoint 相关文字为历史记录，不代表现在的 Git 状态，具体以 `git status`、`git log` 为准。


- 当前任务：Brownfield Harness 初始化；范围仅工程入口、审计、架构、质量、功能清单及安全离线基线，不开发业务。实现和验证已完成，独立审查尚待下一会话；未经用户授权不提交。
- 本次文件：新增根 `AGENTS.md`、`docs/ARCHITECTURE.md`、`docs/QUALITY.md`、本目录 `AUDIT.md`、`features.json`、`HANDOFF.md`；修改本目录 `init.sh`，并追加 `PROGRESS.md`。未改业务代码及用户已有差异。
- Git checkpoint：起始 HEAD `6d7f795`，`main` 相对本地 `origin/main` 落后 1；没有新提交。用户原有修改与删除/未跟踪数据详见 `AUDIT.md` 和 `git status`；保存检查点前必须按文件核对，不能包含用户改动。
- 隔离副本 `/tmp/aika-harness-UVSBqc` 含工作树快照、独立 Git 元数据和仓库 `skills`，复用依赖，排除个人 `.codex`；以下是本次运行而非历史断言。环境清空模型、embedding 和数据库配置，测试不针对外部服务。
  - `.venv/bin/python -m pytest -q`：退出 0，525 passed、3 skipped（PostgreSQL 测试缺 `TEST_DATABASE_URL`；2 个浏览器测试缺地址/浏览器）。首次无 `.git` 的副本运行退出 1，510 passed、3 skipped、15 failed，失败原因是实验快照调用 Git；补齐独立元数据后复测通过。
  - `npm --prefix web run lint && npm --prefix web run build`：退出 0；图谱 chunk 约 1.51 MB，构建提示超过 500 kB。
  - `main.py demo --offline`：退出 0，Agent completed；`main.py eval --suite qa --offline --limit 5`：退出 0，5 题 3 passed、2 warned、0 failed；`main.py eval --suite agent --offline --limit 1`：退出 0，1 题 2/2。各命令使用临时 task/report 目录，不是质量全面通过。
  - `docker compose config --quiet`：退出 0；`init.sh verify-task`：退出 0，定向测试 38 passed，lint/build 和上述 smoke 完成；`bash -n init.sh`：退出 0。`init.sh e2e`：退出 2，缺 `AIKA_WEB_TEST_URL`；浏览器测试拦截 API。
- 阻塞/未验证：真实 PostgreSQL、模型、embedding、Neo4j 和真实端到端；正式实验需冻结资料和人工复核，并在获得授权后处理模型费用。QA 两个告警和 bundle 大小不在本任务中修复。
- 下一步：另开独立审查会话审查 Harness、检查用户原有 diff 和入口安全，再决定是否授权单独 Git checkpoint；审查结束、当前任务验收后，建议针对 QA smoke 的两项告警建立有验收合同的独立任务。
- 恢复：先读根 `AGENTS.md`、本文件、`features.json`、`AUDIT.md`、`QUALITY.md`，运行 `./docs/project-tracking/init.sh status`，核对 Git 工作树和临时副本是否仍存在；按照用户指令继续。

## 2026-11-28 独立审查结果

- 当前状态：独立审查完成，结论 **FAIL**；报告见 [REVIEW.md](REVIEW.md)。按用户要求等待人工确认，本轮未修复、暂存、提交或推送。上文是审查前交接和历史验证，不代表本次重跑结论；F09 清单状态尚未更新，仍需人工决定后续修复任务。
- 本次独立隔离验证：`verify-task` 退出 0，定向 38 passed、QA smoke 3 pass/2 warn；全量 `test` 退出 1（524 passed、3 skipped、1 failed，安装器 dry-run）；`eval-full` 退出 0 但 QA 50 题中 5 fail、27 warn，Agent 30/30；`e2e` 因未设置服务地址退出 2。完整命令、环境和限制见报告。
- 优先问题：`TEST_DATABASE_URL` 在 unset 后可能被 `.env` 重新载入，而集成测试含迁移及 TRUNCATE；QA 逐题失败不一定使评测命令失败。另有跟踪的 `.codex/config.toml` 环境下安装器测试失败，以及 WIP 仅靠文档约束。不要直接在可能含数据库配置的工作树运行全量测试。
- 建议下一步：人工审核报告并决定修复范围；先安全隔离测试数据库，再明确逐题失败的验收门禁，处理测试隔离和任务状态机制，完成修复后重新独立验收。保护现有业务、数据及配置差异；checkpoint 需单独授权并核对文件。

## 修复任务 H01（进行中）

验收合同：离线入口阻止 dotenv 恢复数据库配置；有副作用的 PostgreSQL 测试必须通过 pytest 显式开关启用，并在连接前拒绝非本机、非专用测试库及与普通数据库相同的目标；以无害配置测试 dotenv 和拒绝路径，不连接真实数据库。完成后记录命令与退出码，再开始 H02。

H01 完成（待独立复审）：`TEST_DATABASE_URL='' DATABASE_URL='' .venv/bin/python -m pytest -q tests/test_database_test_safety.py tests/test_postgres_retrieval.py` 退出 0，11 passed、1 skipped；显式启用并指定远程无害 URL 的单项测试退出 1，在连接前拒绝。实际数据库未连接；本机测试库专用性仍须执行者确认。此前一次编辑命令因 `python` 不存在退出 127，已用虚拟环境 Python 修正并重跑。

## 修复任务 H02（进行中）
验收合同：区分诊断、回归和验收；验收必须有完整非空报告且无失败或告警，未执行或结果缺失均失败；维持题目和评分规则，覆盖失败、告警、空及缺失。

H02 完成（待独立复审）：`TEST_DATABASE_URL='' DATABASE_URL='' .venv/bin/python -m pytest -q tests/test_eval_quality_gate.py tests/test_eval_platform.py` 退出 0，12 passed。QA 诊断只要求结果完整，回归禁止 fail 并维持原 0.35 分数线，验收另要求无 warn、全题及保存的可读取报告；其他套件尚无约定门禁，非诊断模式明确拒绝。未更改题目或评分。

## 修复任务 H03（进行中）
验收合同：复现 dry-run 故障并确认原因；测试固定项目目录、HOME、技能来源和宿主安装状态；不修改真实配置；定向测试通过。

H03 完成（待独立复审）：修复前定向测试退出 1；根因是默认项目目录读取当前仓库 `.codex/config.toml`，已有同名 MCP 服务触发冲突并退出 2。测试改用临时 cwd、HOME、CODEX_HOME 和虚拟 skill，模拟宿主命令；`TEST_DATABASE_URL='' DATABASE_URL='' .venv/bin/python -m pytest -q tests/test_aika_mcp_install.py` 退出 0，28 passed。真实配置未改动。

## 修复任务 H04（进行中）
验收合同：在功能清单新增独立任务生命周期，校验 ID、依赖和环、WIP、转换历史、合同、完成证据及阻塞原因；将检查接入 init.sh，自动化覆盖关键拒绝路径。

H04 完成（待独立复审）：`TEST_DATABASE_URL='' DATABASE_URL='' .venv/bin/python -m pytest -q tests/test_task_gate.py` 退出 0，3 passed；`./docs/project-tracking/init.sh task-gate` 退出 0。功能状态和任务生命周期各自独立，检查任务转换历史、依赖及证据；该门禁是清单一致性检查，不是防止手动篡改的工作流引擎。

正在准备隔离副本进行最终离线回归；以上各项代码仍待新的独立复审。

## 2026-11-28 修复后最终离线验证

隔离副本 `/tmp/aika-repair-3DmJ6t/repo` 包含当前工作树、独立 Git 元数据，排除 `.env` 和个人会话目录，复用本机依赖；以 `env -i`、临时 HOME 执行。日志在 `/tmp/aika-repair-3DmJ6t/`，仅本机暂存。未使用真实数据库、付费模型或外部服务。

- `init.sh test`：最终重跑退出 0，543 passed、3 skipped（数据库 1、浏览器 2）；初次为 542 passed、3 skipped。随后增加直接 pytest 的默认隔离和 dotenv 子进程测试后重新全量验证。另以无害远程 sentinel 地址执行 `TEST_DATABASE_URL=postgresql://remote/aika_test_fake DATABASE_URL=postgresql://remote/production .venv/bin/python -m pytest -q tests/test_database_test_safety.py tests/test_postgres_retrieval.py`，退出 0，12 passed、1 skipped。
- `init.sh check`：退出 0；定向 pytest、任务门禁、前端 lint/build、diff 检查通过；前端图谱 chunk 约 1.51 MB 的告警仍在。
- `init.sh eval-smoke`：退出 0；demo 完成，QA 5 题 3 pass、2 warn；Agent 1 题 2/2。
- `init.sh eval-full`（诊断）：退出 0；QA 50 题 18 pass、27 warn、5 fail，Agent 15 题 30/30。诊断退出 0 仅表示执行及结果完整，不代表质量达标。
- `main.py eval --suite qa --offline --mode acceptance --report-dir <临时目录> --json`：退出 1；上述 5 fail、27 warn 被验收门禁拒绝。题目与评分未改，业务 Bad Case 未修复。
- `bash -n docs/project-tracking/init.sh`、`init.sh task-gate`、`git diff --check`：各退出 0。原 REVIEW.md 保持不变。

待验证：授权的隔离 PostgreSQL 集成、真实模型和外部服务、真实浏览器到后端链路及独立复审。修复并不等于独立审查通过；停止并等待新的 Evaluator。未提交、未推送。

## 2026-11-28 独立复审 REVIEW-02

- 本轮独立复审完成，Harness 初始化结论 **FAIL**：H01 FAIL（本地地址别名可绕过同库比较）、H02 FAIL（缺逐题详情的报告可通过验收函数）、H03 PASS、H04 FAIL（CI 不检查实际功能清单）。复现步骤、边界与修复建议见 [REVIEW-02.md](REVIEW-02.md)；原 [REVIEW.md](REVIEW.md) 保留。本轮不修复实现、不提交、不推送，等待人工确认。
- 本轮隔离副本 `init.sh test` 退出 0（543 passed、3 skipped）；`init.sh check` 退出 0（38 passed、前端 lint/build 成功，chunk 大小警告）；`eval-smoke` 退出 0（QA 3 pass、2 warn）；两种临时 HOME 的安装器测试各 28 passed。其他定向和负例见复审报告。未连接真实数据库或外部服务，未做真实浏览器到后端验收；历史业务评测告警不构成本轮 Harness FAIL 的理由。
- F09 已更新为部分验证及复审阻塞；H01–H04 的 done/history 保留为修复会话声明，不等于独立复审通过。未来需先依用户决定安排单独修复和独立复审；检查点须获授权并逐文件及混合文件逐 hunk 核对，保留用户原有差异。

## Harness V1.0 收尾验收合同（2026-11-28）

仅修复 REVIEW-02 的 H01、H02、H04，H03 不改。H01 对未明确或无法解析的普通数据库目标默认拒绝，别名同库在连接前拒绝；H02 核对报告必要元信息、唯一题目 ID、逐题评分和汇总，验收与实际题集核对并检查保存结果；H04 在 CI 执行实际功能清单门禁。仅运行定向回归与必要安全离线检查；不连接数据库或付费服务。修复后最多一次独立定向复审，未经人工确认不保存 Git checkpoint。

H01 收尾回归：`TEST_DATABASE_URL='' DATABASE_URL='' .venv/bin/python -m pytest -q tests/test_database_test_safety.py tests/test_postgres_retrieval.py` 退出 0（17 passed、1 skipped）；未连接数据库。普通数据库地址必须在 pytest 启动时显式提供、无 URL 选项且库名不同，不能确认时拒绝。

H02 收尾回归：`TEST_DATABASE_URL='' DATABASE_URL='' .venv/bin/python -m pytest -q tests/test_eval_quality_gate.py tests/test_eval_platform.py` 退出 0（19 passed）。报告必须含运行、题集和环境元信息、每题 ID/问题/分类/评分指标，并与独立加载的题集和重新汇总的统计一致；保存报告仍需读回一致。

H04 收尾回归：`TEST_DATABASE_URL='' DATABASE_URL='' .venv/bin/python -m pytest -q tests/test_task_gate.py` 退出 0（3 passed）；CI 中相同的 `python docs/project-tracking/task_gate.py` 对真实清单退出 0。临时复制真实清单并将 H02 ID 改成 H01 后同一程序退出 1，报告 ID 不唯一；首次负例脚本错误地断言输出含英文 duplicate，脚本退出 1，修正为检查实际输出 globally unique 后退出 0。

其他定向验证：离线 QA 2 题生成并读回报告，命令退出 0，2 pass；`git diff --check` 退出 0。未连接数据库或外部服务。H01、H02、H04 实现待一次独立定向复审；尚未获得复审通过，不能宣布 Harness V1.0 已验收或保存 checkpoint。人工确认前需逐文件及混合文件逐 hunk 核对，禁止包含用户已有差异。

## 2026-11-28 Harness V1.0 最终定向复审

- 结论：**H01 PASS、H02 PASS、H04 PASS**；H03 沿用 REVIEW-02 的 PASS，本轮未重复审查。仅限约定的三个问题，不代表真实数据库、外部服务或产品验收。未修复代码，未连接数据库或付费服务，未暂存、提交或推送。
- H01：独立临时 pytest 以 `localhost/aika_test_example` 为测试目标、分别以 `127.0.0.1` 和 `[::1]` 的同名普通库重放，两个进程均退出 1，fixture 输出 `Unsafe test database`，测试体的连接哨兵均未执行。
- H02：REVIEW-02 原始缺详情报告在 diagnostic、regression、acceptance 均返回 1；从完整对照报告分别删除 `case_id`、删除 `score`、更改汇总分数均返回 1，完整对照返回 0。定向测试覆盖重复/替换 ID、缺指标及保存状态。
- H04：CI 明确执行 `uv run python docs/project-tracking/task_gate.py`；同一程序读取其相邻实际清单。复制当前清单和门禁到临时目录，正常清单用相同命令退出 0；将 H02 ID 改为 H01 后退出 1，输出 `IDs must be nonempty and globally unique`。这是本地模拟 CI 命令，未触发远程 CI。
- `env -i`、临时 HOME、数据库变量置空执行 `pytest -q tests/test_database_test_safety.py tests/test_postgres_retrieval.py tests/test_eval_quality_gate.py tests/test_eval_platform.py tests/test_task_gate.py`：退出 0，39 passed、1 skipped；跳过的是破坏性 PostgreSQL 集成。临时复现材料位于 `/tmp/aika-final-review-Xvpadb`。
- 技术债务：任务门禁仅核验清单自述的一致性，不能证明历史或证据真实（REVIEW-02 已记录）；真实集成及既有业务评测告警仍待独立任务处理。
- 候选 checkpoint 相对本地 HEAD `6d7f795`：完整新增 `AGENTS.md`、`docs/ARCHITECTURE.md`、`docs/QUALITY.md`、`docs/project-tracking/{AUDIT.md,HANDOFF.md,REVIEW.md,REVIEW-02.md,features.json,task_gate.py}`、`tests/{conftest.py,test_database_test_safety.py,test_eval_quality_gate.py,test_task_gate.py}`；跟踪文件限 `.github/workflows/ci.yml` 新增 manifest step、`aika/cli.py` 的 QA 模式和质量门禁 diff、`docs/project-tracking/init.sh` 的 Harness 入口 diff、`docs/project-tracking/PROGRESS.md` 末尾两段、`tests/test_aika_mcp_install.py` 的 dry-run 隔离 hunk、`tests/test_postgres_retrieval.py` 的 fixture 替换及相应 import 删除。各文件按本地 HEAD 的 diff 审核，尤其混合文件逐 hunk 核实；原有业务、数据、配置及 `tests/test_curated_data_paths.py` 不纳入。缺少完整起始快照，无法仅凭现有证据证明所有混合文件 hunk 的来源；人工确认范围后再操作。

## Harness V1.0 初始化结束及 checkpoint 准备（2026-11-28）

用户已确认最终定向复审通过，Harness V1.0 初始化阶段正式结束。按已列候选范围准备选择性暂存；原有业务、数据和配置修改保留在工作树。暂存范围须经用户确认后才使用 `feat(harness): establish AIKA development harness v1.0` 提交；提交后核对分支和远程状态，另待用户确认推送。真实集成的未验证范围与已有技术债务保持不变。

暂存快照依赖核对：从 Git index 导出独立副本，复用 `.venv`，以独立临时 HOME/CODEX_HOME 和空数据库变量运行 H01/H02/H03/H04 相关测试，67 passed、1 skipped；`init.sh eval-smoke` 退出 0。首次把 HOME 设为快照目录，仓库跟踪的 `.codex/skills` 被当作用户已安装 skill，安装器测试 1 failed、66 passed、1 skipped；改为独立 HOME 后复测通过。快照未包含原有业务 diff 或实际数据库/外部服务。暂存内容和范围仍待用户确认，尚未提交或推送。

## 2026-11-28 历史 Bad Case 归因

用户要求执行 20 题历史对照的 Bad Case 分析，暂不改代码。本次新增 [验收合同及分析报告](../eval-pilot/bad-case-20261128/report.md)、80 份答案和 204 条要点台账、20 题 E/F 表及哈希清单；工作区原业务差异保留。实际检查图片使用的评分 SHA-256 `2d05c4af66ae9cf86dfcdba2636b5e6d95c779582aa5f90f15061a835bc97b8b`，80/80 与原运行记录哈希匹配，20/20 E/F 候选哈希及配对 ID 一致。题均要点覆盖率 E→F -7.5 个百分点由 012 和 013 的评分差贡献；014 为旧解析漏脚注并有历史单题隔离重测。报告链接、CSV 行数和哈希核对通过；未重新调用模型或数据库、未改代码、未提交。

限制：全量机器筛查和重点案例分析不等于 80 份人工重判；30 份答案含待核，独立盲审和协议抽查未完成；本报告亦待独立审查。正式独立题集、真实集成与用户试用仍未完成；F08 保持 blocked。下一步可由独立评审核对报告与待核，再经用户决定后进行修复任务；禁止把历史单题重测当作生产验收。
