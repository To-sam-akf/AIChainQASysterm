# AIKA 架构现状

主体入口说明起于 2026-11-28 静态检查，P2～P12 更新至 2026-12-05，p13～p19 的 API/QA/成果/MCP/前端/脚本边界更新至 2026-12-06；当前工作树包含未提交的用户改动。真实模型与 PostgreSQL 的限定验收范围见下文及 [历史验证记录](QUALITY.md)，不能据此视为完整浏览器多服务链路已经验收。

## 入口和职责

- `main.py` → `aika.cli`：本地 API、Web、独立研究 Agent、demo 和评测入口。React/Vite 在 `web/src`，通过 `/api` 访问 `aika.api` 装配的 FastAPI 路由；领域路由位于 `aika/api_routes/`。
- API 中的 `ConversationStore` 和 `conversation_tasks` 管理会话、后台任务、角色事件和 SSE 重放；显式开启研究后，知识管理意图经 `knowledge_base`，研究问题经 `QAEngine`；关闭时由 `ordinary_chat` 独立轻量客户端调用已配置 LLM，复用现有消息存储与受管普通任务，不装配研究引擎或工具。任务状态和事件持久化到 `data/conversations`；当前设计为单用户、单后端进程。
- `QAEngine` 的研究同步/流式请求统一通过 `agents/qa_agent.py` 进入 `LangGraphAgentRunner`，集中协调器调度检索。`agent_state.py` 唯一定义共享 DTO，`agent_support.py` 提供共享规划、结果组装和合并；`agent_runner.py` 仅保留兼容重导出，legacy/fixed workflow 执行逻辑已退役。独立任务调用 QAEngine 公共入口。
- `qa_config.py` 集中解析模式、选择与能力配置，`qa_services.py` 分离本地装配和研究准入。`QA_MODE=research|demo` 默认 research，离线 CLI 显式 demo；启动/状态读取不构造研究客户端，必要服务在新任务或显式继续时装配并执行只读就绪检查。历史来源核验通过独立数据库 reader，不构造生成或 embedding 模型。
- CLI 的 `agents/research_agent.py` 是另一条独立研究任务路径，组织研究结果和报告；不应与会话 QA 的角色展示视为同一执行器。
- `aika/aika_mcp/server.py` 注册 MCP 工具，`aika/aika_mcp/tools.py` 通过 `aika_core` 的 SQLite/CSV 等后端提供证据、公司和图谱研究能力；`aika/aika_cli.py` 提供安装、索引等公开 CLI。它不是 Web 请求的必经代理。Skill 在 `skills/aika-research`，打包配置包含示例知识包和 Skill。

测试公共假模型、检索器、会话/检查点构造器及进程观察辅助归入 `tests/support/`，测试模块不再互相导入工具；原故障子进程仍以测试模块的 `-m` 入口执行。通用观察、哈希与完整目录备份归入 `scripts/support/`，由测试和验收脚本共同引用，不依赖 pytest 或假模型。普通业务导入不加载开发工具；验收工具仅显式 `--offline` 时启动 pytest，真实准备/观察/备份路径不导入测试。新准备包冻结全部 `scripts/support/*.py`，历史清单和结果不改写。

## 问答、检索和核验

开启研究的会话消息 → API 创建/恢复任务 → 角色上下文 → `QAEngine` → 规划及上下文处理 → 图谱、原文 RAG、结构化研究和语义检索工具 → 证据排序及必要时补检 → 生成答案 → `agents/verification.py` 核对答案与引用，必要时修订或收缩到证据摘录 → 保存事件并推送 SSE。LangGraph 中包含对应的检索和 `verify_answer` 节点，工具封装见 `agent_tools.py`；具体分支随配置及数据可用性变化。图谱由配置明确选择 CSV 或 Neo4j，空结果与故障不触发后端或数据目录切换；PostgreSQL 检索实现位于 `postgres_retrieval.py`，语义检索依赖 embedding 配置。离线 CSV 演示不证明 PostgreSQL、模型或语义检索有效。

普通对话使用 `OpenAICompatibleClient` 与同一 `.env` 模型配置；只有当前问题、近期同会话 user/assistant 对话及明确纠正进入普通提示，不读取研究报告正文、不传 tools。上下文使用现有显式窗口、输出预留和 token 计数器，窗口未知或当前内容超限则失败。首版 provider 非流式，受管线程先保存等待进度，生成后保存 answer_delta 与终态，SSE 只重放；request_id 按原合同幂等。`POST /api/conversations/{cid}/tasks/{tid}/cancel` 仅取消普通轮，停止后续尝试、拒绝迟到结果，已经发出的 HTTP 请求等待原连接超时/返回后排空；不保证撤销 provider 消费。重启将普通活动轮标为 interrupted，不接研究恢复接口。普通轮的投影不会根据文字中的旧来源标识触发来源查询，研究轮保留来源核验及脱敏。

动态资料在 `knowledge_base.py` 管理接收、处理、索引、重试和删除；正文及检索块使用 PostgreSQL，关键词与语义状态分开。会话存储、资料删除和历史引用脱敏逻辑分别见 `conversation_store.py`、`knowledge_base.py`、`api_projection.py`。数据导入/迁移由 README 中显式脚本操作，Harness 不自动执行。默认研究数据路径为 `data/curated/`（`aika/aika_core/data_paths.py`）；该目录所需私有资料的完整性应在集成环境另行确认。

## 动态知识库增量图谱（2026-12-14）

动态资料仍是先完成解析、切块和文本写入 PostgreSQL，再由 `dynamic_graph_service.py` 的有界 worker 按 `(document_id, version, extractor_version)` 异步处理图谱；上传请求不等待模型或 Neo4j。`003_dynamic_graph.sql` 以 additive 方式新增任务/head/实体/断言/多来源证据/outbox/预算/操作快照/版本原文留存/审核/目录审计/合并记录，不改写 `data/curated`、历史实验或已存在的资料行。`db/rollback/003_dynamic_graph_rollback.sql` 是显式运维回滚，只删除 003 创建的对象；文本资料、版本原文与 `rag_chunks` 不受影响，回滚前须先导出图审计与 outbox 并暂停新任务。

抽取在 `dynamic_graph_extraction.py` 内按 chunk 批次限流，模型只输出候选与精确 quote，服务端计算哈希并核对版本、页码和区间；没有可回查原文的候选不入库。快照不可变，重试优先复用，物理模型调用经 `dynamic_graph_budget.py` 的持久预占与操作键去重。`dynamic_graph_resolution.py` 只按权威目录的外部标识、类型内规范名和登记别名精确复用，歧义实体和新实体保留待审，不由模糊名称自动合并；`dynamic_graph_merges.py` 的合并/撤销保留历史身份与目录修订审计。

投影先写 PostgreSQL outbox（不可变清单、generation、payload hash），再由独立的 `Neo4jDynamicWriter` 在专用 namespace 幂等 upsert；写入前要求唯一约束存在，分批提交全部成功后才交回执。`dynamic_graph_store.py` 在回执核对后才切换该文档 head，再撤销旧版本证据；跨 PostgreSQL/Neo4j 不宣称原子事务，未确认 outbox 按原 payload/generation 重放，中断保留旧 active 图。研究查询走独立只读 `DynamicGraphQuery`，先读 PostgreSQL 当前 head 与已确认清单，再限量查 Neo4j，并逐条复核审核状态、来源撤销和原文区间哈希；`qa_retrieval.query_graph` 的接入把关系映射为现有证据卡并携带独立 `graph_source_dependency`，图谱服务故障记录为检索缺口，不伪报空图。资料删除在同一文本事务中撤销 head/证据、取消待投递 outbox、清除快照和版本原文留存。

抽取结果默认自动接受（`KNOWLEDGE_GRAPH_AUTO_ACCEPT=true`）：`persist_candidates` 在同一实体锁事务内由 `policy:auto-accept-v1` 接受通过版本原文、页码和区间哈希校验的候选，避免跨文档并发产生重复待审实体，仍写 `knowledge_graph_reviews` 审计并保留界面撤销/拒绝。可用 `KNOWLEDGE_GRAPH_AUTO_ACCEPT_PREDICATES` 限定自动接受谓词，其余候选保持待审；设 `KNOWLEDGE_GRAPH_AUTO_ACCEPT=false` 恢复全人工审核。该策略只改变接受方式，不改变证据、来源撤销或版本切换规则。

## 单股研究分析时点与证据过滤（2026-12-14）

`stock_entry` 在现有会话消息入口冻结标的目录身份、`as_of`、双周期和模板版本后进入默认研究任务；分析时点写入 `ResearchState.cutoff_date`（可为带时区的精确时间戳，旧问题的日期截止仍兼容）。`as_of.py` 统一解析截止时间与来源公开时间：只有公开时间已被证明不晚于截止时刻的材料才进入模型上下文；仅日期且与精确截止同日无法判断先后、只有年/月且覆盖截止日、缺少公开时间或明确晚于截止的材料均被排除，排除的定位元数据（无原文）写入 `research_as_of.excluded` 和任务检查点元数据。日期截止沿用原先按日包含语义。

检索层在图谱、RAG、语义、投研证据、GraphRAG 与补检结果进入 `AgentResult`/查询成果/角色引用前执行同一过滤；`CentralizedCoordinator` 与 LangGraph 节点在请求装配前再次核对。证据卡保留所属期、公开时间、来源版本、报告/分块与页码/章节/链接定位；来源版本与原文身份进入 UID，后续更正作为新对象保存，不覆盖历史证据。同会话旧报告读取与显式成果导入按旧任务冻结时点和来源证据双重过滤；只有已证明不晚于当前时点的旧成果才可读取/导入，后续研究仍按原证据重新核验。

发布前 `TaskResearchRuntime.publish` 重读清单中的当前证据与非覆盖摘要来源，确认其时点合格；`research_publication` 对最终引用卡片复核同一条件，发现不合格材料则阻止发布并保留已核验缺口。模型请求、结果诊断与排除原因可经普通会话消息和 SSE 入口读取；离线受控模型/索引测试见 `tests/test_as_of_investment.py`，未涵盖真实数据源版本历史或模型预训练知识边界。

## 单股研究业务与 AI 关联分析（2026-12-14）

对带冻结 `investment_research` 的任务，`aika/ai_business.py` 在 `verify_answer` 阶段从最终选定时点合格证据卡确定性生成“业务与 AI 业务关联”小节，追加到模型回答之后再执行覆盖、核验、`before_finalize` 和发布；因此对话回答、最终报告对象、`result.answer`、SSE `final` 与导出共用同一正文，结构化结果另存 `result.ai_business_association` 与紧凑诊断摘要（用户可见内容以回答小节为主，结构化字段主要供 API/JSON 复核）。分级为披露的 AI 收入、可核实的产品或供货、概念性提及、未知：只有公司正式披露能把公司级分级提升为披露 AI 收入或可核实产品/供货；仅第三方线索时公司级只标为概念性提及（第三方），第三方供货细节仍作为线索列示。AI 收入占比只在正式披露同时给出收入类分母口径时列示，分部或产品收入总额永不换算为 AI 收入，研发投入或总资产等无关占比不会被归到 AI 收入；研报、新闻和宣传线索单列为第三方线索，与公司事实分列；模型自行写出的 AI 收入/占比数字若不属于正式披露的金额与占比，会在追加小节前移除，正式披露支持的金额/增长表述保留。来源分类优先使用 `EvidenceCard.source_type`（RAG、语义检索与已归一化的图谱记录携带该字段；缺少时回退报告 ID、标题和来源层级，来源登记可补充该字段）；旧图检查点缺少该可选字段时由 `EvidenceCard` 的 `checkpoint_optional_fields()` 声明按默认空值解码（D-075），`research_plan` 与审计规则闭包未改。主验收见 `tests/test_ai_business.py`（四类样本、占比与分母、无关占比、分部总额排除、第三方分列、模型误写清理、时点前后与导出），浏览器渲染见 `tests/test_research_browser.py`；未验证真实年报句式覆盖、真实模型行为、单公司多业务线独立分级和真实数据源。

## 单股财务分析与确定性计算（2026-12-15）

同一 `verify_answer` 阶段，`aika/financial_analysis.py` 从最终选定的时点合格证据卡中用确定性规则提取营业收入、归属于上市公司股东的净利润和经营活动产生的现金流量净额等正式披露原值，并保留所属期、币种、单位、合并范围、引用与来源；第三方的财务数值只列为线索，不参与计算。两期值仅在币种、期间长度和合并范围可比且上期不为零时输出增速，公式写成“（本期 − 上期）÷ 上期 = 增速”，原值行与公式续行分列；不同币种、不同期间、不同合并范围、分母为零或所属期无法确认时只说明原因，不输出增速；首期确定性计算只覆盖人民币且上期须为正数。`numeric_evidence.period_change` 只接受该显式公式形状，并要求两个原值能在被引用的证据中按同一公司、明确且有序的会计期间对齐，才把跨期计算结果标记为已核验；通用 `arithmetic` 的跨期限制不变，来源自由的算式仍不能被自证。模型自行写出的财务增速若无法复算会在追加小节前移除；结构化结果另存 `result.financial_analysis` 与紧凑诊断摘要。主验收见 `tests/test_financial_analysis.py`，浏览器渲染见 `tests/test_research_browser.py`；未验证真实年报财务表句式覆盖、真实数据源和真实模型质量。

## 单股行业景气分析（2026-12-15）

同一 `verify_answer` 阶段，`aika/industry_analysis.py` 在业务小节之后、财务小节之前追加确定性的“行业景气”小节，并在 `result.industry_analysis` 与紧凑诊断中保存结构化结果，因此回答、SSE `final`、GET、任务研究快照与 Markdown/JSON 导出共用同一正文。细分行业取公司目录的 `chain_segment`（`aika/domain_lexicon.company_segment`），按 `/`、`、` 拆分后与机构统计原文中的指标主体匹配，作为“适用理由”的确定性依据；指标词表覆盖出货量/交付量、产量、销量、产值、市场规模、资本开支、订单、均价、产能利用率、景气指数、PMI、渗透率和进出口额，且按指标限定可接受单位（数量、金额、百分比或指数点），因此“出货量同比增长 20%”不会被误读为出货量取值。发布机构、统计口径（地域范围与规模以上等定义）从原文与机构白名单中提取；只有白名单机构形成可核验指标，其他发布机构单列为第三方线索，缺少发布机构或统计期间的数据只保留事实并记为缺口。两期观察值只有在同一指标、同一发布机构、同一统计口径、同一单位且期间口径一致时才输出“上升/下降/持平”方向，不换算百分比；单期、口径变化、发布机构或单位/币种不同、同期数值冲突时保留可用事实并说明趋势缺口。不生成跨指标景气总分（`composite_score` 恒为 `None`），模型自行写出的景气分数或指数若无法对应已核验观察值，会在追加小节前移除；既有研究计划与审计规则闭包未改。主验收见 `tests/test_industry_analysis.py`（会话入口同步/流式、GET、快照与导出、单期、口径变化、缺发布机构、第三方线索、时点前后、普通研究不追加、无证据缺口、模型分数清理），浏览器渲染见 `tests/test_research_browser.py`；未验证真实统计机构版本与真实研报句式覆盖、真实模型质量，问句含“指标”时既有通用指标覆盖格在计划层无法收口，本轮未改。

## 单股大盘环境分析（2026-12-15）

同一 `verify_answer` 阶段，`aika/market_analysis.py` 在业务小节之后、行业景气小节之前追加确定性的“大盘环境”小节，并在 `result.market_analysis` 与紧凑诊断中保存结构化结果，因此回答、SSE `final`、GET、任务研究快照与 Markdown/JSON 导出共用同一正文。分析只识别明确的 A 股宽基指数名称（上证指数、深证成指、创业板指、沪深300 等），从证据原文按指数名配对提取带明确日期的收盘点值（同一句出现多个指数名时按顺序配对，没有对应点值的指数不会被借用其他指数的取值），按“同一指数、按日期排序”的冻结序列展示观察区间、每个观察值与来源/引用，并只对区间首尾做确定性点值比较（差值四舍五入到 0.01 点并给出上升/下降/持平方向；百分比只保存在结构化结果中，不写入回答，避免无来源计算值触发既有数值核验失败）。晚于冻结分析时点的行情即使出现在已合格证据卡内也会从序列排除，排除记录只保留原因与引用、不显示取值或日期；单期、同一日期取值冲突、缺少来源或日期的行情只保留事实并记录区间变化缺口，不伪造指数。证据中的大盘预测句（预计、目标点位等）不当作已发生行情，模型自行写出的点位预测或无序列支撑的点位在追加小节前移除；本节不生成独立大盘方向预测、点位目标或投资建议。既有发布合同、`verify_answer_support` 与核对路径未改。主验收见 `tests/test_market_analysis.py`（会话入口同步/流式、GET、快照与导出、区间变化、单期、冲突、缺来源、排除卡内截止后行情、证据层时点前后、缺行情、服务故障、模型预测清理、普通研究不追加），浏览器渲染见 `tests/test_research_browser.py`；未验证真实行情供应商时间戳、复权/停牌口径、交易日历与真实模型质量。

## 单股竞争与成长分析（2026-12-15）

同一 `verify_answer` 阶段，`aika/growth_analysis.py` 在财务小节之后追加确定性的“经营、竞争与成长”小节，并在 `result.growth_analysis` 与紧凑诊断中保存结构化结果，因此回答、SSE `final`、GET、任务研究快照与 Markdown/JSON 导出共用同一正文。小节按“需求 → 订单 → 收入 → 利润”逐项列出证据与性质：需求取自已生成的行业景气分析（只能来自同指标、同发布机构、同统计口径的两期观察值），订单取公司正式披露中不含风险与反向措辞的订单/中标/合同/交付语句、并移除数值以免复用未核验金额，收入与归母净利润取自确定性财务分析的原值与方向；收入/利润只写原值、期间与方向，百分比与公式留给“财务与确定性计算”小节，避免重复的无公式计算触发数值核验。四个环节之间的“联系”一律标为推断，只说明已核验事实的方向关系，不构成因果证明；行业需求上升而缺少公司正式披露的订单证据、订单证据与收入或利润方向不一致时记为断点并列出待验证事项，需求方向无法确认（单期、口径不可比或多指标方向冲突）时只标“未确认”。第三方订单线索单列、不提升为公司事实；竞争风险与反向证据按公司正式披露与第三方线索分列，未检索到时记为缺口并明确不能据此认为不存在。模型自行写出的交易建议、目标价、未经校准的概率、跨维度成长/竞争评分与无订单序列支撑的订单增速在追加小节前移除。既有发布合同、`verify_answer_support` 与核对路径未改。主验收见 `tests/test_growth_analysis.py`（会话入口同步/流式、GET、快照与导出、四环节性质、推断联系、需求上升缺订单断点、需求方向未确认、收入增长利润下降的反向断点、财务缺失、第三方订单线索、模型建议/概率/评分/订单增速清理、时点前后、普通研究不追加、无风险证据缺口、订单金额不伪造），浏览器渲染见 `tests/test_research_browser.py`；未验证真实订单/合同披露句式、真实数据源、真实模型质量与订单金额的确定性核验。

## 单股估值依据分析（2026-12-15）

同一 `verify_answer` 阶段，`aika/valuation_analysis.py` 在成长小节之后追加确定性的“估值依据”小节，并在 `result.valuation_analysis` 与紧凑诊断中保存结构化结果，因此回答、SSE `final`、GET、任务研究快照与 Markdown/JSON 导出共用同一正文。小节只使用分析时点合格证据：方法为明确标注的“市盈率区间示例法”（`formal_use=false`），财务输入取确定性财务分析中最近一期归母净利润原值（保留所属期、单位、引用与来源），行情输入取分析时点前最近的、带明确日期与来源的总市值行情；区间按“股权价值下界 = 归母净利润 × 15 倍、上界 = × 25 倍”复算，示例倍数区间 15–25 倍声明为非市场校准参数。回答同时展示输入时点、标为事实的冻结输入、当前市盈率（计算，仅作输入对照）、标为计算的区间复算公式与结果、示例假设、区间适用条件、局限、资料缺口与方法边界，并明确示例不自动用于正式研究、不构成目标价、估值结论、高估或低估判断或交易建议。归母净利润为负/为零、外币或母公司口径时方法不适用；缺少行情、行情缺少日期或来源、行情晚于分析时点被排除、同一日期取值冲突时省略区间并列出缺口。晚于分析时点的行情即使内嵌在已合格证据卡中也会被排除出冻结输入；模型自行写出的目标价、合理估值区间、市盈率倍数、未经校准的概率与交易建议在追加小节前移除。为让复算区间可被既有数值核验，`numeric_evidence.valuation_range` 只接受声明“示例方法”与“复算”且财务原值可按所属期对齐的“下界/上界 <期间> <原值> × <倍数> 倍 → <结果>”形状；通用 `arithmetic` 与 `period_change` 不变。既有发布合同、`verify_answer_support` 与核对路径未改。主验收见 `tests/test_valuation_analysis.py`（会话入口同步/流式、GET、快照与导出、示例方法与冻结输入复算、缺失行情/财务与方法不适用、缺日期、同日冲突、截止后行情排除、模型估值主张清理、普通研究不追加），浏览器渲染见 `tests/test_research_browser.py`；未验证真实行情供应商与总市值口径、真实模型质量，以及 DCF、可比公司等正式估值方法的复算。

## 单股研究结论与多空情景（2026-12-15）

同一 `verify_answer` 阶段，`aika/judgment_analysis.py` 在“估值依据”小节之后追加确定性的“投资研究结论与多空情景”小节，并在 `result.judgment_analysis` 与紧凑诊断中保存结构化结果，因此回答、SSE `final`、GET、任务研究快照与 Markdown/JSON 导出共用同一正文。小节把已核验的确定性分析汇总为两个独立判断：中长期基本面与短期事件。中长期方向只由行业需求方向（来自行业景气分析）、营业收入与归母净利润同期方向（来自确定性财务分析）按确定性符号汇总，AI 业务关联只作为覆盖与依据、不单独改变方向；短期方向只由公司正式披露的正面/负面事件汇总，第三方事件线索单列且不参与方向。每个周期展示方向（偏多/中性/偏空）与定性研究信心（高/中/低）并说明覆盖、关键假设、反证与断点；同时列出依据、反证、触发条件与失效条件，短期事件另列偏多与偏空两个条件情景并展示已发生的大盘区间变化作为事件背景（只引用“大盘环境”小节的方向，不重复点值）。只有全部核心方向信号已知且相反方向互相抵消时才输出中性，未知不得用中性填充；同一期间财务数值冲突、同一事件主题正负披露并存、缺少全部方向信号等核心冲突或缺失时，该周期标“证据不足”、省略其方向与信心并保留已核验事实，另一周期不受影响。短期利空与长期改善分属不同周期，可同时呈现（`cycle_relation.status=coexist`）但不互相抵消，也不合并为跨维度总分。模型自行写出的未经校准概率、目标价、交易建议、独立大盘预测与跨维度评分在追加小节前移除。用户可见小节不使用“风险”一词（改用“反证”“竞争证据”等），避免在没有任何风险披露时触发既有 `risk_support` 硬核验；共用核验、计划与发布闭包未改。主验收见 `tests/test_judgment_analysis.py`（会话入口同步/流式、GET、快照与导出、方向与信心、依据/反证/触发/失效、短期利空与长期改善并存、中长期核心冲突省略方向与信心、短期事件主题冲突、缺失证据不填中性、平证据给中性、截止后事件排除、模型主张清理、确定性子节无概率与数字、普通研究不追加），浏览器渲染见 `tests/test_research_browser.py`；未验证真实模型质量、真实事件披露句式与真实数据源。

## 单股用户投资框架与规则适用（2026-12-15）

会话消息入口的 `investment_research` 增加可选 `framework_id` 与 `framework_version`（同时提供或同时省略）。`stock_entry` 在准入时用 `aika/investment_framework.py` 的注册表解析版本并把定义深拷贝为规则快照写入冻结参数；未知标识、未知版本与已退役版本由 `UnknownFramework`/`NotApplicableFramework` 映射为 422，不创建任务，未选择时进入通用研究模板。`verify_answer` 阶段在“投资研究结论与多空情景”之后追加确定性的“投资框架与规则适用”小节，只读取冻结快照、不回查注册表，因此后续框架升级、修正或退役不改变已受理任务；旧任务缺少该字段时按通用模板读取。小节按所选版本逐条展示规则、状态（满足/未满足/证据不足）、依据与未满足条件，并说明规则对前文结论的影响；行业主题、投资风格/因子、公司属性与行业景气度四个维度分别记录、互不折算。规则只说明研究结论在框架下的适用范围与待验证条件，不改变确定性判断方向，也不生成跨维度总分或策略评分，不输出目标价、收益概率或交易建议；依据分别取公司目录的产业链环节、财务分析的同期方向、公司正式披露的所有权表述与行业景气分析的同口径两期方向，缺失或不可比时记证据不足。模型自行写出的框架评分、概率、目标价与交易建议在追加小节前移除。结构化结果另存 `result.framework_analysis` 与紧凑诊断，回答、SSE `final`、会话 GET、任务研究快照与 Markdown/JSON 导出共用同一正文；共用计划、核验与发布闭包及 `schema`/runner/codec 未改。主验收见 `tests/test_framework_analysis.py`（通用模板、逐条依据与未满足条件、四个维度独立、缺失证据不为满足、422 准入、快照冻结与退役回看、流式/GET/导出/快照共用、普通研究不追加、模型主张清理、渲染小节可核验与可发布），浏览器渲染见 `tests/test_research_browser.py`；未验证 Web 框架选择表单项、真实用户框架定义、框架编辑器与真实模型质量。

图谱浏览使用只读统一视图：`dynamic_graph_view.py` 从 PostgreSQL 当前 head 读取已确认、已接受、未撤销且文档未删除的动态关系，按端点+谓词去重后追加到 curated CSV 行之后，并标记 `origin=dynamic`、`source_tier=dynamic`。`GET /api/graph/summary` 返回 `dynamic_view` 的 available/unavailable/disabled 状态与计数；视图查询失败时仍返回 curated 图，不把故障伪装成空图。curated 文件与静态只读 Neo4j 不改写；研究问答仍走 `QA_DYNAMIC_GRAPH_*` 的独立只读接入。

运维侧另有只读脱敏工具：`dynamic_graph_export.py`/`scripts/export_dynamic_graph_audit.py` 导出任务、证据、审核、目录修订和合并等审计元数据，显式排除原文、抽取快照、outbox payload 与模型响应；`scripts/benchmark_dynamic_graph_query.py` 只在显式授权的本机隔离双库测量 1/2 跳查询延迟。两者都不替代 `pg_dump`、Neo4j 备份或生产性能验收。

## 证据卡读取器：单股分析共享读取边界（2026-12-15）

单股确定性分析共用的证据卡读取能力收进 `aika/evidence_card.py`：来源类别常量 `SOURCE_COMPANY`/`SOURCE_THIRD_PARTY`、`source_class`（原 `ai_business.classify_source`，优先级链与回退顺序不变）、卡片字段/正文/来源/引用读取（`card_field`、`card_text`、`source_text`、`citation`）、引用排序与有序去重（`citation_order`、`sorted_citations`），以及冻结的 `ResearchScope` 与公司归属函数（`company_names`、`belongs_to`、`scope_cards`）。`ai_business` 与七个分析模块（`financial_analysis`、`industry_analysis`、`market_analysis`、`growth_analysis`、`valuation_analysis`、`judgment_analysis`、`investment_framework`）全部改为消费该模块，不再从 `ai_business` 或其它分析模块借用读卡私有名，也不保留旧私有名的兼容再导出；`ai_business` 继续只拥有 AI 关联分析业务函数。四个模块重复的引用排序实现收为 `sorted_citations`；七个带该参数的 `analyze_*` 删除无人传入的 `aliases` 参数（`analyze_market` 原本不接收该参数），公司别名仍由公司目录在读取器内部发现。`ResearchScope` 承载公司名、公司全称与股票代码；公司目录查询失败时 `company_names` 保持仅用公司名与全称的回退行为。读卡文本原语（句子、分句、否定判断、清理及年份/数字正则）在卡 01 仍留在 `ai_business`，由卡 02 迁入同一模块；期间、单位、行情日期与指标类跨模块私有引用按规格留给后续候选。行为保真由 `tests/test_evidence_card.py`（来源分类优先级与回退、正文回退、归属与范围过滤、有序引用、目录别名与回退）与 `tests/test_investment_fidelity.py`（固定合成语料下八个小节的渲染正文与排序后 JSON 结果，期望存于 `tests/fixtures/investment_fidelity.json`）钉住；会话入口与既有分析测试保持不变（仅 `test_ai_business.py` 的来源分类 import 与改名）。未改 `schema`/runner/codec/计划与审计规则闭包，未顺手修已知期间可比性与同句科目绑定缺陷；真实数据源与真实模型不在本批验证范围。

## 证据卡读取器批次（卡 02：读卡文本原语，2026-12-15）

读卡文本原语归位：`sentences`、`clauses`、`clause_negated`、`clean_clause` 以及清理依赖的 `YEAR_TOKEN`、`NUMBER_TOKEN`、`BARE_NUMBER` 从 `ai_business` 迁入 `aika/evidence_card.py`，切分、否定判断与清理规则及输出逐字不变；`ai_business` 删除原私有实现与常量、不保留兼容再导出，仅保留内部否定前缀判断 `_negated_before` 与期间解析用 `PERIOD_YEAR`。`ai_business`、`growth_analysis`、`valuation_analysis`、`judgment_analysis` 改为从读取器导入这些原语（`growth_analysis` 仍从 `ai_business` 导入公开业务词表 `RISK_TERMS`）；`market_analysis` 自有的按字符区间切分行情句的 `_sentences` 与本次读卡原语无关，未动。迁移后 `ai_business` 已无跨模块私有引用；分析模块间剩余 10 处私有引用均为期间、单位、行情日期与指标类（`growth_analysis`→`industry_analysis` 2、`industry_analysis`→`financial_analysis` 1、`judgment_analysis`→`growth_analysis` 1、`valuation_analysis`→`financial_analysis` 3、`valuation_analysis`→`market_analysis` 3），按规格留给候选 03/04。行为保真继续由 `tests/test_investment_fidelity.py`（固定合成语料下八个小节的渲染正文与排序后 JSON 结果）钉住；`tests/test_evidence_card.py` 追加四种文本原语的行为用例。未改 `schema`/runner/codec/计划与审计规则闭包、未改 D-062～D-070 决策文本，未顺手修已知期间可比性与同句科目绑定等缺陷；真实数据源、真实模型与浏览器不在本卡验证范围。

## 研究回答小节组合（2026-12-15）

单股研究最终回答的“模型草稿 + 八个有序确定性小节”协议收进 `aika/section_composition.py`（D-071），与证据卡读取器（D-070）相互独立：组合模块不读证据卡、不调用 `analyze_*`、不持有 heading 字面量，只消费调用方传入的八节分析结果。它用内部有序小节表固定 `ai_business` → `market` → `industry` → `financial` → `growth` → `valuation` → `judgment` → `framework` 的顺序；`compose_research_answer(answer, analyses)` 逐字复刻既有交错顺序——前四节逐节 `strip_*_claims` 后立即追加，后四节先全部 strip、完成后再按序统一追加，保留后续 strip 压掉前四节内部空行以及后四节边界措辞的现状；缺键或值为 `None` 的整节跳过（不 strip、不追加、不计数），返回回答与各节 `model_claims_removed` 计数。`ensure_research_sections(answer, analyses)` 只用于核验失败重建后的兜底：按同一小节表，以各节 `render_*` 首行作为 heading，按“heading 是否为当前回答的子串”跳过已存在小节、按序补追加缺失小节，不 strip、不重复、render 为空则跳过。

`_verify_answer_node` 仍按原顺序、原参数调用八个 `analyze_*`（不导入或调用 `append_*_section` 与 `strip_*_claims`），随后构造八键 `analyses` mapping，正常路径调用一次 `compose_research_answer`；核验失败重建后调用一次 `ensure_research_sections`；无研究范围分支不调用组合函数。诊断手工投影的键、顺序、结构与取值来源不变，只把八节 `model_claims_removed` 改为从组合返回的计数 mapping 读取；资料缺口、覆盖限制、核验、发布与 trace 均未改。八个 section module 删除 `append_*_section` 且不保留兼容再导出；原 7 个公开 `SECTION_TITLE` 与 `ai_business` 内联 heading 收为各模块私有 `_HEADING`（`render_*` 首行不变，七个 `section_title` 值逐字不变，`ai_business` 结果仍无 `section_title`），组合与 runner 不再出现任何 heading 字面量；`analyze_*`、`render_*`、`strip_*_claims` 保留且行为不变。

保真证据：`tests/fixtures/investment_fidelity.json` 与既有会话入口断言未改；`tests/fixtures/section_composition.json` 由改动前既有 `render_*`/`strip_*_claims`/`append_*_section` 按 runner 原交错顺序与兜底检查捕获；`tests/test_section_composition.py` 覆盖精确顺序/逐字回答/计数、边界措辞保留、缺键与 `None` 跳过、空/仅空白/尾随空白草稿、草稿含同名 heading 仍无条件追加、兜底补追加顺序与不 strip，并追加“八个 section module 不再导出 append/heading”与一条会话级核验失败重建回归（受控模型返回未被任何 strip 清理的不可核验数值，触发重建后由 `ensure_research_sections` 补齐八节；该重建回答为引用摘录，按既有发布合同不计已答覆盖格，任务在 publish 被阻断，因此回归在 verify 阶段持久化检查点中断言重建回答八节各一次、顺序正确且旧数值消失）。未改 `schema`/runner/codec/计划与审计规则闭包，未修期间可比性、同句科目绑定、`strip_*_claims` 重复循环、前四节空行与兜底按 heading 子串判断等已知现状；全量 `init.sh test`、`init.sh check` 与浏览器投资子集留待批次收尾统一验证，真实数据源与真实模型不在本批范围。

## 期间与金额词表：披露期间/金额与可比性边界（2026-12-15）

单股确定性小节共用的“披露期间”“披露金额”与“两期能否相比”收进 `aika/period_amount.py`（D-072），与证据卡读取器（D-070）、小节组合（D-071）独立：词表不读证据卡正文/引用/归属（卡片期间与可见性只经 `evidence_card.card_field` 读声明字段）、不持有 heading、不渲染小节、不感知 `result.*` 或诊断。冻结值 `DisclosurePeriod`（年份、规范粒度、展示标签；`kind`、`rank`、`sort_key`）、`DisclosureAmount`（原值文本/数值、单位、币种、量级、基准值、所属期间、合并范围）与 `ComparisonVerdict`（状态+原因码）配合纯函数：`parse_period`/`parse_industry_period`/`card_period`/`registered_period`/`period_visible`/`period_sort_key`；`unit_parts`/`unit_label`/`currency_label`/`scope_label`/`scope_near`/`finite_decimal`/`leading_number`；`parse_dates`/`date_label`/`cutoff_date`/`not_after_cutoff`；`financial_comparability`（D-063 跨期资格，按 `period`→`currency`→`scope`→`foreign_currency`→`zero_denominator`→`negative_prior` 短路，期间比较 grain 标签）与 `industry_shared_comparability`（D-064 期间/单位/币种维度，按 `unit`→`currency`→`period` 短路，期间比较 grain 种类）。判定只返回状态与原因码；用户句子、算术/公式、发布机构/统计口径/方向判断、行情与估值排除计数和缺口文案仍在各小节。词表逐字保留既有特殊语义：裸年份与单独 `YYYY年` 不解析、最后显式匹配优先、行业月期间优先并回退、卡片 period 原样优先/来源唯一年份/正文最后年份、注册期间仅纯财年、标题年份不计入可见性、非法日期忽略、空截止日与北京时间换算、24/16 字符合并范围窗口及最早关键字优先。

消费方与迁移：`ai_business` 的卡片期间与年份可见性改用 `card_period`/`period_visible`，删除 `PERIOD_YEAR`、`_period_from_card`、`_period_visible`；`financial_analysis` 改用 `parse_period`/`registered_period`/`unit_parts`/`unit_label`/`currency_label`/`scope_label`/`scope_near`/`finite_decimal`/`financial_comparability`/`period_sort_key`，删除旧 `_period_from_text`、`_card_period`、`PERIOD`、`GRAIN_RANK`、`_unit_parts`、`_unit_label`、`_finite_decimal`、`_scope_near`、`SCOPE_TOKEN`、`CURRENCY_*`/`MAGNITUDE_LABELS`，保留 `_format_number`、`_format_percent`、`_display_value`、`_public_value`、`_select_pair`、`_extract_values`、`_metric_line`、渲染与 `strip_*_claims` 的状态/文案/算术/公式组装（“从 A 增长到 B”的两金额区间守卫保留本地年份标记判断，期间解析本身不再复制）；`industry_analysis` 改用 `parse_industry_period`/`unit_parts`/`finite_decimal`/`leading_number`/`period_sort_key`/`industry_shared_comparability`，删除 `_period`、`_period_rank`、`_unit_family`、`_currency`、`_decimal`、`_leading_number`、`MONTH_PERIOD`、`GRAIN_RANK`/`GRAIN_KIND` 与单位族集合，保留 `period_key` 的 `{year, grain, label}` 形状、发布机构/统计口径（含 `_caliber_text`）、单期/冲突分组与方向文案；`market_analysis` 改用 `parse_dates`/`date_label`/`cutoff_date`/`finite_decimal`/`not_after_cutoff`，删除 `DATE_PATTERNS`、`_dates`、`_parse_date`、`_date_label`、`_cutoff_date`、`_decimal`，保留 `_sentences`、指数配对、排除计数、缺口与渲染；`valuation_analysis` 改用 `unit_parts`/`unit_label`/`finite_decimal`/`parse_dates`/`date_label`/`cutoff_date`/`not_after_cutoff`，删除 `MAGNITUDE_LABELS`，保留 `_format_number`（仍来自金融）、`MARKET_CAP`、行结构、区间与缺口逻辑；`growth_analysis` 的 `_period_rank` 改走 `period_sort_key`，仍从行业导入 `_caliber_text`。上述五个分析模块与 `ai_business`（共六个文件）均删除旧私有实现/常量且不保留兼容再导出。迁移后分析模块间剩余私有 import 恰为 3 处：`_format_number`（valuation→financial，归属候选 05 渲染核验/格式词汇）、`_caliber_text`（growth→industry，归属候选 05）、`_metric`（judgment→growth，归属候选 03）；`judgment_analysis`、`investment_framework`、`evidence_card`、`section_composition`、`numeric_evidence`、`langgraph_runner` 未改。

严格保真与已知债：迁移前在提交 `783b684` 上用旧实现经公开 `analyze_*`/`render_*` 捕获固定合成语料下不可比分支的完整结构化结果与渲染正文，写入 `tests/fixtures/comparability_fidelity.json`，由 `tests/test_comparability_fidelity.py` 逐字断言；覆盖金融期间不同、同年不同季度、币种不同、合并范围不同、外币首期、上期为零、上期为负、多句同期冲突，行业统计单位不同、发布机构不同、期间口径不同、同长度季度、统计口径变化、统计口径未标注、同期冲突、单期，行情同日冲突、缺少日期、截止后排除、单期，估值同日冲突、缺少日期、截止后排除、单期财务输入可复算。既有 `tests/fixtures/investment_fidelity.json`、`tests/fixtures/section_composition.json` 与既有测试断言未改。缺陷①本次不修：金融跨期资格继续按期间标签相等（同年第一季度与第三季度仍判“期间不同”），行业共享维度继续按期间长度（同长度季度可比）；`tests/test_financial_analysis.py` 的兼容回归由实际 `analyze_financials` 输出验证年度/季度/半年度/前三季度公式标签匹配 `numeric_evidence.PERIOD_CHANGE`，且不同年份同季度公式仍被 `period_change` 判支持；`numeric_evidence` 未改，修复留待后续独立工单。缺陷②（同句其他科目金额绑定）本卡未修，由卡 03 交付。未验证真实数据源、真实模型、真实浏览器与全量 `init.sh test`（批次收尾统一执行）。

## 期间与金额词表：缺陷②修复与同句多科目金额绑定（卡 03，2026-12-15）

卡 03 在 `aika/financial_analysis.py` 的金额绑定处实现经用户确认的保守“其他科目”规则，是本批唯一的行为变更：`_extract_values` 收集已跟踪财务指标（营业收入、归母净利润、经营活动产生的现金流量净额）的金额时，若“当前指标标签之后、该金额之前”的文本包含 `OTHER_SUBJECT_KEYWORDS` 所列财务科目关键词（成本、费用、利润、毛利、研发、资产、负债、权益、现金流、应收、应付、存货、股本、分红、市值、订单金额、合同金额、税金），该金额不再绑定到当前指标；词表之外的未识别科目维持原绑定；当前指标名称本身不触发排除（窗口从句内标签结束之后开始，标签自身的“利润”“现金流”等不进入判定）。审查后修复补充限定括注裁定：判定其他科目之前，先从窗口文本中忽略 `（...）`/`(...)` 括注里“不含阿拉伯数字（0-9）且含限定/别名标记”的项，标记集中为唯一常量 `QUALIFIER_PARENTHETICAL_MARKERS`（以下简称、简称、下称、即、扣除、剔除、去除、不含、不包含、含、包括、其中），使 `（以下简称净利润）`、`（以下简称现金流）`、`（扣除股份支付费用后）`、`（不含营业成本）` 等当前指标自身的限定/释义/别名括注不再误伤当前指标金额；`（不含营业成本）` 类限定括注按当前指标自身限定处理，不视为其他科目金额；含数字括注（如 `（其中营业成本为6,000万元）`）与无上述标记的括注不豁免、仍走其他科目判定。同一指标的多期金额（同句多次出现当前指标）、范围表述“从 A 增长到 B”的两金额守卫、已跟踪三指标分隔与多句同期冲突（如两处“2025年度营业收入”）保持原行为。效果：`2025年度营业收入为1亿元，营业成本为6,000万元` 不再报“同一期间存在不同数值”冲突（只有一期时记 `single` 单期缺口），两期营业收入都明确时照常复算增速并写公式，三期间同指标各自明确时取最近两期（2023/2024/2025 的 20% 不再被静默改算成旧期间的 25%），其他科目金额不会被用来生成虚假增速。误报冲突消失带来可接受且已记录的下游变化：原本因冲突而标“证据不足”的中长期判断改由 computed 信号决定方向与信心，周期关系由不可比较变为可比较（由 `tests/test_judgment_analysis.py` 的直接分析断言钉住，`judgment_analysis` 未改）。只改金融小节的金额绑定与限定括注豁免；`_select_pair`、`_compare`、`aika/period_amount.py`、`numeric_evidence`、`D-063` 文本与其它分析模块未改，`tests/fixtures/investment_fidelity.json`、`tests/fixtures/section_composition.json`、`tests/fixtures/comparability_fidelity.json` 的期望与既有测试断言未改并全部通过。

回归与验证：`tests/test_financial_analysis.py` 共新增 47 条缺陷②回归（既有 20 条未改）：首轮 27 条（18 条科目词汇参数化 + 9 条场景与会话入口）加审查后修复 20 条（14 条限定/别名括注标记参数化 + 6 条场景与边界），覆盖其他科目金额不再误报冲突、两期当前指标明确时复算 20%/25% 增速并写公式、单期记单期缺口而非冲突、词表外“其他收益”维持保守绑定（冲突）、同句其他科目（营业成本）的不同期间金额不产生虚假增速、同指标多期与范围表述不变、多句同期冲突仍报冲突、当前指标标签（含“利润”“现金流”）不排除自身金额、无数字限定/别名括注不再误伤当前指标金额（单期净利润简称、两期净利润简称复算、三期间不静默改算旧期间、现金流简称、`（扣除股份支付费用后）`、`（不含营业成本）` 两期与三期间）、含数字括注与无标记无数字括注仍保守排除，以及两条 `submit_stock_turn` 会话入口断言用户可见正文与结构化结果一致。`tests/test_judgment_analysis.py` 新增 1 条直接分析断言：同句营业成本排除后 `revenue=computed 20%`，中长期判断由原本的“证据不足/核心财务证据冲突”改为 `judged/偏多/中`，周期关系可比（`aligned`），把误报冲突修复的下游结果固定下来。TDD：首轮新回归先在旧代码上运行，18 条参数化科目用例全部失败，场景/会话用例 `5 failed, 4 passed`（4 条为既有行为保持用例），实现后 27 条新用例全部通过；审查后修复的 20 条先在修复前 HEAD 上运行 `18 failed, 2 passed`（2 条保守边界用例按预期通过），实现后 20 条全部通过；整文件 `67 passed`，`test_judgment_analysis` `14 passed`。定向 18 个文件 `388 passed`（命令与分文件计数见 `QUALITY.md` 卡 03 记录）；`git diff --check` 与 `bash -n docs/project-tracking/init.sh` 通过。按单卡约定未运行全量 `init.sh test`/`init.sh check` 与浏览器投资子集（批次收尾统一执行）；未验证真实数据源、真实模型与真实浏览器；缺陷①仍保留为后续独立工单。

审查复核补充（`6dc1bfd..9d99de8`，工作树干净）：初轮审查（`327f4e4`..`6dc1bfd`）的 Spec 硬违规（缺陷②规则误伤当前指标自身简称/限定括注）已由 `d4b76ad` 修复；修复后的括注规则在 `_names_other_subject` 判定前调用 `_without_qualifier_parentheticals`，以非递归正则 `_PARENTHETICAL`（`[（(]([^（）()]*)[）)]`）只匹配最内层无嵌套括注——括注内容不含阿拉伯数字 `0-9` 且含 `QUALIFIER_PARENTHETICAL_MARKERS` 之一时剔除，含数字括注与无标记无数字括注保留原文继续按 `OTHER_SUBJECT_KEYWORDS` 判定，未闭合括号不匹配、按原文保守判定；`（不含营业成本）` 类限定括注按当前指标自身限定处理、不视为其他科目金额。复核结论：Standards 轴 0 硬违规、2 条判断项（`DisclosureAmount` 仅测试构造、生产仍传行 dict；`_PARENTHETICAL` 非递归）；Spec 轴 0 硬违规、3 条低风险残余边界观察（均不阻塞）：① 嵌套括注（如 `净利润（以下简称“净利润”（归母口径））`）以及未闭合括号仍可能误删当前指标金额；② 金额写在含数字限定括注内（如 `营业收入（扣除股份支付费用后为1亿元）`）仍保守排除，系“含数字括注不豁免”裁定的字面结果；③ 标记按子串匹配（`即`/`含` 会命中“即使”等复合词，`（其中营业成本）`、`（含营业成本）` 按裁定视为当前指标限定），结果与 `783b684` 基线一致、无虚假增速，作为已接受的保守性让渡记录。未修归属：`DisclosureAmount` 仅测试构造/生产传行 dict 保留为后续技术债，本轮未改 `aika/period_amount.py`；非递归括注正则与上述残余边界记录为已接受现状，嵌套括注/未闭合括号与括注内金额写法如需处理另开后续小改进；缺陷①（同年不同季度、`numeric_evidence` 季度粒度）仍归后续独立工单，`aika/period_amount.py` 继续显式保留金融按期间标签、行业按期间长度，`tests/test_comparability_fidelity.py` 与 `tests/test_financial_analysis.py` 的兼容回归钉住现状。批次全量验证（`init.sh check` `1273 passed, 29 skipped`；`init.sh test` `1703 passed, 58 skipped`；浏览器投资子集与两个时序失败的重跑说明）见 `QUALITY.md` 的“期间与金额词表批次收尾：审查、修复、复核与全量验证”节。

## 单股研究台账：DAG 与诊断投影的唯一边界（D-073，2026-12-15）

单股研究的“冻结研究范围 + 时点合格证据卡 → 八节分析、`result.<section>` 与紧凑诊断”收进独立应用层模块 `aika/research_ledger.py`。`build_research_ledger(scope, cards, *, service_failures=())` 只读 `company`/`full_name`/`stock_code`/`as_of`/`framework` 五个冻结字段（前四者按 `str(scope.get(...) or "")` 归一化，`framework` 原样），`cards` 与 `service_failures` 各冻结为列表一次；按依赖序 `ai_business` → `market` → `industry` → `financial` → `growth` → `valuation` → `judgment` → `framework` 调用八个公开 `analyze_*`，参数与旧 runner 接线逐项一致（`industry` 不传 `segment`，失败列表只传 `analyze_market`）。`ResearchLedger` 冻结值暴露三件事：八键 `analyses`（依赖序，含 `None`，供 `section_composition` 使用）；`result_entries`（按旧 `result` 写入序 `ai_business_association` → `financial_analysis` → `market_analysis` → `industry_analysis` → `growth_analysis` → `valuation_analysis` → `judgment_analysis` → `framework_analysis`，financial 在 market 前，跳过 `None`，值为分析结果原对象）；`diagnostics(claims_removed)`（同序紧凑投影，一份私有投影表，逐键逐默认值复刻旧 runner 的投影，`model_claims_removed` 按小节键取组合计数、缺省 0，每次返回新字典且不改分析结果）。台账不渲染、不组合、不读证据卡正文/归属、不决定资料缺口/覆盖/核验/发布、不感知 runner 状态，不导入 `section_composition`/`evidence_card`/`period_amount`/`numeric_evidence` 或任何分析模块私有名。

`_verify_answer_node` 已改为台账驱动：保留 `retrieval_outcomes`/`retrieval_failures` 计算、`claims_removed` 初始化与 `if scope:` 守卫；`ledger = None`，有研究范围时延迟导入 `build_research_ledger` 与组合器，以 `build_research_ledger(scope, evidence_cards, service_failures=retrieval_failures)` 构建，正常路径 `compose_research_answer(answer, ledger.analyses)` 取得回答与计数；核验失败重建后的兜底改为 `if ledger is not None: answer = ensure_research_sections(answer, ledger.analyses)`；在现有 `diagnostics = result.setdefault("diagnostics", {})` 位置写入 `result.update(ledger.result_entries)` 与 `diagnostics.update(ledger.diagnostics(claims_removed))`。删除八段 `analyze_*` 延迟导入/调用、八个分析局部变量、手工 `analyses` 构造与整段 `result`/`diagnostics` 手工投影；资料缺口、覆盖限制、核验与重建、`session.finalize`、发布、trace、`retrieval_outcomes`、失败缺口写入与其余诊断键的键值/顺序不变；无研究范围分支不构建台账、不调用组合函数，行为不变；`retrieval_failures` 仍在 runner 筛选后传入。`_verify_answer_node` 从 418 行降到 189 行，runner 从 1245 行降到 1016 行；runner 不再导入/调用任何 `analyze_*`，AST 字符串字面量不含八个 result 键与 `model_claims_removed`。

唯一归属与保留接口：八节 DAG 与诊断投影只在台账；`analyze_*`/`render_*`/`strip_*_claims` 继续公开，生产代码只有台账调用 `analyze_*`；各节判定、渲染、heading 与组合规则（D-071）不变；台账不复制组合模块的追加顺序。卡 02 未改分析模块；卡 03 已将 `_metric`（judgment→growth）迁为数据拥有者 `aika/financial_analysis.py` 的公开函数 `metric_entry(analysis, key)`（行为逐字迁自旧 `_metric`：`analysis` 非 mapping 返回 `None`，否则在 `analysis.get("metrics")` 中按 `key` 返回首个匹配指标 mapping，缺失或 `metrics` 缺失返回 `None`），`growth_analysis`（`_financial_stage`）与 `judgment_analysis`（`_financial_signal`/`_financial_conflict`）改为从 `aika.financial_analysis` 导入并调用，`growth_analysis._metric` 删除且不保留兼容再导出，`judgment_analysis` 不再从 `growth_analysis` 导入任何名字；分析结果、渲染正文、诊断、引用顺序、判定与 `analyze_*` 签名均未变。迁移后八节分析模块（`ai_business`、`financial_analysis`、`industry_analysis`、`market_analysis`、`growth_analysis`、`valuation_analysis`、`judgment_analysis`、`investment_framework`）间跨模块私有 import 曾剩 2 处：`_format_number`（valuation→financial）与 `_caliber_text`（growth→industry），均按 D-072 归属候选 05；该 2 处已由 D-074 研究行词表批次收口为零，当前八节分析模块间无跨模块私有 import（见下文“研究行词表：渲染器核验 interface（D-074）”）；台账自身只导入八个公开 `analyze_*` 与标准库。

测试迁移与边界断言：`tests/test_judgment_analysis.py` 的 3 处 5～7 连（`test_confidence_basis_reports_coverage_when_no_counter_evidence_exists`、`test_other_subject_cost_amounts_no_longer_leave_the_long_term_judgment_insufficient`、`test_rendered_judgment_section_is_verifiable_and_publishable`）、`tests/test_growth_analysis.py` 的 3 处 3 连与 `tests/test_investment_fidelity.py` 的 `_sections()` 完整 8 连改为经 `build_research_ledger` 取得分析（fidelity 保留 `AS_OF`、`SERVICE_FAILURES` 与 `resolve_framework("ai-chain-growth", "v1")`；judgment 第 3 个用例保留 `as_of`），断言与既有 fixture 均未改；直接单函数测试、`test_analysis_reads_the_frozen_snapshot_after_registry_changes`、framework/valuation/comparability 的短链与 `test_section_composition.py` 保留。`tests/test_research_ledger.py` 追加 AST 结构断言：runner 不导入/调用八个 `analyze_*`、字符串字面量不含八个 result 键与 `model_claims_removed`；台账导入并调用八个 `analyze_*`、持有八个 result 键与 `model_claims_removed`，且不导入禁用模块或分析模块私有名。仅测试输入变化：judgment 的 `test_confidence_basis...` 与 `test_other_subject_cost...` 原先只传 `ai_business`/`industry`/`financial`/`growth` 给 `analyze_judgment`（`market`/`valuation` 为 `None`），改为台账后收到真实空结果（`market` 无指数且缺口“缺少可核验的大盘指数行情。”，`valuation` 市场输入缺失、区间 `omitted`），判断小节因此新增“缺少可核验的大盘环境区间变化。”与“估值依据不完整，本节不据此给出方向或区间。”缺口及大盘背景句；两条用例的既有断言逐项通过且未修改，属于规格已确认的仅测试输入变化，生产路径不受影响（runner 始终传齐六个前置结果）。

保真与未验证：固定语料基线由改动前代码捕获的 `tests/fixtures/research_ledger.json`（`tests/test_research_ledger.py` 逐键逐值逐序断言）与既有 `investment_fidelity.json`、`section_composition.json`、`comparability_fidelity.json` 及既有会话/核验/发布测试共同钉住；`result`/`diagnostics` 键序与旧 runner 投影逐项一致。卡 03 未改任何分析结果、渲染、诊断、引用顺序或判定，也未改既有 fixture 与测试断言；`tests/test_financial_analysis.py` 新增 `metric_entry` 公开行为测试（命中、缺失 key、无 `metrics`、非 mapping、重复 key 取首个），`tests/test_research_ledger.py` 追加 3 条边界断言：八节分析模块间跨模块私有 import 恰为上述 2 处、`metric_entry` 归 `financial_analysis` 且被 `growth_analysis`/`judgment_analysis` 导入并调用、`judgment_analysis` 不再从 `growth_analysis` 导入任何名字且 `_metric` 在 growth/judgment 均无残留或再导出。缺陷①（同年不同季度、`numeric_evidence` 季度粒度）仍未修；`docs/project-tracking/init.sh` 的定向清单已含 `test_research_ledger.py`（卡 01 登记），卡 02/03 无需再改登记；全量 `init.sh test`/`init.sh check` 与浏览器投资子集留待批次收尾统一执行；未验证真实数据源、真实模型与真实浏览器。

审查观察与未修项（`reviewer-research-ledger`，固定点 `7a4ecc3`、实现 HEAD `853a26f`，只读；Standards 轴 0 硬违规、4 条低风险判断项，Spec 轴 0 硬违规、2 条低风险观察，两轴通过）：结构断言辅助 `_imported_names` 只遍历 `Import`/`ImportFrom`，属性式私有访问与 `from . import` 相对形式可绕过（当前代码无此写法）；`diagnostics()` 返回的 `service_failures` 为浅拷贝，嵌套 dict 与分析结果共享，旧 runner 投影同样浅拷贝，属严格保真保留行为、非回归，现有测试覆盖列表/指标 dict 层；`diagnostics(claims_removed=None)` 默认参数与 `scope = scope or {}` 超出 spec 显式接口（Speculative Generality），当前测试与调用方未依赖；冻结值 `ResearchLedger` 含 `MappingProxyType` 字段，`hash(ledger)` 会抛 `TypeError`，当前无调用方哈希；`_PROJECTIONS` 由 `_RESULT_DEFINITIONS` 再派生，新增小节仍需同改八处 `analyze_*` 调用、`analyses` 字面量与结果/投影表。上述各点与缺陷①（同年不同季度、`numeric_evidence` 季度粒度）均未修：缺陷①留后续独立工单；当时剩余 2 处私有引用 `_format_number`（valuation→financial）与 `_caliber_text`（growth→industry）归候选 05，已由 D-074 研究行词表批次收口为零（见下文“研究行词表：渲染器核验 interface（D-074）”）；本批只记录，不改既定实现。批次全量验证的命令、计数与耗时见 [QUALITY.md](QUALITY.md)“单股研究台账批次收尾：审查与全量验证”。

## 研究行词表：渲染器核验 interface（D-074，2026-12-15）

单股研究八节 `render_*_section` 的“核验能过的行形状”收进独立纯呈现词表 `aika/research_rows.py`（D-074）。模块只导入标准库（`decimal`/`typing`），零 `aika` 导入、不含 `## ` section heading；不读证据卡、不跑分析、不持有 heading/前言/分组、不负责组合/核验/发布、`result`/诊断投影或模型草稿清理。公开接口：`format_number`、`caliber_text`、`citation_tail`、`source_tail`、`attribution`、`cited_item`、`fact_row`、`calculation_row`、`inference_row`、`gap_row`、`note_row`、`period_change_rows`、`valuation_range_row` 与 `RISK_TRIGGER_WORDS`。

五类行与形状：事实行（`fact_row`）、计算/派生行（`calculation_row`）、推断/条件行（`inference_row`）、缺口行（`gap_row`，默认标签“资料缺口”，支持空标签裸缺口与 `趋势缺口`/`区间变化缺口` 自定义标签，不追加句号）、说明/边界行（`note_row`）；引用/来源尾与内联依据项由 `citation_tail`/`source_tail`/`attribution`/`cited_item` 生成（`[E#]` 按传入顺序、来源 strip 后按首次出现去重、引用在前来源在后，去重/排序由调用方负责）。声明式可复算行由 `period_change_rows`（事实首行 + 同行 `公式：…；同期变化/复算变化：方向 百分比。 [E…]` 次行）与 `valuation_range_row`（`区间复算（示例方法，计算）：下界 … × … 倍 → …；上界 …；示例区间不构成目标价。[E…]`）生成，使 `numeric_evidence.period_change`/`valuation_range` 持续识别；行模块不重新实现核验。

作者行守卫：`note_row`/`gap_row`/`calculation_row` 在 label 或内容含 `%`/`％` 或 `RISK_TRIGGER_WORDS`（风险、不确定、波动、违约、不及预期，与 `claims_safe` 风险断言一致）时抛 `ValueError`；`fact_row`/`inference_row`/`cited_item`/`attribution` 不设守卫（事实行与引用型推断/条件行可合法内嵌含百分比或“风险”的证据原文）；缺口行允许既有期间、条数、指标名等数字内容，不禁止所有数字；`反证` 不在触发词内；时间触发词（当前/目前/现在/最新）不设守卫。`period_change_rows` 是唯一允许计算所得百分比的声明式行，`valuation_range_row` 使用“倍”。

格式函数归属：`format_number`（`quantize(Decimal("0.01"), ROUND_HALF_UP)`、千分位、去尾零与小数点、空或 `-` 返回 `"0"`、保留 `Decimal("-0.004") -> "-0"` 边界）与 `caliber_text`（`region`/`definition` 以 `、` 连接、空/缺字段返回 `"未标注"`、不额外 strip）逐字迁自 `financial_analysis._format_number` 与 `industry_analysis._caliber_text`，成为 `research_rows` 的公开纯函数；消费模块为 `financial_analysis`、`valuation_analysis`（`format_number`）与 `industry_analysis`、`growth_analysis`（`caliber_text`）。旧私有名删除且不保留兼容再导出；`financial_analysis` 的私有 `_format_percent` 保留原位。八节分析模块间跨模块私有 import 现为零：`tests/test_research_ledger.py` 的 `REMAINING_PRIVATE_CROSS_IMPORTS` 为空集，并断言 `format_number`/`caliber_text` 归 `research_rows` 且在四个消费模块中导入并调用、旧私有名无残留或再导出、`valuation_analysis` 不再导入 `financial_analysis` 任何名字、`growth_analysis` 不再导入 `industry_analysis` 任何名字。公开跨模块引用保持原样：`growth_analysis` ← `ai_business.RISK_TERMS`、`growth_analysis`/`judgment_analysis` ← `financial_analysis.metric_entry`。

八节接管与保留边界：八节 `render_*_section` 的标题、`##`/`###`、`INTRO` 前言、分组标签、框架规则/情景外壳、空行与排列顺序仍留在小节，`render_*_section(analysis)` 公开签名不变、输出逐字不变；全部证据/结果/推断/缺口/说明型行改由行构造器产出，`[E#]` 引用尾、`（来源：…）` 来源尾与 `公式：`/`区间复算` 声明形状不再由小节手写（`strip_*_claims` 逻辑及其 `\[E` 识别正则原样保留）。`analyze_*`、`strip_*_claims`、组合、runner、台账、核验、发布与 `numeric_evidence` 未动；卡 03 确认未改 `verification.py`、`research_publication.py`、`numeric_evidence.py`、`section_composition.py`、runner、台账、发布逻辑、`schema`/codec/研究计划/审计规则闭包与 Web。结构断言（`tests/test_research_rows.py`）以 AST/源码谓词钉住：八节模块不手写 `（来源：`/`来源：`、未转义 `[E` 引用字面或 `[{…}]` 引用 f-string、`公式：`/`区间复算` 声明形状字面（`strip_*_claims` 中转义的 `\[E` 正则不误伤）；八节均导入并调用行构造器；`aika/research_rows.py` 仅标准库、零 `aika` 导入、无 `## ` heading；行模块持有 `（来源：`/`公式：`/`区间复算` 字面。

局部降级例外（卡 02，用户裁定 A·保真优先）：确定性分析会把证据中抽到的单位、口径或机构名带进缺口与框架条件（如两期渗透率 `12%`/`15％` 或“风险调整后”口径），严格走 `gap_row`/`note_row` 会因作者行守卫抛 `ValueError`。为保持八节正文逐字不变且不改守卫、既有断言与可见文案，`industry_analysis` 与 `investment_framework` 各设模块内私有 `_gap_row`/`_note_row` 包装：默认调用 `gap_row`/`note_row`，仅在抛出 `ValueError` 时局部降级为无守卫的 `fact_row`（缺口 `terminator=""`、说明沿用原 `terminator`，label/depth 不变），输出逐字一致；其他小节保持严格守卫。三处回归：`tests/test_industry_analysis.py::test_percent_unit_mismatch_gap_is_kept_verbatim_when_guarded_rows_would_reject_it`、`::test_risk_word_caliber_gap_is_kept_verbatim_when_guarded_rows_would_reject_it`、`tests/test_framework_analysis.py::test_selected_framework_keeps_percent_unit_gap_in_condition_and_gaps`。

测试收敛：8 个手抄兼容测试（6 个 `test_rendered_*_is_verifiable_and_publishable` + ai_business/financial 各 1 个 `test_render_section_and_verification_are_compatible_with_publication_rules`）收成 1 个契约测试 `tests/test_investment_fidelity.py::test_eight_deterministic_sections_are_verifiable_and_publishable`：复用既有 `CARD_SPECS`/`COMPANY`/`_sections()`（一次台账构建八节），以 `QuestionPlan(question="单股研究", answer_type="research_report", companies=[COMPANY])` 逐节断言 `verify_answer_support(section, plan, cards, cards, question=plan.question)["status"] == "pass"`（失败信息带节名与 checks）且 `claims_safe(verification, section)`。删除 7 个旧兼容测试：market/industry/growth/valuation/framework 各 1 个 `test_rendered_*_is_verifiable_and_publishable` 与 ai_business/financial 各 1 个 `test_render_section_and_verification_are_compatible_with_publication_rules`；保留 `tests/test_judgment_analysis.py::test_rendered_judgment_section_is_verifiable_and_publishable`（其语料不含风险证据，覆盖 D-068 的“不用风险字面”约束）；ai_business 原 `{pass, warn}` 断言随旧用例删除，由契约测试统一为 `pass`（实测已 pass）。不属于这 8 个的既有验证用例（如 `test_title_year_only_does_not_break_numeric_verification`、`test_same_quarter_change_is_recomputed_and_publishable`、`test_added_section_does_not_flip_claims_safe_for_missing_metric_or_risk`）未动；除新增契约测试与删除 7 个用例外未改断言行。

保真证据与未修项：卡 01/02 全程保留四份 fidelity fixture（`investment_fidelity.json`、`section_composition.json`、`comparability_fidelity.json`、`research_ledger.json`）与 8 个旧兼容测试，卡 03 才收敛契约；四份 fixture 与既有断言未改并全部通过。八节渲染正文、`result.<section>` 键值/写入顺序、紧凑诊断、`model_claims_removed`、引用顺序与缺口措辞逐字不变；`tests/fixtures/` 无改动。缺陷①（同年不同季度、`numeric_evidence` 季度粒度）仍未修；时间一致性容忍度（`temporal_consistency_check` 在证据来源年份跨 ≥2 年且正文出现“当前/目前/现在/最新”时给 `warn`，使 `claims_safe` 为假）仅记录不修：valuation“当前市盈率”与 framework 未满足条件“当前为”为已知潜在触发点，行模块不为时间词加守卫。未顺手修 `_format_percent` 边界、`DisclosureAmount` 技术债、非递归括注正则、`strip_*_claims` 循环重复、领域切分与兜底 heading 判断等既有债；未混入候选 06。D-062～D-074 既有文本未改（D-074 的卡 02 实现补充保留）。定向 20 文件命令、计数与未验证范围见 [QUALITY.md](QUALITY.md)“研究行词表批次（卡 03：契约测试收敛与文档收尾，2026-12-15）”；批次全量 `init.sh check`/`init.sh test`、隔离 Vite 投资研究浏览器子集与双轴代码审查由 lead 在批次收尾统一执行。

审查观察与未修项（`reviewer-renderer-interface`，固定点 `76a1ca5`、实现 HEAD `71ce25e`，只读；Standards 轴 0 硬违规、7 条判断项，Spec 轴 0 硬违规、4 条低风险观察，两轴通过）：① 最严重：`industry_analysis` 与 `investment_framework` 的 `_gap_row`/`_note_row` 逐字重复，且 `except ValueError` 捕获面宽于文档表述，会接住任意守卫 `ValueError`（如 `framework.name="风险偏好型框架"`、`method_note="方法含不确定边界"` 也会静默降级输出，而非仅证据派生字面）；该局部例外经用户裁定保留，建议后续用专用 `ValueError` 子类或共享 helper 收紧。② `research_rows.RISK_TRIGGER_WORDS` 与 `research_publication.claims_safe` 内联风险词正则重复，测试只钉字面不钉一致性。③ 删除 7 个旧兼容测试后，`tests/test_valuation_analysis.py` 的 `_valuation_card` 成为未调用死 helper。④ 测试局部 `card()` 与既有 helper 重复（industry 有既有 `EvidenceCard` 辅助；framework 无既有辅助可接受；`tests/test_investment_fidelity.py` 契约测试再次构造 `EvidenceCard`）。⑤ renderer 中 `citations=[citation] if citation else []` 与 `sources=...` 约 11/9 处重复，`kind_labels` 在 `investment_framework`/`judgment_analysis` 重复。⑥ 测试辅助冗余/精度：`tests/test_research_ledger.py` 空集重复断言、`tests/test_research_rows.py` 重复覆盖 `-0.004 -> -0`、`_CITATION_FSTRING`/`_ATTRIBUTION_LITERAL` 覆盖有限。⑦ 历史批次“剩余 2 处私有引用归候选 05”的旧表述未加交叉引用，按 QUALITY 规则属历史记录、非现行矛盾。Spec 观察：① `financial_analysis` computed 公式次行引用回退 `refs = citations or _citations([prior, current])`，对“`citations=[]` 且 prior/current 自带 `citation_id`”的手造映射与旧实现不同（公开入口必设 `citations`，固定语料/会话入口不变，已在工单 02/QUALITY 披露）；② 降级包装捕获面偏宽（未来静态文案含触发词会被静默降为 `fact_row`，当前静态文案无触发词），`_note_row` 保留原 `terminator`（现有命中本为 `""`，输出逐字一致）；③ 守卫使非行业/框架小节的手造 analysis 映射（note/gap/calculation 含 `%`/风险词）由正常渲染变为抛 `ValueError`，公开路径触发点仅在行业/框架，属用户裁定固有边界；④ 结构断言盲区（`.format` 式引用、拆分拼接、别名导入可漏检/误报；当前源码无此写法）。上述 7 条判断项与 4 条观察均未修、仅记录；时间一致性容忍度（valuation“当前市盈率”、framework“未满足条件：当前为”）只记录不修；缺陷①、`_format_percent` 边界、`DisclosureAmount`、非递归括注正则、`strip_*_claims` 循环重复、领域切分与兜底 heading 判断等既有债未动。批次全量验证（`init.sh check` `1414 passed, 29 skipped`；`init.sh test` `1844 passed, 58 skipped`；浏览器投资子集 `9 passed, 18 deselected`）的命令、计数与未验证范围见 [QUALITY.md](QUALITY.md)“研究行词表批次收尾：审查与全量验证（2026-12-15）”。

## DTO 可选字段自声明：旧检查点兼容声明的住址（D-075，2026-12-15）

旧检查点兼容（D-062）要求旧图检查点缺少 `EvidenceCard.source_type` 时按默认空值解码、且不升 `schema v3`/runner/codec 版本；该声明原以 `cls.__name__ == "EvidenceCard"` 与 `missing == {"source_type"}` 的实例外分支写在通用 codec `decode_result` 中，离 DTO 最远。现由 DTO 自己声明：DTO 类方法 `checkpoint_optional_fields() -> dict[str, Any]` 返回 `{字段名: 旧检查点缺失时的解码默认值}`，本批唯一声明为 `EvidenceCard` 的 `{"source_type": ""}`；`decode_result` 只读取该声明并投影，不再按具体 DTO 名/字段名分支，dataclass 与 BaseModel 共用同一路径。DTO 不 import codec，不新增模块或公开 helper；`result_types()` 的 allowlist 不变（仍列出全部 DTO，closed-types 边界不变）；`EvidenceCard` 的 `source_type: str = ""` 字段定义与 `to_dict()` 空值省略不变，`encode_result` 仍写全字段。

声明校验 fail-closed：方法不可调用、返回值非 mapping/键非字符串、或键指向不存在字段时，每次解码该 DTO 都抛 `ValueError`（即使 payload 齐全）；仅声明字段允许缺失，补齐声明默认值后继续经既有 `validate_type` 与 `_validate_counts`，类型/计数不符仍拒绝；未声明缺失（即使字段有默认值，如 `QuestionPlan.topics`）与未知/多余字段仍拒绝；已存在字段以 payload 为准。`decode_result`/`decode_graph_state` 的接受/拒绝、错误信息与错误边界除声明字段缺失外不变；`validate_type`/计数/allowlist、从 dict 重建卡片的路径（审计、重水化、导入）、`schema v3`/runner v2/codec v1、审计/计划/核验/发布/Web 与 D-062 语义不改；只移声明住址，不修既有缺陷、不混入其他候选。

测试：`tests/test_research_graph_state.py` 增加合成 dataclass/BaseModel（测试内临时覆盖 `result_types()`，生产 allowlist 不变）验证通用机制，旧图检查点嵌套 `EvidenceCard` 缺 `source_type` 解码回归、`EvidenceCard` 其余默认字段缺失仍拒绝、`checkpoint_optional_fields()` 协议断言与“`aika/research_results.py` 无 `source_type` 字面/`decode_result` 不点名 `EvidenceCard`、allowlist 仍含 `EvidenceCard`”结构断言；既有旧 `EvidenceCard` 用例（`tests/test_ai_business.py`）与 codec 严格性/往返测试断言不改；不新增测试文件或 `conftest.py`/`init.sh` 登记。`GLOSSARY.md` 增加“检查点可选字段（checkpoint optional field）”，`docs/research-state.md`、`docs/ARCHITECTURE.md` 与 `docs/QUALITY.md` 同步记录协议、删除旧分支、保真与测试证据；报告与候选见 `/tmp/architecture-review-20261215-055427.html` 的候选 06，D-062～D-074 不重开。

审查观察与未修项（`reviewer-dto-optional-fields`，固定点 `102cdac`、实现 HEAD `47555af`，只读；Standards 轴 0 硬违规、3 条判断项 + 1 条边界观察，Spec 轴 0 硬违规、4 条低风险文档/过程观察，两轴通过）：① 合成 dataclass/BaseModel 的 `pop`/解码/再编码测试形状重复；② `evidence_card_nodes`/`evidence_cards` 两个遍历 helper 并存（用途不同，可接受）；③ `test_codec_has_no_evidence_card_specific_branch` 名称只体现“无 EvidenceCard 特定分支”，未体现同时断言 allowlist 身份与数量；④ 边界：`checkpoint_optional_fields` 若可调用但签名错误（如漏 `@classmethod`），`declaration()` 抛 `TypeError` 而非 `ValueError`（仍 fail-closed，错误类型不统一，spec 未枚举该形态）。Spec 观察：① D-075 原缺“未验证范围”（文档缺口、无行为影响，本次收尾补记）；② 工单 Comments 红/绿记录未给完整命令/env（绿命令与 env 在 QUALITY）；③ D-075、GLOSSARY、`docs/research-state.md`、ARCHITECTURE 在规划固定点 `102cdac` 已定稿，未随实现提交 `42d12af` 改动，故不在固定点 diff 内（内容已核对一致，过程记录观察）；④ 声明默认值的计数校验分支无专门回归（实现/探针已覆盖，spec 只要求类型不符用例）。上述判断项与观察均未修、仅记录；只声明 `EvidenceCard.source_type` 一个字段，未迁移其他 DTO；时间一致性容忍度、缺陷①、`DisclosureAmount`、非递归括注、`strip_*_claims` 重复等既有债未动。批次全量验证（`init.sh check` `1428 passed, 29 skipped`；`init.sh test` `1858 passed, 58 skipped`；浏览器投资子集 `9 passed, 18 deselected`）的命令、计数与未验证范围见 [QUALITY.md](QUALITY.md)“DTO 可选字段自声明批次收尾：审查与全量验证（2026-12-16）”。

## 当前恢复与发布行为

2026-12-11 改进 P11/P12：提交成功并释放全部会话锁后，进程内版本通知唤醒订阅；通知无正文且失败不改变提交结果。订阅先登记再按 cursor 读盘，原子比较版本与等待，独立 1 秒补读和心跳兜底丢通知及同 revision 来源变化。通知和等待回调随连接清理，工作池容量保持。

研究正文带生产上下文的 attempt/generation 同步交给原 sink，阶段完成/发布前尾刷；关闭停止准入后默认以固定 5 秒期限尝试有效缓冲，超限报告未完成，仍等待真实磁盘线程退出再允许重开/释放服务。新 generation 在原子 replacement 中切换并清空当前正文，历史保留；完整成功流式模型输出可通过原请求精确指纹核对后复用，即使恢复使用同步执行，也不重复调用或预占。诊断分层计量，进程强杀后未提交尾部未知；无新持久日志。详见 [恢复合同](research-state.md#p11p12-提交通知与恢复承诺2026-12-11)。

2026-12-09 改进 p7/p8：Store 单次提交可复用锁域内已加载原会话，公开入口仍自行加载；原状态与候选分别完整核验，不缓存 workspace.verify 或来源状态。外部配置回调退回完整加载，文件身份及实际线程约束防止重入覆盖和跨线程使用。

sink/flush 对取消、旧 attempt、读取/完整性、写入/同步和提交不确定分别处理，失败锁存并阻止后续生成提交/发布，缓冲数量按实际观察层记录。会话 replace 后不能确认同步时，同目录 Store 包装器共享进程内隔离状态，回读只作观察；公开捕获仅显示已确认前缀和 interrupted/unknown，不重复模型、事件或预算操作。该诊断不是第二份持久权威，重启仍走原本地扫描/显式恢复政策；没有改为后台 fsync 或实施后续 SSE 线程化。验收数字及离线边界见本轮报告与 [质量说明](QUALITY.md)。

2026-12-09 改进 p4/p5：`research_selection` 将公司/风险/比较/研发补选统一为基于
requested_cells/supports_cell 的确定性选证，保护已有唯一支持并限制组合搜索；
`qa_generation` 与 `research_context` 共用完整请求装配，卡数及实际序列化请求计数双重有界，
只复用已有且重新核验支持的摘要。summarize 检查点冻结材料、日期及传输摘要，实际调用前
重读来源、重计数；预算导致空选证时先保存审计再停止，不能说研究库没有证据。

`research_publication` 分离最终选证、合格实际上下文、答案覆盖及事实核验。finalize、publish、
ResearchState 与 Store 提交共同使用版本化发布合同；允许研究项全部 completed、报告因
真实最终 gap 而 partial，禁止无 gap/坏依赖/无安全实质回答的发布。合同沿用 note 和正式依赖，
不新增顶层状态或 HTTP 路由。新任务冻结 final_selection_version=1、publication_contract_version=1
及既有 selection_audit_version=1；旧 p3 任务缺新标记时在领取 attempt 前拒绝续跑，读取/导出
保持，不改历史指纹。精确边界见[选证与发布合同](research-selection-audit.md#p4-最终选证与-p5-发布合同2026-12-09)。

默认会话 LangGraph 已具备 schema v3 / runner v2 / codec v1 的工作区、应用层检查点、逐路 receipt、持久预算、显式恢复 worker/API 和 Web 计划/成果入口。会话 JSON 是唯一进度权威，成果对象先写后引用；重启扫描只标记 interrupted，GET/SSE 重放不执行。恢复仅接续已提交阶段和查询成果，旧 attempt 迟到回写仍被拒绝；旧格式只读/导出，不能猜测执行位置。

`QA_RESEARCH_RESUME_ENABLED` 默认 false，作为部署准入策略独立于任务配置指纹；环境配置经受控关闭/重启生效。新恢复在客户端初始化和领取 attempt 前均检查开关，拒绝返回 503/resume_disabled，不写成研究失败；错误响应不附带需在线来源检查的快照。已受理请求幂等返回，completed 不执行研究并返回已有最终成果；新请求ID可追加请求审计，不改变研究状态、预算或报告。公开 recovery 和快照 can_resume 表示当前准入，原失败诊断和历史事件保留。开关不影响新工作区创建和已有成果的来源核验、脱敏、读取与导出。

`CONVERSATION_DATA_DIR` 可隔离会话/工作区，默认仍为 data/conversations；单目录仅允许单后端进程写入。关闭流程先停止准入、保存 interrupted 并等待受管执行退出，最后释放服务；再以关闭配置启动。回退前完整备份会话目录，新格式隔离供兼容版本读取，旧执行器使用独立目录，不覆盖新增用户数据。

[P12 工具与回滚交接](../plan/archive/p0/p12真实验收与回滚交接.md)提供本地冻结、离线演练和单独授权后的真实验收进程。真实进程只读专用数据库，验证冻结三公司检索块及数据库快照，物理调用预占日志跨重启保留。[真实结果](../plan/archive/p0/p12真实集成验收结果.md)已覆盖实际浏览器→API→LangGraph→专用PostgreSQL/模型的两处中断恢复及服务故障；首轮报告warn/partial。[后续补验](../plan/archive/p0/p12最终报告后追问补验.md)已完成父报告后的成果追问、同任务真实语义共享原文去重后发布及显式恢复；本次约定P0核心行为闭环已验收，研究质量仍warn/partial。验收工具prepare冻结另授累计额度并接续原账本（默认48/24，本次60/24、实际54/3），真实启动不能覆盖；不改变生产调度、HTTP或状态格式。动态资料完整写入生命周期、Neo4j、生产部署未验收。

真实验收修正将静态原文的时期、发布/下载时间及PDF版本从登记清单按report/chunk身份绑定，未知或冲突保持未知。补检在持久预占前按原预算选择波次，优先完全缺证公司；综合摘要保留已接受的公司代表原文。模型上下文使用无损JSON序列化及当前请求重复字段的位置投影，来源检查与最终请求硬计数保留，原对象不改写。

## 会话模式、短期记忆与同会话成果读取（2026-12-13）

Web 输入区显式提交 `research_enabled`，新客户端默认关闭并保存本机选择；这是逐轮研究准入开关，与部署 `QA_MODE`、思考模式和回答篇幅分开。关闭时 `api_deps.get_qa_engine` 不构造研究引擎，`ConversationTaskRuntime.submit` 同步保存普通问答，不创建研究状态或 worker；普通响应/SSE 用 `source_checks=False` 隐藏未经在线核验的历史动态成果，数据库、模型和检索调用为零。查看既有研究的独立 GET 仍沿用来源核验。

`session_memory.py` 在提交时从用户原消息构建版本化派生记忆；原消息和成果工作区仍是权威。相同源摘要与有效缓存直接复用提取字段；新增/变化的消息重新提取，不调用模型。公司别名按原消息顺序解析，年份/单位/纠正保留原文定位，假设性冲突留作歧义；只有完整研究且核验通过才关闭整题。长助手正文只保留成果 ID、哈希、状态和原核验标记。当前消息也先纳入记忆，再冻结输入；恢复只检查被覆盖原消息，不吸收后续消息。损坏缓存由原记录重建，损坏冻结输入拒绝续跑。

`session_artifacts.py` 从现有报告对象重建同会话章节定位，目录不另存报告正文；节保留标题、时期、单位和整张表格。首期关键词/元数据搜索，不新增 embedding。新任务冻结候选 ID/哈希，规划阶段由受原调用账本约束的模型选择受控章节；搜索、读取经持久操作输出复用，规范序列化保证恢复身份一致。每次读核验会话、manifest、哈希及完整来源依赖。单次4096、累计8192 token、4轮读循环写入冻结配置；重复节在成功receipt之前拒绝，轮数/额度结束有明确诊断。旧结论带原任务引用范围，只有所读节实际引用的原始证据重新进入现有审核/选证路径，最终本轮E编号独立分配。`import_provenance.artifact_mapping` 是多父完整血缘权威；manifest的单个`origin_*`只代表一个稳定来源，同内容来源依赖冲突拒绝覆盖。

`ContextBudget`/`ModelTokenCounter` 继续在每次物理请求前检查完整装配并持久预占。有效条件以固定来源原文加入所有请求，最终选证预检与实际调用使用相同装配；不能靠删关键历史满足额度。真实模型客户端必须显式配置窗口。`QA_SESSION_MEMORY_HIGH_TOKENS`/`LOW_TOKENS` 可配置高低水位，仅越高水位才移除无关已回答原文；默认二者都取有效硬输入上限，未把80%/60%固化为产品参数，也未加入摘要模型调用。关键材料过大明确拒绝，保持现有length/半稿/unknown预算规则。

新任务冻结 `answer_style_version=1`、`session_context_version=1` 和模式/读取额度/水位，旧任务缺策略版本只能读取与导出，不能套新版提示续跑。新同步和流式生成共用按问题组织的提示策略；引用、覆盖核验和发布合同继续生效。新增行为的离线/浏览器验收见 [实施记录](../plan/archive/session-memory-and-answer-style/实施记录.md)，真实模型/embedding质量验收未在本轮运行。

## 实现演进与阶段边界

以下按 P2～P10 记录各阶段完成当时的边界；其中“尚未提供”“后置”等描述仅指该阶段，以前述当前行为为准。

2026-12-02 新增 [P2 共同研究状态](research-state.md)：会话 turn 可选 research，通过严格版本化模型表达计划、成果索引、执行分支及累计预算。新格式提交校验 attempt/revision，重启扫描只置 interrupted，显式恢复方法目前只转换状态；不兼容状态只读。正常消息路径尚未自动创建 research，旧任务仍按原失败/重新提交规则；尚无可重建的图执行检查点、恢复 worker 或 HTTP resume 接口。独立研究 JSONL 不是该状态的权威存储。

真实角色事件对应实际执行，先保存再发送；重启遗留任务不自动重放。旧执行器及固定 workflow 已从普通入口退役，外部退役选择明确报错；历史复现使用冻结版本和隔离目录。`graphrag.py`、历史数据准备脚本及旧评测路径是否应退役尚未完成逐一调用审计，不应删除。实验评估、离线 smoke 和线上真实服务是不同验证层；证据质量与人工复核限制见 `QUALITY.md` 和量化评估指南。

2026-12-02 P3 已增加 `research_workspace` 的不可变哈希对象与 `research_checkpoint` 的编码/增量校验。会话 JSON 仍是唯一进度权威，对象先落盘、同锁 CAS 合并状态/账本/事件，再原子替换会话；文件字节完整性纳入恢复只读判断。工作区随会话长期保留，显式删除先标记再清理，失败可见且需显式重试。阶段 DTO、运行器接入及恢复 worker/API 仍未实现；详见 [状态与存储合同](research-state.md#p3成果字节与原子检查点2026-12-02)。

2026-12-02 P4 已在默认 LangGraph 接入 ResearchPlanSession：交付计划关联真实 assignment，逐公司/时期/维度 review 产生有界定向补检，最终结果诊断含计划与完成项/总项/缺口。比较支持有可用依赖成果的 partial，最终选证缺口继续可见；原始表格数值核验补齐缺值年份错列保护。普通会话仍为旧格式，运行期计划快照不是恢复权威；P3 存储适配已提供，完整阶段与 worker 接入仍待 P7。详见 [持续研究计划](research-plan.md)。

2026-12-03 P5 已接入默认 LangGraph 普通研究会话：任务级 `TaskResearchRuntime` 通过显式参数贯通 QAEngine/QAAgent/runner，复用原子提交保存计划、证据、笔记、缺口、草稿和报告。阶段与查询成果先提交再发布完成事件，模型调用先预占后结算；共享 engine 不保存任务可变状态。scope 在首次计划提交时绑定，之后冻结；事件不充当恢复 DTO。

证据原文对象、来源索引和只追加引用注册表共同保存；模型摘要和图推理结果只作未核笔记，不能伪装原文。生成与核验使用同一任务映射，核验按 UID 重读原文。模型入口按计划项和依赖装配上下文，检查包括系统提示的最终消息，保留输出/协议/安全余量；没有匹配 tokenizer 时明确 estimated，超限只做确定性缩减或保留受阻原因。动态来源在读取、输入、事件及导出校验，来源删除阻止派生缓存继续使用；来源更新保留旧版本并标注过期。

同会话消息可显式选择父任务成果，复制必要依赖到新的任务工作区，记录原引用与本地映射并重新核验。P5 不提供图恢复 worker、跨会话记忆或成果选择界面；中断任务只能查看和选择已有成果另建任务。`QA_RESEARCH_WORKSPACE_ENABLED=false` 停止新工作区创建，保留兼容读取和导出。真实 API/模型/PostgreSQL 两轮验收采用单公司、RAG 检索配置，核验保留数值告警；三公司机制由离线冻结夹具覆盖，完整浏览器多检索器贯通仍待后续。


2026-12-03 P6 增加任务级持久化操作适配器：模型请求前原子预占，跨 attempt 操作键去重；累计预算和答案预留来自冻结账本。每路查询独立保存 typed DTO/receipt 与来源依赖，完整草稿可复用，半草稿使用新 generation_id；任务终态保证单一当前报告。管理分支独立记录已授权操作，恢复核对只读、不再次新增或重处理。schema v1 只读保留，v2 执行适配器可重建；完整图 DTO、worker/API 继续仍未实现。详见 [状态合同](research-state.md#p6持久化预算与操作去重2026-12-03)。


2026-12-03 P7 已在应用层提供内部同步图接续。新任务 schema v3/runner v2，创建前冻结初始 DTO；沿用 StateGraph，从受校验 next_node 进入原节点，verify_answer 后经本地 publish 结束。不引入 LangGraph saver 或第二权威存储。严格 codec 只支持显式数据类型；带来源/大体积图字段写私有不可变对象，以 manifest 与哈希引用，不进入公开成果读取/选择。运行依赖、锁、客户端、回调、线程与绝对计时不落盘，恢复重新构造。

节点内计划与导入 provenance 暂存，成果/DTO 落盘后同锁提交计划增量、检查点及完成事件；预算和逐路 receipt 保持独立原子账本。恢复预过滤成功查询，不创建其查询 worker 或虚构执行事件；调用计数与固定引用不重置。内部 execute_research_checkpoint 是同步执行，不增加 HTTP、后台恢复 worker 或 Web 按钮。来源删除/版本失效经专用转换保留原对象/预算/receipt/E 注册表、撤销受影响完成状态；默认以有效证据生成缺口报告，不自动补检；证据不足保存缺口并 blocked。服务不可用不认定删除。旧 schema v1/v2 只读，不自动转换；未知配置/版本/坏引用拒绝恢复。


2026-12-04 P8 增加服务恢复生命周期：lifespan 先关闭执行准入、只扫描本地会话和图 DTO，再开放准入；QAEngine 延迟到请求时构造。扫描逐任务隔离损坏，正常遗留 attempt 关闭为 interrupted，未结算操作置 unknown；损坏原记录保持只读，恢复投影提供 effective_status/stored_status，会话列表返回 recovery_diagnostics。正常研究结果、预算和最后已提交节点不会因启动重新执行。

最小 POST /api/conversations/{cid}/tasks/{tid}/resume 在去重后进行只读在线预检，以 runtime 准入锁→会话锁校验原基线、同会话活动任务和恢复资格，先原子领取 attempt/事件再启动唯一受管 worker。turn.resume_operations 只追加保存请求参数、原 attempt 关联和预检/启动失败；ResearchState.resume_requests 仍记录实际新建的执行批次，二者均在同一会话 JSON 内，不新增进度权威。请求重放不重新构造引擎；completed 只可新增请求审计，不改研究状态、检查点或报告。

ExecutionLifecycle 纳管会话线程、图流式线程、查询池、恢复预检和资料处理线程。关闭先拒绝新执行、停止后续调用并同步保存 interrupted，再等待在途执行和资料处理退出，最后释放资料服务/引擎。恢复来源查询只读检索存储，不触发 KnowledgeBase.recover 的管理写入。强制杀进程仍由下次启动扫描，不承诺恢复未收到的外部响应。完整 P9 事件/成果读取协议、P10 Web 继续与真实外部服务验收仍待后续。


2026-12-04 P9/P10 增加统一公开研究协议与 Web 工作区。`research_protocol` 投影安全快照、manifest 与增量事件；存储原子提交同步追加 research_state/plan_updated/workspace_updated，跨 attempt 的 seq 不重置。GET 只读订阅/快照/成果，POST resume 沿用 P8 领取机制并返回公开 snapshot。来源检查与知识库恢复解耦，按成果依赖闭包过滤，不因历史失效来源禁用独立成果。同步消息、SSE 和导出共用投影；公开 DTO 不暴露图分片、操作输出或客户端配置。

Web 由 `researchEvents` reducer 处理 task+seq 去重、revision 缺口、generation_id 与旧快照防护；先快照后订阅，订阅持续到 final。消息显示摘要/继续入口，现有 Inspector 的“投研”页展示计划与按需成果，选择成果附到输入框并另建任务。角色协作继续只呈现真实执行，不能替代计划进度。协议与验证边界见 [状态合同](research-state.md#p9p10公开协议与-web-工作区2026-12-04)。

## p7～p10 配置与兼容边界（2026-12-06）

- schema v3 / runner v2 / codec v1 与 DTO wire tags 保持；新任务冻结 mode、graph_backend、data_version。CSV 身份由 entities/relations 内容计算；公开构造器直接注入客户端时，必须显式提供稳定 data_version 才能恢复，默认空身份不能恢复。Neo4j 缺数据版本时也只允许读取/导出和新研究。
- p6→p7 的等价检查点已在隔离副本继续；p9/p10 后缺少必要模式/后端/数据身份的旧检查点拒绝继续。旧状态不补字段、不重写指纹；兼容代码可在关闭恢复时读取/导出完整目录副本。
- 检索统一记录 success/empty/capability_disabled/timeout/service_unavailable；真实后端进入工具参数、协调器诊断与结果缺口。运行中局部检索失败可保留其他有效证据形成 partial；正式研究缺少必需服务在准入时阻断。公开 GraphRAG 工具与中央协调器使用相同脱敏错误边界。
- `/api/status` 的 runtime 区分 disabled/not_checked/ready/unavailable，不声称模型已在线探测。图谱统计明确标记 graph_source，Neo4j-only 不依赖 CSV 统计；图谱浏览接口仍是显式 CSV 视图，不作为 Neo4j 研究检索结果。
- 本次不包含 p11 的生成/流式失败策略改写，也不包含真实服务验收。

## p11 生成失败策略（2026-12-06）

正式研究的同步与流式生成共用 generation_policy 失败入口，GenerationFailure 携带脱敏真实错误及已检索证据。只有显式 demo 使用专业回答模板；无证据、指标缺口及核验失败后的证据摘录/收缩结论仍是业务行为。生成失败不执行最终核验或发布；半流保存 incomplete draft 和已提交增量，未知消费不退还。新请求仅由显式继续经原操作身份、预算预占及重试上限执行，不在断流后补调同步。缺流式能力可在请求前选择同步传输。

预算代理下 OpenAI 客户端每次只允许一个物理请求，流式 stop/[DONE] 才确认完整，EOF/length/content_filter 不完整。schema v3/runner v2/codec v1 保持，generation_failed 是新增公开失败原因；旧版恢复历史枚举不保证读取新原因，回滚须隔离副本并保留兼容版本读取/导出。独立 JSONL 任务保存失败证据及诊断，不新增继续能力。

## p12 QA 能力归属（2026-12-06）

QAEngine 保留构造、服务就绪、关闭和公开问答入口；qa_context 管历史压缩与追问，qa_retrieval 管 HYDE、查询和所选后端适配，qa_generation 管提示构建与同步/流式生成，qa_answer_graph 管答案子图和证据关系转换。能力函数显式接收配置、任务模型代理和检索客户端，不接收整个引擎、不缓存客户端，不反向导入 QAEngine 或编排入口。内部消费者通过非私有能力方法或所属模块调用；旧私有方法及旧辅助函数路径保留兼容转发/重导出，只有一份实现。

LangGraph 仍拥有流程与角色编排；研究运行时仍拥有预算、操作身份、状态提交和恢复。p11失败策略及所有提示/检索算法保持。HydeQuery 唯一定义移至 qa_retrieval，旧路径重导出相同类型，codec继续按原类型名编解码，不改schema/runner/codec或历史对象。新增基线记录纳入四个模块的源码摘要，历史哈希清单不改写。独立研究任务仍通过公共问答入口执行，不直接绕入能力模块。


## p13 API 路由归属（2026-12-06）

HTTP 层按领域拆分：`aika/api.py` 只负责应用装配（lifespan、create_app、异常处理、聚合 router 与兼容重导出）；会话/研究、知识库、图谱、独立任务、开发评测及研究 claim 路由分别在 `aika/api_routes/` 的 conversations/knowledge/graph/agent_tasks/evaluation/research/system 模块。公共依赖、客户端工厂、初始化注册表和错误映射集中在 `aika/api_deps.py`，公开投影（来源脱敏与 Agent 导出 Markdown）在 `aika/api_projection.py`，SSE 序列化/订阅在 `aika/api_streaming.py`，聊天式资料管理命令在 `aika/api_knowledge.py`。

路由模块只依赖上述共享模块、不互相导入；`api_deps` 是客户端缓存的唯一所有者，保持懒初始化。lifespan 仍由 `api.py` 拥有并保持原释放顺序（runtime.shutdown → 知识库 shutdown → 引擎 close → 来源检索 store close，并清理对应 lru_cache）；测试与验收脚本以 `api_deps`/`api_projection`/`api_streaming` 为规范补丁点。`aika.api` 保留 app/router/依赖/请求模型/处理函数的兼容重导出，HTTP 路径、方法、请求模型、状态码、错误映射、脱敏和 SSE 语义不变。


## p14 任务执行与成果构建归属（2026-12-06）

成果构建的确定性实现位于 `aika/research_outputs.py`，为 Web QA、LangGraph runner 支持代码和 Core/CSV 后端共用的唯一入口；它只从已选证据生成 report/table/checklist/gaps/coverage，不执行任务、不写持久状态、不声称会话恢复。任务执行仍由 `aika/agents/research_agent.py` 的 ResearchAgent 负责，独立任务继续使用自己的 JSONL 任务存储，不复用会话检查点或恢复资格。`aika/research_agent.py` 仅保留薄兼容重导出，供外部旧导入路径过渡，不是第二实现。

`aika.report` 仍是 report spec 与渲染的共享入口；Core CSV 后端复用 `build_research_outputs`，SQLite 后端按其自身证据结构直接使用 report spec。MCP/Core 导入边界保持轻量：不因成果构建导入 Web API、QAEngine、PostgreSQL 检索或模型客户端；该边界由子进程导入测试锁定。


## p15 Web 会话与订阅控制器（2026-12-06）

前端研究状态集中到 `web/src/hooks/useResearchWorkspace.ts`：会话列表/加载/切换、任务事件订阅、显式继续、成果选择、追问提交、`request_id` 与恢复请求身份均由该 hook 持有；`App.tsx` 只保留展示与页面编排状态。事件合并仍只由 `researchEvents.ts` 完成，`researchEvents` reducer 的 revision/last_seq/generation 防护不随组件搬迁改变。刷新/切换只读取，订阅在任务 `final` 或会话切换时取消，迟到响应按 navigation epoch 与当前会话 ID 丢弃。


## p16 前端展示与样式归属（2026-12-06）

`App.tsx` 只负责页面组合、路由级视图、Claim 修正状态和懒加载入口；展示组件位于 `web/src/components/`：Sidebar、ChatView、DetailDrawer、ResearchOutputs、VerificationPanel、EvidenceCards、OverviewView、GraphCanvas、GeometricBackdrop。跨区域格式化在 `markdown.tsx`、`conversationDisplay.ts`、`labels.ts`，`View`/`DetailTab` 等公共类型在 `types.ts`。既有 ResearchWorkspace、RoleWorkspace、Inspector 继续独立维护。

`styles.css` 作为有序聚合入口导入 `styles/base|sidebar|layout|chat|detail|graph|overview|toast|responsive|knowledge|roles|research|history.css`；规则按原文件顺序迁移，拼接字节校验一致，未复制或改变级联顺序。`GraphExplorer` 及其独立样式仍按原有懒加载方式工作，未引入新的 UI、状态或图谱库。


## p19 开发脚本与安装边界（2026-12-06）

`scripts/README.md` 是开发工具的入口索引：数据准备/索引、评测诊断、证据审校/成果、验收支持分别列出脚本与授权边界；脚本仍为显式工具，不被服务启动、`init.sh` 或 pytest 自动执行，`scripts/migrate_postgres.py` 提供不触发迁移的 `--help`。安装分为轻量 MCP/CLI（`jinja2`/`mcp`/`pydantic` + SQLite/CSV）、完整 Web（`[full]`）、开发（`uv sync --frozen --all-extras --dev`）与可选 PDF（`[pdf]`）；`[project.optional-dependencies].dev` 与 `[dependency-groups].dev` 是同一套 pip/uv 兼容入口，由打包测试校验同步。控制台入口保持 `aika = aika.aika_cli:main`。


## 重构收尾（2026-12-06）

p1～p19 的结构重构完成：调用边界与测试支持、运行器/生成/恢复策略、QAEngine 能力模块、API 领域路由与依赖、研究任务与成果构建、前端控制器与展示组件、测试风险分类、smoke/check/CI、脚本与安装边界均已有明确归属。p20 完成离线跨模块、浏览器假服务、备份恢复与独立风险审查；真实模型/embedding/PostgreSQL/Neo4j/部署链路未获授权，保持待验证。已知 S1（持久预留与非 OpenAICompatibleClient 代理的重试边界）和 S2（来源全部失效后的恢复投影）为后续核心行为修复项，不在本轮结构搬迁中修改。

## 改进执行 p9/p10：SSE 读调度与快照（2026-12-09）

`api_streaming` 将订阅前置读取、capture、来源投影与 JSON 编码提交给独立 `sse_workers`；默认 2 线程/4 排队项/8 连接，每连接一个在途 capture，1 秒心跳/100ms 补读/30 秒等待。过载建连返回 503/Retry-After；断开注销等待，已运行线程继续占槽直到退出。响应层在发送失败/取消时 finally 清理，工作池关闭与提交原子协调，真正排空后才关闭来源服务。参数独立于研究配置指纹。

Store 在原会话锁内取得独立 JSON 和执行健康/未知提交前缀，再于锁外恢复视图和核验对象。公开投影不回读最新任务进度，来源仍实时查询。普通 SSE 按 cursor 仅投影新增事件；来源状态变化、隐藏状态的新提交和终态保留完整安全快照，原 seq/revision/attempt/generation 与 final 协议保持。工作线程及连接来源摘要不构成内存进度权威；通知、MVCC 和提交合并不在本轮范围。验证范围与残余锁/GIL成本见 [报告](../plan/archive/remediation-p9-p10/report.md)。
