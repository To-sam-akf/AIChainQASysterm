"""Shared raw_metrics fixtures and helpers; no collected tests."""
from aika.rag_index import RagHit


TABLE = """### 公司研发投入情况
| 项目 | 2025年 | 2024年 |
|---|---|---|
| 研发投入金额（万元） | 12,345.67 | 10,000.00 |
| 研发投入占营业收入比例 | 2.35% | 3.15% |
| 研发投入资本化的金额（万元） | 678.90 | 500.00 |
"""


def raw_hit(text=TABLE, company="浪潮信息"):
    return RagHit(chunk_id="chunk-table", report_id="report", source_title="2025年报", source_tier="1",
                  source_type="annual_report", page="15", section="研发投入", content_type="table", table_id="table-1",
                  company=company, text=text, snippet="公司研发投入情况 | 研发投入金额（万元） | 12,345...", score=10)
