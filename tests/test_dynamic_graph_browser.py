"""Browser UI checks with intercepted APIs; no model/database access."""
import json
import pytest
from tests.support.browser import page

pytestmark=pytest.mark.browser


def graph_routes(page,status='partial'):
    requests=[]
    state={'status':status,'counts':{'entities':2,'assertions':1,'evidence':1}}
    candidate=dict(evidence_id='e',assertion_id='a',review_status='pending_review',subject_name='甲公司',
                   object_name='冷板',predicate='HAS_PRODUCT',quote='甲公司生产冷板。',page='1')
    def handler(route):
        path=route.request.url.split('/graph',1)[1]
        if '/candidates' in path: data={'candidates':[candidate]}
        elif '/review' in path:
            request=json.loads(route.request.post_data)
            requests.append(request)
            candidate['review_status']=request['status'];state['status']='stale'
            data={'review_status':request['status'],'graph_status':'stale'}
        elif route.request.method=='POST':
            requests.append(json.loads(route.request.post_data));state['status']='queued';data=state
        else: data=state
        route.fulfill(status=200,content_type='application/json',body=json.dumps(data))
    page.route('**/api/knowledge/documents/fixture/graph**',handler)
    page.get_by_role('button',name='知识库',exact=True).click()
    page.get_by_role('button',name='测试资料',exact=False).first.click()
    return requests


def test_review_shows_original_and_requires_reason(page):
    from playwright.sync_api import expect
    requests=graph_routes(page)
    section=page.get_by_role('region',name='文档图谱状态')
    expect(section).to_contain_text('部分完成')
    section.get_by_role('button',name='查看实体关系及证据').click()
    expect(section.locator('blockquote')).to_contain_text('甲公司生产冷板。')
    accept=section.get_by_role('button',name='接受',exact=True)
    expect(accept).to_be_disabled()
    section.get_by_label('审核理由').fill('已核对原文和实体身份')
    accept.click()
    expect(section).to_contain_text('审核已保存')
    assert requests[-1]['expected_status']=='pending_review'
    assert requests[-1]['status']=='accepted' and requests[-1]['version']==1


def test_explicit_retry_preserves_document_version_on_narrow_screen(page):
    from playwright.sync_api import expect
    requests=graph_routes(page,status='failed')
    page.set_viewport_size({'width':390,'height':844})
    section=page.get_by_role('region',name='文档图谱状态')
    section.get_by_role('button',name='重试图谱处理').click()
    expect(section).to_contain_text('排队中')
    assert requests==[{'version':1}]
    assert page.locator('body').evaluate('(element) => element.scrollWidth <= window.innerWidth')


def test_list_shows_independent_text_semantic_and_graph_states(page):
    """Text, semantic and graph state are separate columns; graph failure never hides text."""
    from playwright.sync_api import expect
    base=dict(source_type='text',source_url='',filename='',error='',active_version=1,tags=[],
              topic='',company='',created_at='2026-12-13')
    documents=[
        dict(base,document_id='graph-failed',title='图谱失败资料',status='ready',semantic_status='ready',
             graph_service_state='configured',graph_status='failed'),
        dict(base,document_id='graph-partial',title='图谱部分资料',status='ready',semantic_status='not_configured',
             graph_service_state='configured',graph_status='partial'),
        dict(base,document_id='graph-skipped',title='未请求图谱资料',status='ready',semantic_status='not_configured',
             graph_service_state='configured',graph_status='not_requested'),
    ]
    page.route('**/api/knowledge/documents?**',lambda route: route.fulfill(status=200,
        content_type='application/json',body=json.dumps({'documents':documents})))
    page.reload(wait_until='networkidle')
    page.get_by_role('button',name='知识库',exact=True).click()
    first=page.locator('.knowledge-item',has_text='图谱失败资料')
    expect(first).to_contain_text('原文：可检索')
    expect(first).to_contain_text('图谱：失败')
    expect(page.locator('.knowledge-item',has_text='图谱部分资料')).to_contain_text('图谱：部分完成')
    expect(page.locator('.knowledge-item',has_text='未请求图谱资料')).to_contain_text('图谱：未请求')
    page.set_viewport_size({'width':390,'height':844})
    assert page.locator('body').evaluate('(element) => element.scrollWidth <= window.innerWidth')
