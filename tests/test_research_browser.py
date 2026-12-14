"""P10 browser checks; one real local HTTP/fake-engine integration, no providers."""
import copy
import json
import os
import shutil
from urllib.parse import urlsplit

import pytest

pytestmark = [pytest.mark.integration, pytest.mark.usefixtures("enabled_research_resume")]


@pytest.fixture
def page():
    url = os.getenv("AIKA_WEB_TEST_URL")
    chrome = shutil.which("google-chrome") or shutil.which("chromium")
    if not url or not chrome:
        pytest.skip("set AIKA_WEB_TEST_URL and install Chrome/Chromium")
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=chrome, headless=True, args=["--no-sandbox"])
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        yield page
        browser.close()
        assert not errors, errors


def payload(status="interrupted"):
    from tests.support.api import FakeEngine
    result = FakeEngine().answer_question("三公司研究")
    snapshot = {"conversation_id": "session", "task_id": "task", "attempt_id": "a1", "checkpoint_id": "checkpoint",
        "revision": 1, "last_seq": 2, "status": status, "answer": "旧草稿", "generation_id": "g1",
        "recovery": {"can_resume": status == "interrupted", "read_only": False, "reason_code": status,
            "public_message": "研究已保存", "safe_next_action": "继续研究"},
        "plan": {"plan_revision": 1, "items": [{"id": name, "company": name + "公司", "goal": "核对业务与风险", "kind": "company", "status": "completed" if name == "A" else "blocked", "dependencies": [], "evidence_refs": ["evidence"] if name == "A" else [], "result_refs": ["note"] if name == "A" else [], "gap_refs": []} for name in ("A", "B", "C")]},
        "manifest": {"note": {"artifact_id": "note", "type": "note", "content_hash": "n", "plan_item_id": "A", "available": True},
            "evidence": {"artifact_id": "evidence", "type": "evidence", "content_hash": "e", "evidence_uid": "uid", "plan_item_id": "A", "available": True}},
        "citation_registry": {"E1": "uid"}, "budget": {"limits": {"max_calls": 12}, "calls_reserved": 3, "remaining_calls": 9}}
    turn = {"task_id": "task", "created_at": "2026-12-04", "question": "三公司研究", "answer": snapshot["answer"],
        "status": status, "thinking_enabled": False, "reasoning_effort": "", "result": result, "events": [], "research_snapshot": snapshot}
    return {"id": "session", "title": "研究会话", "created_at": "2026-12-04", "updated_at": "2026-12-04", "pinned": False, "turns": [turn]}


def mock_api(page, conversation, special=None):
    requests = []
    def route(request):
        path = urlsplit(request.request.url).path.removeprefix("/api/")
        requests.append((request.request.method, path, request.request.post_data))
        if special and special(request, path):
            return
        if path == "status":
            data = {"settings": {"thinking_enabled": False, "reasoning_effort": "low", "reasoning_efforts": ["low", "medium", "high"]}}
        elif path == "examples":
            data = {"examples": []}
        elif path == "agent/roles":
            data = {"roles": []}
        elif path == "conversations":
            data = {"conversations": [{**{k: v for k, v in conversation.items() if k != "turns"}, "preview": "研究", "turn_count": 1}]}
        elif path == "conversations/session":
            data = conversation
        elif path.endswith("/research"):
            data = conversation["turns"][0]["research_snapshot"]
        elif "/artifacts/" in path:
            key = path.rsplit("/", 1)[-1]
            data = {"task_id": "task", "artifact_id": key, "type": key, "content_hash": key,
                "content": {"statement": "研究笔记 [E1]"} if key == "note" else {"evidence": "延迟读取原文", "page": 4}}
        else:
            request.fulfill(status=404, content_type="application/json", body="{}")
            return
        request.fulfill(content_type="application/json", body=json.dumps(data))
    page.route("**/api/**", route)
    page.goto(os.environ["AIKA_WEB_TEST_URL"], wait_until="networkidle")
    return requests


def test_investment_stock_scope_is_visible_in_session_entry(page):
    conversation = payload()
    conversation["turns"][0].update(
        question="单股研究 · 浪潮信息 000977", answer="BASE_FACT [E1]。",
        investment_research={"stock_code": "000977", "company": "浪潮信息",
            "full_name": "浪潮电子信息产业股份有限公司", "market": "SZ",
            "as_of": "2026-04-10T12:00:00+08:00",
            "fundamental_months": {"min": 12, "max": 36},
            "event_months": {"min": 1, "max": 3}, "template_version": 1})
    mock_api(page, conversation)
    scope = page.locator(".investment-scope")
    assert scope.get_by_text("浪潮电子信息产业股份有限公司", exact=True).is_visible()
    assert scope.get_by_text("深市 A 股 000977", exact=True).is_visible()
    assert scope.get_by_text("分析时点（北京时间） 2026-04-10T12:00:00+08:00", exact=True).is_visible()
    assert page.get_by_text("单股研究", exact=True).is_visible()
    assert page.get_by_text("BASE_FACT", exact=False).first.is_visible()


def test_investment_ai_business_section_is_visible_and_survives_refresh(page):
    conversation = payload("completed")
    section = (
        "## 业务与 AI 业务关联\n\n"
        "- 浪潮信息 AI 业务关联分级：**披露的 AI 收入**（依据公司正式披露）。\n"
        "- 正式披露的 AI 收入与占比：2025年度 AI服务器业务收入10亿元，AI 收入占比 20%"
        "（分母：营业收入，金额50亿元） [E1]（来源：2025年年度报告）。\n"
        "- 第三方线索：概念性提及（不作为公司事实）：公司积极布局人工智能 [E2]（来源：AI 产业链专题研报）。\n"
        "- 口径边界：披露的分部或产品总额未作为 AI 业务金额或占比 [E1]。"
    )
    conversation["turns"][0].update(
        question="主营业务与 AI 业务关联", answer=section,
        outcome="partial",
        investment_research={"stock_code": "000977", "company": "浪潮信息",
            "full_name": "浪潮电子信息产业股份有限公司", "market": "SZ",
            "as_of": "2026-06-01T12:00:00+08:00",
            "fundamental_months": {"min": 12, "max": 36},
            "event_months": {"min": 1, "max": 3}, "template_version": 1})
    requests = mock_api(page, conversation)
    answer = page.locator(".answer-text")
    assert answer.get_by_text("业务与 AI 业务关联", exact=True).is_visible()
    assert answer.get_by_text("披露的 AI 收入", exact=False).first.is_visible()
    assert answer.get_by_text("AI 收入占比 20%", exact=False).is_visible()
    assert answer.get_by_text("分母：营业收入", exact=False).is_visible()
    assert answer.get_by_text("第三方线索", exact=False).is_visible()
    assert answer.get_by_text("不作为公司事实", exact=False).is_visible()
    assert answer.get_by_text("口径边界", exact=False).is_visible()
    page.reload(wait_until="networkidle")
    assert page.locator(".answer-text").get_by_text("业务与 AI 业务关联", exact=True).is_visible()
    assert not [row for row in requests if row[0] == "POST"]


def test_investment_financial_section_is_visible_and_survives_refresh(page):
    conversation = payload("completed")
    section = (
        "## 财务与确定性计算\n\n"
        "- 营业收入：2024年度 1亿元（10,000万元） → 2025年度 12,000万元。 [E1]（来源：2025年年度报告）\n"
        "  公式：(2025年度 12,000万元 − 2024年度 1亿元) ÷ 2024年度 1亿元 = 20%；同期变化：增长 20%。\n"
        "- 营业收入：2024年度 1亿美元；2025年度 12,000万元；币种不同（美元、人民币），"
        "缺少同一币种的换算依据，不可比，未计算增速。 [E1]（来源：2025年年度报告）\n"
        "- 归母净利润：2024年度 0元 → 2025年度 5,000万元；上期值为零，分母为零，未计算增速。 [E2]"
    )
    conversation["turns"][0].update(
        question="财务分析与确定性计算", answer=section, outcome="partial",
        investment_research={"stock_code": "000977", "company": "浪潮信息",
            "full_name": "浪潮电子信息产业股份有限公司", "market": "SZ",
            "as_of": "2026-06-01T12:00:00+08:00",
            "fundamental_months": {"min": 12, "max": 36},
            "event_months": {"min": 1, "max": 3}, "template_version": 1})
    requests = mock_api(page, conversation)
    answer = page.locator(".answer-text")
    assert answer.get_by_text("财务与确定性计算", exact=True).is_visible()
    assert answer.get_by_text("增长 20%", exact=False).first.is_visible()
    assert answer.get_by_text("公式：", exact=False).first.is_visible()
    assert answer.get_by_text("未计算增速", exact=False).first.is_visible()
    assert answer.get_by_text("分母为零", exact=False).first.is_visible()
    page.reload(wait_until="networkidle")
    assert page.locator(".answer-text").get_by_text("财务与确定性计算", exact=True).is_visible()
    assert not [row for row in requests if row[0] == "POST"]


def test_investment_industry_section_is_visible_and_survives_refresh(page):
    conversation = payload("completed")
    section = (
        "## 行业景气\n\n"
        "- 细分行业：AI服务器（来自公司目录的产业链环节，仅用于筛选适用指标，不代表景气判断）。\n"
        "- 指标：AI服务器出货量\n"
        "  - 适用理由：指标主题“AI服务器”与公司所处细分行业“AI服务器”一致。\n"
        "  - 发布机构：国家统计局（机构统计）。\n"
        "  - 统计口径：中国大陆、规模以上。\n"
        "  - 期间与可比值：2025年第三季度 1,200万台 [E1]；2025年第四季度 1,500万台 [E1]"
        "（来源：AI服务器行业统计季报）。\n"
        "  - 方向：上升（同指标、同发布机构、同统计口径）。\n"
        "- 资料缺口：部分指标只有单期取值，单期数据不能推出趋势。\n"
        "- 方法边界：不生成跨指标景气总分。"
    )
    conversation["turns"][0].update(
        question="行业景气与变化", answer=section, outcome="partial",
        investment_research={"stock_code": "000977", "company": "浪潮信息",
            "full_name": "浪潮电子信息产业股份有限公司", "market": "SZ",
            "as_of": "2026-06-01T12:00:00+08:00",
            "fundamental_months": {"min": 12, "max": 36},
            "event_months": {"min": 1, "max": 3}, "template_version": 1})
    requests = mock_api(page, conversation)
    answer = page.locator(".answer-text")
    assert answer.get_by_text("行业景气", exact=True).is_visible()
    assert answer.get_by_text("AI服务器出货量", exact=False).first.is_visible()
    assert answer.get_by_text("发布机构：国家统计局", exact=False).is_visible()
    assert answer.get_by_text("统计口径：中国大陆、规模以上", exact=False).is_visible()
    assert answer.get_by_text("1,200万台", exact=False).first.is_visible()
    assert answer.get_by_text("方向：上升", exact=False).is_visible()
    assert answer.get_by_text("单期数据不能推出趋势", exact=False).is_visible()
    assert answer.get_by_text("不生成跨指标景气总分", exact=False).is_visible()
    page.reload(wait_until="networkidle")
    assert page.locator(".answer-text").get_by_text("行业景气", exact=True).is_visible()
    assert not [row for row in requests if row[0] == "POST"]


def test_investment_market_section_is_visible_and_survives_refresh(page):
    conversation = payload("completed")
    section = (
        "## 大盘环境\n\n"
        "本节只使用分析时点前已公开的指数行情，描述已发生的区间变化，"
        "不提供独立大盘方向或点位预测。\n\n"
        "- 指数：上证指数\n"
        "  - 观察区间：2026年4月8日 至 2026年4月10日\n"
        "  - 指数序列：2026年4月8日 3,150.20点 [E1]；2026年4月9日 3,180.55点 [E1]；"
        "2026年4月10日 3,215.43点 [E1]\n"
        "  - 区间变化：3,150.20点 → 3,215.43点，变化 +65.23 点（上升）；"
        "仅描述区间内已发生行情。[E1]\n"
        "  - 来源：A股市场行情日报\n"
        "- 已排除晚于分析时点的行情记录 1 条（未显示其取值，不参与区间变化与回答）。\n"
        "- 服务故障：csv 检索服务不可用（service_unavailable）；影响：本次行情证据可能不完整，"
        "未以推测指数或行情数字填充，其他有效内容保留。\n"
        "- 方法边界：不生成点位预测、涨跌判断或投资建议。"
    )
    conversation["turns"][0].update(
        question="大盘环境", answer=section, outcome="partial",
        investment_research={"stock_code": "000977", "company": "浪潮信息",
            "full_name": "浪潮电子信息产业股份有限公司", "market": "SZ",
            "as_of": "2026-04-12T18:00:00+08:00",
            "fundamental_months": {"min": 12, "max": 36},
            "event_months": {"min": 1, "max": 3}, "template_version": 1})
    requests = mock_api(page, conversation)
    answer = page.locator(".answer-text")
    assert answer.get_by_text("大盘环境", exact=True).is_visible()
    assert answer.get_by_text("上证指数", exact=False).first.is_visible()
    assert answer.get_by_text("观察区间：2026年4月8日 至 2026年4月10日", exact=False).is_visible()
    assert answer.get_by_text("3,150.20点", exact=False).first.is_visible()
    assert answer.get_by_text("变化 +65.23 点（上升）", exact=False).is_visible()
    assert answer.get_by_text("来源：A股市场行情日报", exact=False).is_visible()
    assert answer.get_by_text("已排除晚于分析时点的行情记录", exact=False).is_visible()
    assert answer.get_by_text("服务故障：csv 检索服务不可用", exact=False).is_visible()
    assert answer.get_by_text("不生成点位预测", exact=False).is_visible()
    page.reload(wait_until="networkidle")
    assert page.locator(".answer-text").get_by_text("大盘环境", exact=True).is_visible()
    assert not [row for row in requests if row[0] == "POST"]


def test_investment_growth_section_is_visible_and_survives_refresh(page):
    conversation = payload("completed")
    section = (
        "## 经营、竞争与成长\n\n"
        "本节逐项列出需求、订单、收入和利润的证据，并区分事实、计算与推断；"
        "推断只说明已核验事实之间的方向关系，不构成因果证明。\n\n"
        "- 需求（事实）：行业景气指标“AI服务器出货量”上升（同指标、同发布机构、同统计口径）；"
        "发布机构：国家统计局；统计口径：中国大陆、规模以上。"
        "期间与可比值：2025年第三季度 1,200万台 [E1]；2025年第四季度 1,500万台 [E1]"
        "（来源：AI服务器行业统计季报）。\n"
        "- 订单（事实）：缺少公司正式披露的订单证据。\n"
        "- 收入（计算）：2024年度 1亿元（10,000万元） → 2025年度 12,000万元，"
        "同期方向：增长（公式与复算见“财务与确定性计算”小节）。 [E1]（来源：2025年年度报告）\n"
        "- 利润（计算）：2024年度 5,000万元 → 2025年度 8,000万元，"
        "同期方向：增长（公式与复算见“财务与确定性计算”小节）。 [E1]（来源：2025年年度报告）\n\n"
        "联系（推断）：\n"
        "- 需求 → 订单（推断，断点）：详见下方“断点与增长限制”。\n"
        "- 订单 → 收入（推断，方向一致）：公司订单证据与收入同期增长同时成立。\n\n"
        "断点与增长限制：\n"
        "- 行业需求上升但缺少公司订单证据，无法确认需求传导至订单；"
        "待验证：新签订单、在手订单、中标或供货合同。\n\n"
        "竞争与成长依据（事实/计算，不构成优势或方向结论）：\n"
        "- 收入同期增长；利润同期增长。\n"
        "- 竞争风险（公司正式披露）：公司面临市场竞争加剧和价格战风险 [E1]（来源：2025年年度报告）。\n"
        "- 反向证据（公司正式披露）：毛利率存在下降压力 [E1]（来源：2025年年度报告）。\n"
        "- 方法边界：不生成跨维度评分、未经校准的概率、目标价或交易建议。"
    )
    conversation["turns"][0].update(
        question="竞争与成长", answer=section, outcome="partial",
        investment_research={"stock_code": "000977", "company": "浪潮信息",
            "full_name": "浪潮电子信息产业股份有限公司", "market": "SZ",
            "as_of": "2026-06-01T12:00:00+08:00",
            "fundamental_months": {"min": 12, "max": 36},
            "event_months": {"min": 1, "max": 3}, "template_version": 1})
    requests = mock_api(page, conversation)
    answer = page.locator(".answer-text")
    assert answer.get_by_text("经营、竞争与成长", exact=True).is_visible()
    assert answer.get_by_text("需求（事实）", exact=False).first.is_visible()
    assert answer.get_by_text("AI服务器出货量", exact=False).first.is_visible()
    assert answer.get_by_text("订单（事实）：缺少公司正式披露的订单证据", exact=False).is_visible()
    assert answer.get_by_text("收入（计算）", exact=False).first.is_visible()
    assert answer.get_by_text("利润（计算）", exact=False).first.is_visible()
    assert answer.get_by_text("联系（推断）", exact=False).first.is_visible()
    assert answer.get_by_text("断点与增长限制", exact=False).first.is_visible()
    assert answer.get_by_text("缺少公司订单证据", exact=False).is_visible()
    assert answer.get_by_text("竞争风险（公司正式披露）", exact=False).is_visible()
    assert answer.get_by_text("反向证据（公司正式披露）", exact=False).is_visible()
    assert answer.get_by_text("不生成跨维度评分", exact=False).is_visible()
    page.reload(wait_until="networkidle")
    assert page.locator(".answer-text").get_by_text("经营、竞争与成长", exact=True).is_visible()
    assert not [row for row in requests if row[0] == "POST"]


def test_investment_valuation_section_is_visible_and_survives_refresh(page):
    conversation = payload("completed")
    section = (
        "## 估值依据\n\n"
        "本节只使用分析时点前已公开的证据，按明确标注的示例方法与冻结输入复算估值区间；"
        "示例不自动用于正式研究。\n\n"
        "- 示例方法：市盈率区间示例法（示例方法，非正式研究结论，版本 example-pe-range-v1）。\n"
        "  - 公式：股权价值下界 = 归母净利润 × 15 倍；股权价值上界 = 归母净利润 × 25 倍。\n"
        "  - 示例假设：市盈率倍数区间 15 倍至 25 倍为固定示例参数，非市场校准值。\n"
        "- 输入时点：行情 2026年4月10日；财务 2025年度。\n"
        "- 冻结输入（行情，事实）：2026年4月10日 总市值 500亿元 [E2]（来源：A股市场行情日报）。\n"
        "- 冻结输入（财务，事实）：2025年度 归属于上市公司股东的净利润 10亿元 [E1]"
        "（来源：2025年年度报告）。\n"
        "- 当前市盈率（计算）：行情 2026年4月10日 总市值 500亿元 ÷ 财务 2025年度 "
        "归母净利润 10亿元 对应 50 倍。\n"
        "- 区间复算（示例方法，计算）：下界 2025年度 10亿元 × 15 倍 → 150亿元；"
        "上界 2025年度 10亿元 × 25 倍 → 250亿元；示例区间不构成目标价。[E1]\n"
        "- 方法边界：示例方法与区间仅用于演示，不自动用于正式研究结论，"
        "不构成目标价、估值结论、高估或低估判断或交易建议。"
    )
    conversation["turns"][0].update(
        question="估值依据", answer=section, outcome="partial",
        investment_research={"stock_code": "000977", "company": "浪潮信息",
            "full_name": "浪潮电子信息产业股份有限公司", "market": "SZ",
            "as_of": "2026-06-01T12:00:00+08:00",
            "fundamental_months": {"min": 12, "max": 36},
            "event_months": {"min": 1, "max": 3}, "template_version": 1})
    requests = mock_api(page, conversation)
    answer = page.locator(".answer-text")
    assert answer.get_by_text("估值依据", exact=True).is_visible()
    assert answer.get_by_text("市盈率区间示例法", exact=False).first.is_visible()
    assert answer.get_by_text("输入时点：行情 2026年4月10日；财务 2025年度", exact=False).is_visible()
    assert answer.get_by_text("冻结输入（行情，事实）：2026年4月10日 总市值 500亿元", exact=False).is_visible()
    assert answer.get_by_text("冻结输入（财务，事实）：2025年度", exact=False).is_visible()
    assert answer.get_by_text("区间复算（示例方法，计算）", exact=False).first.is_visible()
    assert answer.get_by_text("150亿元", exact=False).first.is_visible()
    assert answer.get_by_text("250亿元", exact=False).first.is_visible()
    assert answer.get_by_text("不自动用于正式研究", exact=False).first.is_visible()
    assert answer.get_by_text("不构成目标价", exact=False).first.is_visible()
    page.reload(wait_until="networkidle")
    assert page.locator(".answer-text").get_by_text("估值依据", exact=True).is_visible()
    assert not [row for row in requests if row[0] == "POST"]


def test_investment_judgment_section_is_visible_and_survives_refresh(page):
    conversation = payload("completed")
    section = (
        "## 投资研究结论与多空情景\n\n"
        "本节分别给出中长期基本面与短期事件的有条件判断，逐项列出依据、反证、"
        "触发与失效条件；关键证据缺失或冲突时标为证据不足并省略受影响的方向与信心。\n\n"
        "### 中长期基本面\n\n"
        "- 方向：偏多；研究信心：中。\n"
        "- 研究信心依据：已核验覆盖行业需求方向、营业收入同期方向、归母净利润同期方向；"
        "存在与总体方向相反的已核验信号，研究信心为中。\n"
        "- 依据（事实/计算）：行业景气指标方向上升（见“行业景气”小节）；"
        "营业收入同期方向增长（见“财务与确定性计算”小节）[E1]；"
        "归母净利润同期方向下降（见“财务与确定性计算”小节）[E1]。\n"
        "- 反证：归母净利润同期方向下降，与总体方向相反。\n"
        "- 触发条件：后续正式披露的营业收入或归母净利润延续下降。\n"
        "- 失效条件：后续正式披露的营业收入或归母净利润转为下降。\n\n"
        "### 短期事件\n\n"
        "- 方向：偏空；研究信心：中。\n"
        "- 研究信心依据：仅有一项公司正式披露的同向事件，研究信心为中。\n"
        "- 事实（公司正式披露的负面事件）：部分在手订单被取消 [E1]（来源：2026年临时公告）。\n"
        "- 偏多情景（条件性）：依据：缺少公司正式披露的正面事件。；触发条件："
        "出现新的公司正式披露订单、中标、回购或业绩预增等正面事件。\n"
        "- 偏空情景（条件性）：依据：部分在手订单被取消 [E1]（来源：2026年临时公告）。"
        "；触发条件：出现新的公司正式披露订单取消、减值、处罚或业绩预亏等负面事件。\n"
        "- 事件背景（事实）：上证指数在分析时点前有已发生的区间变化，方向为上升"
        "（见“大盘环境”小节）。\n\n"
        "### 周期关系\n\n"
        "- 短期利空与长期改善并存：中长期基本面方向为偏多，短期事件方向为偏空；"
        "两个周期分属不同维度，不互相抵消，也不合并为单一评分。\n\n"
        "- 方法边界：本节只综合前文已核验的确定性分析：方向与研究信心为定性描述，"
        "不表示经历史校准的概率；不生成跨维度总分、目标价、交易建议或独立大盘预测。"
    )
    conversation["turns"][0].update(
        question="投资研究结论与多空情景", answer=section, outcome="partial",
        investment_research={"stock_code": "000977", "company": "浪潮信息",
            "full_name": "浪潮电子信息产业股份有限公司", "market": "SZ",
            "as_of": "2026-06-01T12:00:00+08:00",
            "fundamental_months": {"min": 12, "max": 36},
            "event_months": {"min": 1, "max": 3}, "template_version": 1})
    requests = mock_api(page, conversation)
    answer = page.locator(".answer-text")
    assert answer.get_by_text("投资研究结论与多空情景", exact=True).is_visible()
    assert answer.get_by_text("中长期基本面", exact=True).is_visible()
    assert answer.get_by_text("短期事件", exact=True).is_visible()
    assert answer.get_by_text("方向：偏多；研究信心：中", exact=False).is_visible()
    assert answer.get_by_text("方向：偏空；研究信心：中", exact=False).is_visible()
    assert answer.get_by_text("反证：", exact=False).first.is_visible()
    assert answer.get_by_text("触发条件：", exact=False).first.is_visible()
    assert answer.get_by_text("失效条件：", exact=False).first.is_visible()
    assert answer.get_by_text("偏多情景（条件性）", exact=False).first.is_visible()
    assert answer.get_by_text("偏空情景（条件性）", exact=False).first.is_visible()
    assert answer.get_by_text("短期利空与长期改善并存", exact=False).first.is_visible()
    assert answer.get_by_text("不表示经历史校准的概率", exact=False).is_visible()
    page.reload(wait_until="networkidle")
    assert page.locator(".answer-text").get_by_text("投资研究结论与多空情景", exact=True).is_visible()
    assert not [row for row in requests if row[0] == "POST"]


def test_investment_framework_section_is_visible_and_survives_refresh(page):
    conversation = payload("completed")
    section = (
        "## 投资框架与规则适用\n\n"
        "本节说明本次研究使用的投资框架如何影响结论：按所选框架版本逐条列出规则的"
        "依据与未满足条件；未选择框架时使用通用研究模板。四个研究维度分别记录、"
        "互不折算，不合并为单一评分。\n\n"
        "- 框架：AI 算力产业链成长框架（版本：v1，规则快照已冻结）。\n"
        "- 适用范围：仅适用于 A 股 AI 算力产业链单股研究。\n"
        "- 通用研究模板：否（本次只运行所选框架版本）。\n\n"
        "### 行业主题\n\n"
        "- 规则：公司所处产业链环节属于 AI 算力产业链（指标：公司所处产业链环节）。\n"
        "- 状态：满足。\n"
        "- 依据：公司所处产业链环节：AI服务器（来源：公司目录）。\n"
        "- 未满足条件：无（已满足）。\n"
        "- 对结论的影响：该规则已满足：前文结论在该维度上符合框架条件，不改变判断方向。\n\n"
        "### 投资风格/因子\n\n"
        "- 规则：营业收入与归母净利润同期方向均为增长（指标：营业收入与归母净利润同期方向）。\n"
        "- 状态：未满足。\n"
        "- 依据：营业收入同期方向增长（见“财务与确定性计算”小节）[E1]；"
        "归母净利润同期方向持平（见“财务与确定性计算”小节）[E1]。\n"
        "- 未满足条件：需营业收入、归母净利润同期方向均为增长；当前为：营业收入增长、归母净利润持平。\n"
        "- 对结论的影响：该规则未满足：前文结论不满足该框架条件，相关事实只作为"
        "通用研究信息保留，不据此生成策略结论或评分。\n\n"
        "### 公司属性\n\n"
        "- 规则：公司属性为民营企业（指标：公司所有权属性）。\n"
        "- 状态：证据不足。\n"
        "- 依据：无可核验依据。\n"
        "- 未满足条件：待补充可核验证据：未检索到公司属性的公司正式披露，"
        "无法核对框架的公司属性条件。\n"
        "- 对结论的影响：该规则证据不足：无法确认是否符合框架条件，已记为资料缺口，"
        "不改变判断方向。\n\n"
        "### 行业景气度\n\n"
        "- 规则：所属细分行业景气指标在可比期间方向为上升（指标：所属细分行业同口径两期方向）。\n"
        "- 状态：满足。\n"
        "- 依据：AI服务器出货量方向上升（发布机构：国家统计局；统计口径：中国大陆、规模以上）[E2]。\n"
        "- 未满足条件：无（已满足）。\n\n"
        "- 方法边界：四个研究维度分别记录、互不折算；不生成跨维度总分或策略评分，"
        "不构成目标价、收益概率或交易建议。"
    )
    conversation["turns"][0].update(
        question="投资框架与规则适用", answer=section, outcome="partial",
        investment_research={"stock_code": "000977", "company": "浪潮信息",
            "full_name": "浪潮电子信息产业股份有限公司", "market": "SZ",
            "as_of": "2026-06-01T12:00:00+08:00",
            "fundamental_months": {"min": 12, "max": 36},
            "event_months": {"min": 1, "max": 3}, "template_version": 1,
            "framework": {"id": "ai-chain-growth", "version": "v1",
                          "name": "AI 算力产业链成长框架", "frozen": True}})
    requests = mock_api(page, conversation)
    answer = page.locator(".answer-text")
    assert answer.get_by_text("投资框架与规则适用", exact=True).is_visible()
    assert answer.get_by_text("AI 算力产业链成长框架", exact=False).first.is_visible()
    assert answer.get_by_text("规则快照已冻结", exact=False).is_visible()
    for heading in ("行业主题", "投资风格/因子", "公司属性", "行业景气度"):
        assert answer.get_by_text(heading, exact=True).is_visible()
    assert answer.get_by_text("状态：满足", exact=False).first.is_visible()
    assert answer.get_by_text("状态：未满足", exact=False).first.is_visible()
    assert answer.get_by_text("未满足条件：", exact=False).first.is_visible()
    assert answer.get_by_text("对结论的影响：", exact=False).first.is_visible()
    assert answer.get_by_text("不生成跨维度总分或策略评分", exact=False).is_visible()
    page.reload(wait_until="networkidle")
    assert page.locator(".answer-text").get_by_text(
        "投资框架与规则适用", exact=True).is_visible()
    assert not [row for row in requests if row[0] == "POST"]


def test_plan_lazy_artifacts_citation_and_selected_followup(page):
    conversation = payload()
    submitted = []
    def special(route, path):
        if path.endswith("messages/stream"):
            submitted.append(json.loads(route.request.post_data))
            turn = copy.deepcopy(conversation["turns"][0]); turn.update(task_id="child", status="blocked", answer="后续研究受阻")
            turn["research_snapshot"].update(task_id="child", status="blocked", answer=turn["answer"])
            final = {"conversation": {**conversation, "turns": [conversation["turns"][0], turn]}, "turn": turn}
            route.fulfill(content_type="text/event-stream", body="event: final\ndata: " + json.dumps(final) + "\n\n")
            return True
    requests = mock_api(page, conversation, special)
    page.get_by_role("button", name="查看计划与成果").click()
    workspace = page.get_by_role("region", name="研究工作区")
    assert workspace.get_by_text("A公司", exact=True).is_visible()
    assert workspace.get_by_text("B公司", exact=True).is_visible()
    assert workspace.get_by_text("C公司", exact=True).is_visible()
    assert not [r for r in requests if "/artifacts/" in r[1]]
    workspace.locator(".research-artifact").filter(has_text="研究笔记").get_by_role("button", name="读取成果").click()
    workspace.get_by_text("研究笔记 ", exact=False).first.wait_for()
    workspace.get_by_role("button", name="读取原文 E1").click()
    workspace.get_by_text('"evidence": "延迟读取原文"', exact=False).wait_for()
    workspace.get_by_role("checkbox", name="选择成果 note", exact=True).check()
    page.get_by_text("基于选中成果创建新研究", exact=True).wait_for()
    page.locator("textarea").fill("核对选中成果的风险")
    page.get_by_role("button", name="研究流程：关", exact=True).click()
    page.get_by_role("button", name="发送问题", exact=True).click()
    page.get_by_text("后续研究受阻", exact=True).wait_for()
    assert submitted[0]["source_task_id"] == "task" and submitted[0]["artifact_ids"] == ["note"]
    assert not [r for r in requests if r[1].endswith("/resume")]
    page.set_viewport_size({"width": 390, "height": 844})
    assert not page.evaluate("document.documentElement.scrollWidth > innerWidth")


def test_resume_timeout_reuses_request_and_refresh_never_posts(page):
    conversation = payload()
    operations = []
    def special(route, path):
        if path.endswith("/resume"):
            operations.append(json.loads(route.request.post_data))
            if len(operations) == 1:
                route.abort("connectionfailed")
            else:
                route.fulfill(status=503, content_type="application/json", body=json.dumps({"detail": {"failure": {"public_message": "可读恢复失败"}, "snapshot": conversation["turns"][0]["research_snapshot"]}}))
            return True
    requests = mock_api(page, conversation, special)
    assert not operations
    page.get_by_role("button", name="继续研究", exact=True).click()
    page.get_by_text("继续请求结果尚未确认", exact=False).wait_for()
    page.reload(wait_until="networkidle")
    assert len(operations) == 1
    page.get_by_role("button", name="继续研究", exact=True).click()
    page.get_by_text("可读恢复失败", exact=True).wait_for()
    assert operations[0] == operations[1]
    assert len([r for r in requests if r[1].endswith("/resume")]) == 2
    assert page.get_by_text("研究已中断，以下为未完成内容", exact=True).is_visible()


def test_reducer_duplicate_delta_snapshot_races_and_revision_gap(page):
    conversation = payload("running")
    mock_api(page, payload())
    result = page.evaluate("""async turn => {
      const {applyTaskEvent, mergeResearchSnapshot, ResearchResyncRequired} = await import('/src/researchEvents.ts');
      let current = applyTaskEvent(turn, {type:'draft_replaced', task_id:'task', attempt_id:'a1', revision:2, base_revision:1, seq:3, generation_id:'g2'});
      const delta = {type:'answer_delta', task_id:'task', attempt_id:'a1', revision:3, base_revision:2, seq:4, generation_id:'g2', content:'新草稿'};
      current = applyTaskEvent(current, delta); current = applyTaskEvent(current, delta);
      const text = current.answer;
      const advanced = {...current.research_snapshot, revision:5, last_seq:8, answer:'核验后报告', status:'interrupted'};
      current = mergeResearchSnapshot(current, advanced);
      current = applyTaskEvent(current, {type:'final', turn, conversation:{}, snapshot:turn.research_snapshot});
      let gap = false; try { applyTaskEvent(current, {...delta, seq:10, revision:7, base_revision:6}, true); } catch(e) {gap = e instanceof ResearchResyncRequired;}
      let missing = false; try { applyTaskEvent(current, {...delta, seq:9, revision:undefined}, true); } catch(e) {missing = e instanceof ResearchResyncRequired;}
      const hidden = applyTaskEvent({...turn, research_snapshot:undefined}, {type:'research_state', task_id:'task', revision:1, seq:1, state:{}});
      return {text, final:current.answer, status:current.status, gap, missing, hiddenBudget:!!hidden.research_snapshot.budget};
    }""", conversation["turns"][0])
    assert result == {"text": "新草稿", "final": "核验后报告", "status": "interrupted", "gap": True, "missing": True, "hiddenBudget": True}


def test_backend_generation_events_match_actual_reducer_after_replacement(page, tmp_path):
    from aika.research_protocol import snapshot
    from tests.support.workspace import query_store, current
    from tests.support.tails import replace_generation
    store, cid, state = query_store(tmp_path)
    base = store.task(cid, 'task')
    turn = {**base, 'answer': '', 'result': {'answer': ''}, 'research_snapshot': snapshot(base, cid)}
    cursor = turn['research_snapshot']['last_seq']
    replace_generation(store, cid, state, 'old-generation')
    store.merge_research_transition(cid, 'task', attempt_id=state.attempt_id, updates={},
        events=[{'type': 'answer_delta', 'generation_id': 'old-generation', 'content': '旧草稿'}])
    replace_generation(store, cid, current(store, cid), 'new-generation')
    empty = store.task(cid, 'task')
    empty_events = [event for event in empty['events'] if event['seq'] > cursor]
    store.merge_research_transition(cid, 'task', attempt_id=state.attempt_id, updates={},
        events=[{'type': 'answer_delta', 'generation_id': 'new-generation', 'content': '新草稿'}])
    final = store.task(cid, 'task')
    events = [event for event in final['events'] if event['seq'] > cursor]
    mock_api(page, payload())
    observed = page.evaluate("""async ({turn, emptyEvents, events}) => {
      const {applyTaskEvent} = await import('/src/researchEvents.ts');
      const replay = list => list.reduce((value, event) => applyTaskEvent(value, event, true), turn);
      const empty = replay(emptyEvents);
      let full = replay(events);
      for (const event of [...events].reverse()) full = applyTaskEvent(full, event, true);
      return {empty:empty.answer, answer:full.answer, generation:full.research_snapshot.generation_id,
        resultAnswer:full.result.answer, seq:full.research_snapshot.last_seq};
    }""", {'turn': turn, 'emptyEvents': empty_events, 'events': events})
    assert observed == {'empty': empty['answer'], 'answer': final['answer'], 'generation': 'new-generation',
        'resultAnswer': final['answer'], 'seq': final['events'][-1]['seq']}


def test_page_resume_disconnect_replay_replaces_draft_and_preserves_plan(page):
    """All /api calls intercepted; exercise the page's actual subscription flow."""
    conversation = payload()
    old = copy.deepcopy(conversation)
    operations, cursors = [], []
    def event(kind, value):
        return "event: " + kind + "\ndata: " + json.dumps(value) + "\n\n"
    def special(route, path):
        turn = conversation["turns"][0]
        snapshot = turn["research_snapshot"]
        if path.endswith("/resume"):
            operations.append(json.loads(route.request.post_data))
            turn["status"] = "running"
            snapshot.update(status="running", attempt_id="a2", revision=2, last_seq=3)
            snapshot["recovery"]["can_resume"] = False
            route.fulfill(status=202, content_type="application/json", body=json.dumps({
                "task_id": "task", "attempt_id": "a2", "snapshot": snapshot}))
            return True
        if path.endswith("/events"):
            from urllib.parse import parse_qs
            cursors.append(int(parse_qs(urlsplit(route.request.url).query)["after_seq"][0]))
            if len(cursors) == 1:
                delta = {"task_id": "task", "attempt_id": "a2", "seq": 5, "revision": 4,
                    "base_revision": 3, "generation_id": "g2", "content": "替换后的新草稿"}
                plan_item = {**snapshot["plan"]["items"][1], "status": "completed"}
                body = event("draft_replaced", {"task_id": "task", "attempt_id": "a2", "seq": 4,
                    "revision": 3, "base_revision": 2, "generation_id": "g2"})
                body += event("answer_delta", delta) * 2
                body += event("answer_delta", {**delta, "seq": 6, "revision": 5, "base_revision": 4,
                    "generation_id": "g1", "content": "旧生成迟到污染"})
                body += event("plan_updated", {"task_id": "task", "attempt_id": "a2", "seq": 7,
                    "revision": 6, "base_revision": 5, "plan_revision": 2, "items": [plan_item]})
                snapshot.update(answer=delta["content"], revision=6, last_seq=7, generation_id="g2")
                turn["answer"] = delta["content"]
                snapshot["plan"]["plan_revision"] = 2
                snapshot["plan"]["items"][1] = plan_item
                # EOF without final is an interrupted transport, causing a GET reconnect.
            else:
                assert len(cursors) == 2
                turn["status"] = "interrupted"
                snapshot.update(status="interrupted", revision=7, last_seq=8)
                snapshot["recovery"].update(can_resume=True, public_message="检查点保留，执行未完成")
                body = event("research_snapshot", {"snapshot": old["turns"][0]["research_snapshot"]})
                body += event("research_snapshot", {"snapshot": snapshot})
                body += event("final", {"conversation": conversation, "turn": turn, "snapshot": snapshot})
            route.fulfill(content_type="text/event-stream", body=body)
            return True
        return False
    requests = mock_api(page, conversation, special)
    assert page.locator(".answer-text").inner_text() == "旧草稿"
    page.get_by_role("button", name="继续研究", exact=True).evaluate("button => { button.click(); button.click(); }")
    page.get_by_text("检查点保留，执行未完成", exact=True).wait_for(timeout=15000)
    assert len(operations) == 1 and cursors == [3, 7]
    assert page.locator(".answer-text").inner_text() == "替换后的新草稿"
    assert page.get_by_text("研究已中断，以下为未完成内容", exact=True).is_visible()
    assert "最终回答" not in page.locator(".answer-meta").inner_text()
    assert not page.get_by_text("旧生成迟到污染", exact=True).count()
    page.get_by_role("button", name="查看计划与成果").click()
    workspace = page.get_by_role("region", name="研究工作区")
    assert "研究完成" in workspace.get_by_role("button").filter(has_text="B公司").inner_text()
    page.reload(wait_until="networkidle")
    assert page.locator(".answer-text").inner_text() == "替换后的新草稿"
    assert len([row for row in requests if row[0] == "POST"]) == 1


def test_legacy_conversation_page_has_no_resume_action(page):
    conversation = payload()
    conversation["turns"][0].pop("research_snapshot")
    requests = mock_api(page, conversation)
    assert not page.get_by_role("button", name="继续研究", exact=True).count()
    assert not page.get_by_role("region", name="研究进度").count()
    assert not [row for row in requests if row[0] == "POST"]


def test_disabled_resume_keeps_plan_and_artifacts_visible(page):
    conversation = payload()
    snapshot = conversation["turns"][0]["research_snapshot"]
    snapshot["recovery"].update(can_resume=False, resume_enabled=False, reason_code="resume_disabled",
        public_message="研究继续功能暂未启用，已保存成果仍可查看和导出",
        safe_next_action="保留当前会话，待管理员启用恢复并重启服务后继续")
    requests = mock_api(page, conversation)
    assert page.get_by_text(snapshot["recovery"]["public_message"], exact=False).first.is_visible()
    assert page.evaluate("""async snapshot => {
      const {applyTaskEvent} = await import('/src/researchEvents.ts');
      const turn = {task_id:'task', answer:'', events:[], result:{}, research_snapshot:snapshot};
      const next = applyTaskEvent(turn, {type:'research_state', task_id:'task', seq:3, revision:2,
        base_revision:1, attempt_id:'a1', state:{status:'interrupted', can_resume:true}});
      return next.research_snapshot.recovery.can_resume === false &&
        next.research_snapshot.recovery.reason_code === 'resume_disabled';
    }""", snapshot)
    assert page.get_by_role("button", name="继续研究", exact=True).count() == 0
    page.get_by_role("button", name="查看计划与成果").click()
    workspace = page.get_by_role("region", name="研究工作区")
    assert workspace.get_by_text("A公司", exact=True).is_visible()
    workspace.locator(".research-artifact").filter(has_text="研究笔记").get_by_role("button", name="读取成果").click()
    workspace.locator(".research-artifact-content").get_by_text("研究笔记 ", exact=False).wait_for()
    assert not [r for r in requests if r[1].endswith("/resume")]


def test_real_http_resume_waits_for_final_and_preserves_call_counts(page, tmp_path, monkeypatch):
    import asyncio
    import socket
    import threading
    import time
    import uvicorn
    from fastapi import FastAPI
    from fastapi.middleware.cors import CORSMiddleware
    from aika import api, api_deps, api_streaming, conversation_tasks
    from aika.conversation_tasks import ConversationTaskRuntime
    from tests.p0_harness import offline_scope
    from tests.support.recovery import stopped
    with offline_scope(tmp_path):
        store, cid, engine = stopped(tmp_path / "conversations")
    runtime = ConversationTaskRuntime()
    monkeypatch.setattr(conversation_tasks, "runtime", runtime)
    monkeypatch.setattr(api_deps, "_cached_qa_engine", lambda: pytest.fail("browser GET initialized external engine"))
    service = FastAPI()
    service.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])
    service.include_router(api.router)
    service.dependency_overrides[api.get_conversation_store] = lambda: store
    service.dependency_overrides[api.get_qa_engine_factory] = lambda: lambda: engine
    original = api_streaming.conversation_task_events
    async def delayed(*args, **kwargs):
        async for block in original(*args, **kwargs):
            if block.startswith("event: research_snapshot"):
                await asyncio.sleep(.3)  # terminal task reached the browser first
            if block.startswith("event: final"):
                data = json.loads(block.split("data: ", 1)[1])
                data["turn"]["answer"] = data["turn"]["research_snapshot"]["answer"] = data["snapshot"]["answer"] = "final-only-verified-marker"
                block = api.sse_event("final", data)
            yield block
    monkeypatch.setattr(api_streaming, "conversation_task_events", delayed)
    sock = socket.socket(); sock.bind(("127.0.0.1", 0)); sock.listen(128)
    port = sock.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(service, log_level="error", lifespan="off"))
    thread = threading.Thread(target=lambda: server.run(sockets=[sock]), daemon=True); thread.start()
    deadline = time.monotonic() + 5
    while not server.started and time.monotonic() < deadline:
        time.sleep(.01)
    assert server.started
    operations = []
    def proxy(route):
        path = urlsplit(route.request.url).path
        if path == "/api/status":
            route.fulfill(content_type="application/json", body=json.dumps({"settings": {"thinking_enabled": False, "reasoning_effort": "low", "reasoning_efforts": ["low"]}})); return
        if path == "/api/examples":
            route.fulfill(content_type="application/json", body='{"examples":[]}'); return
        if route.request.method == "POST": operations.append((path, route.request.post_data))
        route.continue_(url=f"http://127.0.0.1:{port}" + path + ("?" + urlsplit(route.request.url).query if urlsplit(route.request.url).query else ""))
    page.route("**/api/**", proxy)
    try:
        page.goto(os.environ["AIKA_WEB_TEST_URL"], wait_until="networkidle")
        assert not operations and engine.rag_index.count == 0
        page.get_by_role("button", name="继续研究", exact=True).click()
        page.get_by_text("final-only-verified-marker", exact=True).wait_for(timeout=15000)
        assert len(operations) == 1 and operations[0][0].endswith("/resume")
        assert len(store.get(cid)["turns"]) == 1 and store.task(cid, "research")["status"] == "completed"
        counts = (engine.llm_client.counts.copy(), engine.rag_index.count)
        page.reload(wait_until="networkidle")
        assert counts == (engine.llm_client.counts, engine.rag_index.count) and len(operations) == 1
    finally:
        runtime.shutdown(); server.should_exit = True; thread.join(5); sock.close()


def test_generation_failure_keeps_half_draft_and_evidence_visible(page):
    conversation = payload('interrupted')
    turn = conversation['turns'][0]
    turn['answer'] = 'P11未完成半稿'
    turn['error'] = '回答生成中断，已保留半稿和证据'
    state = turn['research_snapshot']
    state.update(answer=turn['answer'], reason_code='generation_failed')
    state['recovery'].update(reason_code='generation_failed', public_message=turn['error'],
        safe_next_action='检查模型后显式继续研究')
    requests = mock_api(page, conversation)
    assert page.get_by_text('P11未完成半稿', exact=False).first.is_visible()
    assert page.get_by_text('研究已中断，以下为未完成内容', exact=False).is_visible()
    assert page.get_by_text('回答生成中断，已保留半稿和证据', exact=False).first.is_visible()
    assert page.get_by_role('button', name='继续研究', exact=True).is_visible()
    page.get_by_role('button', name='查看计划与成果').click()
    workspace = page.get_by_role('region', name='研究工作区')
    workspace.get_by_role('button', name='读取原文 E1').click()
    workspace.get_by_text('延迟读取原文', exact=False).wait_for()
    assert not [r for r in requests if r[0] == 'POST']


def test_switching_conversations_is_read_only(page):
    first = payload()
    second = payload()
    second.update(id="second", title="第二会话")
    requests = []
    def route(request):
        path = urlsplit(request.request.url).path.removeprefix("/api/")
        requests.append((request.request.method, path, request.request.post_data))
        if path == "status":
            data = {"settings": {"thinking_enabled": False, "reasoning_effort": "low", "reasoning_efforts": ["low", "medium", "high"]}}
        elif path == "examples":
            data = {"examples": []}
        elif path == "agent/roles":
            data = {"roles": []}
        elif path == "conversations":
            data = {"conversations": [{**{key: value for key, value in item.items() if key != "turns"},
                "preview": "研究", "turn_count": 1} for item in (first, second)]}
        elif path == "conversations/session":
            data = first
        elif path == "conversations/second":
            data = second
        else:
            request.fulfill(status=404, content_type="application/json", body="{}")
            return
        request.fulfill(content_type="application/json", body=json.dumps(data))
    page.route("**/api/**", route)
    page.goto(os.environ["AIKA_WEB_TEST_URL"], wait_until="networkidle")
    page.locator(".history-open").filter(has_text="第二会话").click()
    page.locator(".header-breadcrumb").filter(has_text="第二会话").wait_for()
    assert ("GET", "conversations/second", None) in requests
    assert not [row for row in requests if row[0] == "POST"]
    assert not [row for row in requests if row[1].endswith("/resume")]


def test_research_switch_default_request_history_and_refresh(page):
    conversation = payload()
    submitted = []
    def special(route, path):
        if not path.endswith("messages/stream"):
            return False
        body = json.loads(route.request.post_data)
        submitted.append(body)
        turn = {**copy.deepcopy(conversation["turns"][0]), "task_id": "ordinary", "question": body["question"],
                "research_enabled": body["research_enabled"], "status": "completed", "answer": "你好，我是 AIKA 的 AI 助手。"}
        turn.pop("research_snapshot", None)
        conversation["turns"].append(turn)
        route.fulfill(content_type="text/event-stream", body="event: final\ndata: " + json.dumps({"conversation": conversation, "turn": turn}) + "\n\n")
        return True
    requests = mock_api(page, conversation, special)
    switch = page.get_by_role("button", name="研究流程：关", exact=True)
    assert switch.get_attribute("aria-pressed") == "false"
    page.locator("textarea").fill("你好")
    page.get_by_role("button", name="发送问题", exact=True).click()
    page.locator(".turn").last.get_by_text("普通对话 · 未检索/核验", exact=True).wait_for()
    assert submitted[0]["research_enabled"] is False
    assert page.locator(".turn").last.locator(".role-workspace").count() == 0
    assert page.locator(".turn").last.get_by_text("查看证据与诊断", exact=True).count() == 0
    assert page.locator(".turn").last.get_by_text("你好，我是 AIKA 的 AI 助手。", exact=True).count() == 1
    assert page.locator(".turn").last.locator(".research-summary").count() == 0
    switch.click()
    page.reload(wait_until="networkidle")
    assert page.get_by_role("button", name="研究流程：开", exact=True).get_attribute("aria-pressed") == "true"
    assert len(submitted) == 1 and not [row for row in requests if row[1].endswith("/resume")]


def test_research_switch_during_submission_freezes_inflight_request(page):
    conversation = payload()
    pending = []
    def special(route, path):
        if path.endswith("messages/stream"):
            pending.append((route, json.loads(route.request.post_data)))
            return True
        return False
    mock_api(page, conversation, special)
    page.get_by_role("button", name="研究流程：关", exact=True).click()
    page.locator("textarea").fill("测试研究")
    page.get_by_role("button", name="发送问题", exact=True).click()
    page.wait_for_timeout(100)
    assert len(pending) == 1 and pending[0][1]["research_enabled"] is True
    page.get_by_role("button", name="研究流程：开", exact=True).click()
    assert page.get_by_role("button", name="研究流程：关", exact=True).get_attribute("aria-pressed") == "false"
    assert pending[0][1]["research_enabled"] is True
    turn = {**conversation["turns"][0], "research_enabled": True, "status": "completed", "question": "测试研究"}
    pending[0][0].fulfill(content_type="text/event-stream", body="event: final\ndata: " + json.dumps({"conversation": {**conversation, "turns": [turn]}, "turn": turn}) + "\n\n")
    page.get_by_role("button", name="发送问题", exact=True).wait_for()


def test_ordinary_error_retry_keeps_mode_when_switch_is_on(page):
    conversation = payload()
    submitted = []
    def special(route, path):
        if not path.endswith("messages/stream"):
            return False
        body = json.loads(route.request.post_data)
        submitted.append(body)
        failed = len(submitted) == 1
        turn = {**copy.deepcopy(conversation["turns"][0]), "task_id": "ordinary-" + str(len(submitted)),
                "question": body["question"], "research_enabled": body["research_enabled"],
                "status": "failed" if failed else "completed", "answer": "" if failed else "我是 AIKA 的 AI 助手。",
                "error": "普通模型响应超时，请稍后重试。" if failed else ""}
        turn.pop("research_snapshot", None)
        conversation["turns"].append(turn)
        conversation["unfinished_tasks"] = [{"task_id": turn["task_id"], "research_enabled": False,
            "status": "failed", "reason_code": "model_timeout", "public_message": turn["error"]}] if failed else []
        route.fulfill(content_type="text/event-stream", body="event: final\ndata: " + json.dumps({"conversation": conversation, "turn": turn}) + "\n\n")
        return True
    mock_api(page, conversation, special)
    page.locator("textarea").fill("Who are you?")
    page.get_by_role("button", name="发送问题", exact=True).click()
    page.locator(".turn").last.get_by_role("alert").filter(has_text="普通模型响应超时").wait_for()
    assert page.locator(".turn").last.get_by_text("回答失败", exact=True).count() == 1
    page.locator(".history-open small").filter(has_text="回答失败：普通模型响应超时").wait_for()
    assert page.locator(".history-open small").filter(has_text="研究失败").count() == 0
    assert page.locator(".turn").last.get_by_text("查看证据与诊断", exact=True).count() == 0
    page.get_by_role("button", name="研究流程：关", exact=True).click()
    page.locator(".turn").last.get_by_role("button", name="重新提问", exact=True).click()
    page.locator(".turn").last.get_by_text("我是 AIKA 的 AI 助手。", exact=True).wait_for()
    assert [request["research_enabled"] for request in submitted] == [False, False]
    assert submitted[0]["request_id"] != submitted[1]["request_id"]
    assert page.get_by_role("button", name="研究流程：开", exact=True).get_attribute("aria-pressed") == "true"


def test_inline_plan_snapshot_navigation_accessibility_and_mobile(page):
    conversation = payload('completed')
    state = conversation['turns'][0]['research_snapshot']
    state['outcome'] = 'partial'
    state['plan']['items'][1].update(gap_refs=['gap'], reason='缺少原始资料')
    state['manifest']['evidence'].update(available=False, reason_code='source_deleted')
    state['manifest']['gap'] = {'artifact_id': 'gap', 'type': 'gap', 'content_hash': 'g', 'plan_item_id': 'B', 'available': True}
    requests = mock_api(page, conversation)
    card = page.get_by_role('region', name='研究进度')
    toggle = card.get_by_role('button', name='研究任务')
    assert toggle.get_attribute('aria-expanded') == 'false'
    assert not card.locator('.research-todo-list').is_visible()
    assert card.get_by_text('部分覆盖', exact=True).is_visible()
    assert card.get_by_text('缺口引用 1 项', exact=True).is_visible()
    toggle.focus()
    page.keyboard.press('Enter')
    assert toggle.get_attribute('aria-expanded') == 'true'
    assert page.locator('#' + toggle.get_attribute('aria-controls').replace(':', '\\:')).is_visible()
    assert card.locator('progress').get_attribute('value') == '1'
    assert card.locator('progress').get_attribute('max') == '3'
    assert card.get_by_text('缺少原始资料', exact=True).is_visible()
    assert card.get_by_role('button', name='成果不可用：source_deleted', exact=True).is_disabled()
    assert page.evaluate("document.querySelector('.answer-text').compareDocumentPosition(document.querySelector('.research-summary')) & Node.DOCUMENT_POSITION_FOLLOWING")
    card.get_by_role('button', name='查看缺口', exact=True).click()
    workspace = page.get_by_role('region', name='研究工作区')
    workspace.locator('.research-artifact-content').wait_for()
    assert any('/artifacts/gap' in request[1] for request in requests)
    page.set_viewport_size({'width': 390, 'height': 844})
    page.emulate_media(reduced_motion='reduce')
    assert not page.evaluate('document.documentElement.scrollWidth > innerWidth')
    assert not [r for r in requests if r[0] == 'POST']
    page.reload(wait_until='networkidle')
    assert page.get_by_role('region', name='研究进度').get_by_role('button', name='研究任务').get_attribute('aria-expanded') == 'false'
    assert not page.evaluate('document.documentElement.scrollWidth > innerWidth')


def test_inline_plan_live_reducer_and_manual_preference(page):
    turn = payload('running')['turns'][0]
    mock_api(page, payload())
    # Mount the real component and feed the real reducer: no alternate UI/state model.
    page.evaluate('''async turn => {
      const {default:React} = await import('/node_modules/.vite/deps/react.js');
      const {default:ReactDOM} = await import('/node_modules/.vite/deps/react-dom_client.js');
      const {ResearchSummary} = await import('/src/ResearchWorkspace.tsx');
      const {applyTaskEvent, mergeResearchSnapshot} = await import('/src/researchEvents.ts');
      const host = document.createElement('div'); host.id = 'inline-harness'; document.body.append(host);
      const root = ReactDOM.createRoot(host); let current = turn;
      const render = () => root.render(React.createElement(ResearchSummary, {key:current.task_id, turn:current, onOpen:()=>{}}));
      window.inlineEvent = event => {current=applyTaskEvent(current,event,true); render();};
      window.inlineSnapshot = snapshot => {current=mergeResearchSnapshot(current,snapshot); render();};
      window.inlineState = () => current.research_snapshot;
      window.inlineTask = snapshot => { current = {...current, task_id:snapshot.task_id, research_snapshot:snapshot}; render(); };
      render();
    }''', turn)
    card = page.locator('#inline-harness')
    toggle = card.get_by_role('button', name='研究任务')
    assert toggle.get_attribute('aria-expanded') == 'true'
    toggle.click()
    item = copy.deepcopy(turn['research_snapshot']['plan']['items'][0])
    item.update(id='supplement:A', parent_item_id='A', kind='supplement', status='running', goal='补充原文', dependencies=['A'])
    event = {'type': 'plan_updated', 'task_id': 'task', 'attempt_id': 'a1', 'revision': 2, 'base_revision': 1,
             'seq': 3, 'plan_revision': 2, 'items': [item], 'removed_ids': ['C']}
    page.evaluate('event => window.inlineEvent(event)', event)
    page.wait_for_function("document.querySelector('#inline-harness progress').max === 3 && document.querySelector('#inline-harness [data-item-id=\"supplement:A\"]')")
    assert toggle.get_attribute('aria-expanded') == 'false'
    assert not card.locator('.research-todo-list').is_visible()
    page.evaluate('event => window.inlineEvent(event)', event)  # duplicate
    toggle.click()
    assert card.locator('.research-todo-item').count() == 3
    assert card.locator('[data-item-id="C"]').count() == 0
    assert card.locator('.research-todo-child').get_by_text('补检 · A公司', exact=True).is_visible()
    assert card.locator('.research-todo-child').get_by_text('依赖：A公司', exact=True).is_visible()
    assert card.locator('[data-item-id="supplement:A"]').get_by_text('执行中', exact=True).is_visible()
    old = {**event, 'revision': 1, 'seq': 2, 'items': [], 'removed_ids': ['A']}
    page.evaluate('event => window.inlineEvent(event)', old)
    assert card.locator('[data-item-id="A"]').count() == 1
    snapshot = page.evaluate('window.inlineState()')
    snapshot.update(revision=4, last_seq=6, attempt_id='a2', status='completed', outcome='partial')
    for entry in snapshot['plan']['items']:
        entry['status'] = 'completed'
    page.evaluate('snapshot => window.inlineSnapshot(snapshot)', snapshot)
    assert toggle.get_attribute('aria-expanded') == 'true'  # manual choice survives terminal/attempt
    assert card.get_by_text('部分覆盖', exact=True).is_visible()
    assert card.locator('progress').get_attribute('value') == '3'
    late = {**event, 'attempt_id': 'a1', 'revision': 4, 'seq': 7, 'items': [], 'removed_ids': ['A']}
    page.evaluate('event => window.inlineEvent(event)', late)
    assert card.locator('[data-item-id="A"]').count() == 1
    page.evaluate('''snapshot => { const next={...window.inlineState(), ...snapshot}; next.task_id='task'; window.inlineSnapshot(next); }''', {'status': 'failed', 'revision': 5, 'last_seq': 7})
    assert card.get_by_text('研究失败', exact=True).is_visible()
    snapshot.update(task_id='other', status='completed', revision=1, last_seq=1)
    page.evaluate('snapshot => window.inlineTask(snapshot)', snapshot)
    assert toggle.get_attribute('aria-expanded') == 'false'


@pytest.mark.parametrize('variant', ['empty', 'ordinary', 'legacy'])
def test_inline_plan_hidden_without_plan_or_in_ordinary_chat(page, variant):
    conversation = payload()
    turn = conversation['turns'][0]
    if variant == 'empty':
        turn['research_snapshot']['plan']['items'] = []
    elif variant == 'ordinary':
        turn['research_enabled'] = False
    else:
        turn.pop('research_snapshot')
    mock_api(page, conversation)
    assert page.get_by_role('button', name='研究任务').count() == 0
    assert page.locator('.answer-text').is_visible()
