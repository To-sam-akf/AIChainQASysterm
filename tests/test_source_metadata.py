"""Original source metadata must survive real PG/semantic adapter conversion."""
import csv
import json

import pytest

from aika import source_metadata as sources
from aika.agent_tools import cards_from_semantic_hits
from aika.postgres_retrieval import PostgresRagIndex
from aika.professional_qa import cards_from_rag_hits
from aika.question_planner import heuristic_plan_question
from aika.semantic_index import SemanticHit
from aika.research_results import encode_result, decode_result


@pytest.fixture(autouse=True)
def registry(tmp_path, monkeypatch):
    path=tmp_path/'reports.csv';chunks=tmp_path/'chunks';chunks.mkdir()
    row={'report_id':'report','kind':'annual','company':'中际旭创','year':'2025',
         'published_at':'2026-03-31','downloaded_at':'2026-05-15T23:11:12+08:00',
         'source_url':'https://example.test/report.pdf','sha256':'a'*64}
    with path.open('w') as stream:
        writer=csv.DictWriter(stream,fieldnames=row.keys());writer.writeheader();writer.writerow(row)
    (chunks/'report.jsonl').write_text(json.dumps({'report_id':'report','chunk_id':'chunk'}))
    monkeypatch.setattr(sources,'REPORTS_FILE',path);monkeypatch.setattr(sources,'CHUNKS_DIR',chunks)
    sources.reports.cache_clear();sources.chunk_reports.cache_clear()
    yield
    sources.reports.cache_clear();sources.chunk_reports.cache_clear()


def test_pg_original_has_registered_time_version_and_url():
    hit=PostgresRagIndex._hit_from_row({'chunk_id':'chunk','report_id':'report','company':'中际旭创',
        'source_title':'2025年年度报告','text':'2025年公司光模块产品业务','source_url':'https://example.test/report.pdf'},'光模块',['光模块'])
    assert hit.published_at=='2026-03-31' and hit.period=='2025'
    assert decode_result(encode_result(hit))==hit
    card=cards_from_rag_hits([hit],heuristic_plan_question('中际旭创2025年产品业务'))[0]
    assert card.version=='a'*64 and card.fetched_at=='2026-05-15T23:11:12+08:00'
    assert card.source_url=='https://example.test/report.pdf'
    from aika.research_plan import supports_cell
    from aika.research_state import CoverageCell
    from dataclasses import replace
    plan=heuristic_plan_question('中际旭创2025年产品业务')
    cell=CoverageCell(key='business',company='中际旭创',period='2025',dimension='business',coverage='rag',condition='产品业务原文')
    assert supports_cell(card,cell,plan,'2026-05-15')
    assert not supports_cell(replace(card,published_at=''),cell,plan,'2026-05-15')


def test_semantic_original_binds_same_registered_source():
    hit=SemanticHit(doc_id='rag:chunk',kind='rag',title='年报',text='光模块业务',score=.8,company='中际旭创',ref_id='chunk')
    assert decode_result(encode_result(hit))==hit
    card=cards_from_semantic_hits([hit],heuristic_plan_question('中际旭创2025年产品业务'))[0]
    assert card.report_id=='report' and card.chunk_id=='chunk'
    assert card.published_at=='2026-03-31' and card.period=='2025' and card.version=='a'*64
    assert card.source_url=='https://example.test/report.pdf' and card.fetched_at


def test_unknown_conflicting_or_unlocated_sources_remain_unknown():
    assert sources.source_metadata(report_id='unknown')=={}
    assert sources.source_metadata(report_id='report',company='另一公司')=={}
    assert sources.source_metadata(report_id='report',source_url='https://other.test/report.pdf')=={}
    hit=SemanticHit(doc_id='rag:unknown',kind='rag',title='2025年年报',text='2026-01-01',score=.8,ref_id='unknown')
    card=cards_from_semantic_hits([hit],heuristic_plan_question('产品业务'))[0]
    assert not card.published_at and not card.version


def test_duplicate_chunk_identity_is_not_guessed(tmp_path):
    rows=sources.reports();rows['other']={**rows['report'],'report_id':'other'}
    (sources.CHUNKS_DIR/'other.jsonl').write_text(json.dumps({'report_id':'other','chunk_id':'chunk'}))
    sources.chunk_reports.cache_clear()
    assert sources.source_metadata(chunk_id='chunk')=={}
