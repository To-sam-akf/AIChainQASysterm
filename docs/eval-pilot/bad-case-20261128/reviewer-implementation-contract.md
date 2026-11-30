# 答案审核实现验收合同（2026-11-28）

目标：研究类事实、数字及投资判断的回答后台自动审核和局部修订；普通闲聊不触发新增审核。保留有证据支持的内容，区分未知与矛盾，记录初稿、审核、修订及最终状态；对投资结论主动开展有预算的反证检索，核对推理链、风险和证据缺口；无法核实、检索失败或预算耗尽时明确提示，修订后重新核验。保护表格、来源和现有工作树改动。

验证：使用固定证据、可控检索和模拟模型的定向测试覆盖触发、正反证、缺口、失败、保留、修订及二次审核；运行相关离线回归，记录具体结果。不得以模拟代替真实模型、数据库和独立质量评测；依项目规则处理付费模型、生产迁移及破坏性数据库操作，不未经授权提交。开发完成后需独立审查；尚未实现的合同项必须明确记录，不得宣称完成。

更正：初版合同由助手自行写入“不调用生产数据库”，不应视为用户禁止真实数据库的指令。项目规则限制的是自动运行付费模型、生产迁移和破坏性数据库操作，真实服务的具体验证仍依质量文档和当前用户指令处理。

## 当前进度：未完成

续作：投资或前瞻性问题按关键词触发生成前风险证据覆盖和现有的限轮补检，按主体核对风险材料；这是启发式检索触发，不等于答案逐条反证或推理审核。回答无引用时不再获得完整核验通过；修订后二次核验仍失败时，最终回答明确提示。LangGraph 启用核验时仍只流出最终答案。

验证：定向 `tests/test_investment_risk_retrieval.py tests/test_reviewed_stream.py tests/test_agent_verification.py tests/test_centralized_multi_agent.py tests/test_agent_runner.py tests/test_experiments.py tests/test_agent_tasks.py tests/test_numeric_evidence.py tests/test_semantic_evidence.py tests/test_conversation_roles.py` 为 173 passed；`init.sh check` 通过（38 passed、前端 lint/build，图谱包约 1.51 MB 警告）。实际 PostgreSQL 使用只读事务完成连接和后端问答，未报检索错误，结果核验状态 warn。临时会话目录、真实 Chrome/Vite/后端和只读 PostgreSQL 跑通投资问题，风险覆盖被要求，后台任务 completed、答案与流式事件一致，核验状态 warn；关闭了模型和 embedding。此端到端检查不覆盖真实模型、完整审核 Agent 和独立测试质量，不能作为最终验收。真实模型及独立审查未执行。

LangGraph 启用最终核验时，流式回答缓冲草稿，核验后输出最终答案；核验工具无结果时明确报错且不输出草稿。原有未启用核验的实验路径保留流式行为。尚未实现研究类触发判断、逐项证据绑定和自动修订、答案生成后的有预算反证检索、推理链检查、修订记录和完整失败降级；旧有整体核验不等于上述能力。其他执行路径未修改。

`TEST_DATABASE_URL='' DATABASE_URL='' .venv/bin/python -m pytest -q tests/test_reviewed_stream.py tests/test_agent_runner.py tests/test_experiments.py tests/test_conversation_roles.py tests/test_agent_verification.py tests/test_numeric_evidence.py tests/test_semantic_evidence.py`：141 passed。早前一次相关运行 58 passed、1 failed，暴露核验异常被包装为无关属性错误，修正后已包含在上述重跑中。未运行真实模型、数据库、真实集成或独立审查。验收合同仍未满足。
