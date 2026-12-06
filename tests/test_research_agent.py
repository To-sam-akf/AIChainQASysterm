from aika.professional_qa import EvidenceCard
from aika.question_planner import heuristic_plan_question
from aika.research_outputs import build_research_outputs


def test_research_outputs_include_report_table_risks_and_gaps() -> None:
    plan = heuristic_plan_question("中际旭创和新易盛在光模块业务上的差异、风险和跟踪指标是什么？")
    cards = [
        EvidenceCard(
            citation_id="E1",
            kind="claim",
            title="中际旭创 光模块 company_exposure",
            evidence="中际旭创 对 光模块 的公司敞口为 core：拥有高速光模块产品。",
            claim_id="c1",
            company="中际旭创",
            topic="光模块",
            claim_type="company_exposure",
            exposure_level="core",
            source="年报",
        ),
        EvidenceCard(
            citation_id="E2",
            kind="claim",
            title="新易盛 光模块 company_exposure",
            evidence="新易盛 对 光模块 的公司敞口为 direct：布局高速光模块。",
            claim_id="c2",
            company="新易盛",
            topic="光模块",
            claim_type="company_exposure",
            exposure_level="direct",
            source="年报",
        ),
        EvidenceCard(
            citation_id="E3",
            kind="claim",
            title="光模块 risk",
            evidence="光模块业务可能面临客户需求不及预期和价格竞争风险。",
            claim_id="c3",
            company="中际旭创",
            topic="光模块",
            claim_type="risk",
            source="年报",
        ),
    ]

    outputs = build_research_outputs(
        question=plan.question,
        plan=plan,
        evidence_cards=cards,
        graph_records=[],
        verification={"status": "pass", "checks": {}},
    )

    assert outputs["report"]["report_type"] == "industry_research_report"
    assert "分析报告" in outputs["report"]["title"]
    assert outputs["meta"]["coverage"]["direct_claim_ratio"] > 0.25
    section_titles = [section["title"] for section in outputs["report"]["sections"]]
    assert section_titles[:4] == ["一页结论", "证据覆盖审计", "核心判断", "证据缺口"]
    assert section_titles[-2:] == ["证据摘要", "证据附录"]
    assert "证据索引" not in section_titles
    assert "## 一页结论" in outputs["report"]["markdown"]
    assert "## 证据覆盖审计" in outputs["report"]["markdown"]
    assert "## 证据附录" in outputs["report"]["markdown"]
    assert outputs["verification"]["status"] == "pass"
    assert len(outputs["company_compare_table"]["rows"]) == 2
    assert outputs["risk_checklist"][0]["priority"] == "高"
    assert any("领先指标" in row["gap"] for row in outputs["evidence_gaps"])


def test_low_coverage_report_is_downgraded_to_evidence_audit() -> None:
    plan = heuristic_plan_question("液冷产业链有哪些上市公司？")
    cards = [
        EvidenceCard(
            citation_id="E1",
            kind="claim",
            title="液冷 risk",
            evidence="液冷部署存在成本和交付节奏不确定性。",
            claim_id="c1",
            company="英维克",
            topic="液冷",
            claim_type="risk",
            source="测试报告",
        )
    ]

    outputs = build_research_outputs(
        question=plan.question,
        plan=plan,
        evidence_cards=cards,
        graph_records=[],
        verification={"status": "warn", "checks": {"unsupported_terms": ["完整产业链排序"]}},
    )

    report = outputs["report"]
    assert report["report_type"] == "evidence_coverage_audit"
    assert "证据覆盖审计报告" in report["title"]
    assert "深度研究报告" not in report["title"]
    assert "覆盖审计提醒" in report["markdown"]
    assert "当前证据只能支持" in report["markdown"]


def test_research_outputs_merge_verification_gaps_and_conflicts() -> None:
    plan = heuristic_plan_question("英维克液冷业务主要风险是什么？")
    cards = [
        EvidenceCard(
            citation_id="E1",
            kind="claim",
            title="英维克 液冷 company_exposure",
            evidence="英维克液冷业务受益于高功率密度需求提升。",
            claim_id="c1",
            company="英维克",
            topic="液冷",
            claim_type="company_exposure",
            exposure_level="core",
            source="年报",
        )
    ]
    verification = {
        "status": "fail",
        "checks": {},
        "evidence_gaps": [{"gap": "缺少明确风险、反证或不确定性证据。", "priority": "高"}],
        "conflict_groups": [{"conflict_group_id": "conflict_1"}],
    }

    outputs = build_research_outputs(
        question=plan.question,
        plan=plan,
        evidence_cards=cards,
        graph_records=[],
        verification=verification,
    )

    assert outputs["verification"]["status"] == "fail"
    assert outputs["meta"]["conflict_group_count"] == 1
    assert any(row["gap"] == "缺少明确风险、反证或不确定性证据。" for row in outputs["evidence_gaps"])


def test_research_outputs_module_is_the_single_implementation() -> None:
    import aika.research_agent as legacy
    import aika.research_outputs as outputs
    from aika.agents.research_agent import ResearchAgent

    assert outputs.build_research_outputs.__module__ == "aika.research_outputs"
    assert ResearchAgent.__module__ == "aika.agents.research_agent"
    for name in legacy.__all__:
        assert getattr(legacy, name) is getattr(outputs, name)
