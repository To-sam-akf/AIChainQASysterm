"""Shared comparison fixtures and helpers; no collected tests."""
from aika.rag_index import RagHit


def hit(company, text, source='2025年年度报告', source_type='annual_report'):
    return RagHit(chunk_id=company+text[:6], report_id='report', company=company,
                  source_title=source, source_type=source_type, source_tier='1', page='11',
                  section='主营业务', content_type='text', table_id='', text=text, snippet=text[:10], score=10)
