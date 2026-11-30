"""Read-only r03 audit; no inference, HTTP or shared database access.

This supplements, and does not turn failures of historical validators into PASS.
"""
import hashlib
import json
from pathlib import Path
import re
import sqlite3
import subprocess

ROOT = Path(__file__).resolve().parents[4]
OUT = Path(__file__).resolve().parent
CHANGED = {
    'docs/hr03/current.json', 'docs/project-tracking/features.json',
    'docs/project-tracking/HANDOFF.md', 'docs/project-tracking/PROGRESS.md',
    'docs/project-tracking/DECISIONS.md',
}


def local(name):
    path = (ROOT / name).resolve()
    assert path.is_relative_to(ROOT), name
    return path


def read(name):
    return json.loads(local(name).read_text())


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    baseline = read('docs/hr03/rounds/r03/baseline-before.json')
    changed = {n for n, h in baseline['files'].items() if sha(local(n)) != h}
    assert changed == CHANGED, changed
    features = read('docs/project-tracking/features.json')
    previous = baseline['features_before']
    assert {k: v for k, v in features.items() if k != 'tasks'} == {
        k: v for k, v in previous.items() if k != 'tasks'}
    assert [t for t in features['tasks'] if t['id'] != 'HR-03'] == [
        t for t in previous['tasks'] if t['id'] != 'HR-03']
    tasks = {t['id']: t for t in features['tasks']}
    assert tasks['HR-03']['status'] == 'done'
    assert tasks['HR-03']['history'] == ['planned', 'in_progress', 'done']
    assert tasks['HR-04']['status'] == 'planned'
    current = read('docs/hr03/current.json')
    assert current['status'] == 'done'
    assert current['review_status'] == 'user_accepted_independent_review_waived'
    assert current['formal_experiment_baseline'] is False
    assert current['next_stage_started'] is False
    acceptance = read('docs/hr03/rounds/r03/acceptance.json')
    assert acceptance['independent_review'] == 'waived_by_user'
    for name, expected in acceptance['evidence_sha256'].items():
        assert sha(local(name)) == expected, name

    # Recheck required original sources and approval bytes, without the old
    # assertion that an optional, uncredited PDF must remain absent forever.
    requests = read('docs/hr01/rounds/r04/download-request.json')
    assert len(requests) == 9
    for item in requests:
        assert sha(local(item['local_path'])) == item['sha256']
    evidence = read('docs/hr01/rounds/r04/evidence.json')['evidence']
    checked = 0
    for item in evidence:
        if item['evidence_id'] == 'E17':
            continue  # Not newly credited or semantically reviewed here.
        check = item['original_check']
        page = local(check['extracted_path']).read_text().split('\f')[check['page_index_0based']]
        assert hashlib.sha256(page.encode()).hexdigest() == check['page_text_sha256']
        assert page[check['char_start']:check['char_end']] == check['actual_quote']
        assert sha(local(check['page_image'])) == check['page_image_sha256']
        checked += 1
    assert checked == 23
    approval = read('docs/hr01/rounds/r03/user-approval.json')
    assert approval['accepted_case_count'] == 10
    assert sha(local(approval['bound_scope_manifest'])) == approval['bound_scope_sha256']
    for name, expected in read(approval['bound_scope_manifest'])['files'].items():
        assert sha(local(name)) == expected
    adjudication = read('docs/hr01/rounds/r05/user-adjudication.json')
    assert adjudication['source_unit_explicit'] is False
    assert adjudication['accepted_amount_unit'] == '人民币元'
    assert sha(local('docs/hr01/rounds/r05/cases.jsonl')) == adjudication['result_cases_file_sha256']

    trace = read('docs/hr03/preflight/full-r02-v1.json')
    assert trace['status'] == 'ok' and trace['total_calls'] == 5
    assert [c['channel'] for c in trace['calls']] == ['B', 'V', 'H', 'V', 'G']
    assert len(trace['evidence']) == 3
    assert len(json.dumps(trace['evidence'], ensure_ascii=False, separators=(',', ':')).encode()) == trace['context_bytes'] == 11760
    corpus = local('docs/hr03/runtime/corpus-v3.sqlite')
    with sqlite3.connect(corpus.as_uri() + '?mode=ro', uri=True) as db:
        for page in trace['evidence']:
            source = json.loads(db.execute('SELECT body FROM pages WHERE chunk_id=?', (page['chunk_id'],)).fetchone()[0])
            assert page == source
    assert trace['hypothetical_passage']['text'] not in json.dumps(trace['evidence'], ensure_ascii=False)

    docs = [ROOT / p for p in CHANGED if p.endswith('.md')]
    docs += [ROOT/'docs/project-tracking/HR-04-contract.md', *OUT.glob('*.md')]
    for doc in docs:
        text = doc.read_text()
        assert text.endswith('\n') and all(s == s.rstrip() for s in text.splitlines()), str(doc)
        for target in re.findall(r'\[[^\]]+\]\(([^)]+)\)', text):
            if '://' not in target and not target.startswith('#'):
                assert (doc.parent/target.split('#')[0]).resolve().is_relative_to(ROOT)
                assert (doc.parent/target.split('#')[0]).exists(), (doc, target)
    for path in OUT.rglob('*'):
        if path.is_file() and path.suffix in {'.md', '.py', '.json'}:
            text = path.read_text()
            assert text.endswith('\n') and all(s == s.rstrip() for s in text.splitlines()), str(path)
    assert subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT).decode().strip() == baseline['head']
    assert subprocess.check_output(['git', 'branch', '--show-current'], cwd=ROOT).decode().strip() == baseline['branch']
    print(json.dumps({'status': 'PASS_R03_LIMITED_ACCEPTANCE_AND_PRESERVATION_AUDIT',
        'baseline_files': len(baseline['files']), 'changed_existing_files': sorted(changed),
        'required_pdf_hashes': 9, 'source_anchors': checked, 'trace_pages': 3,
        'other_tasks_and_workstreams_unchanged': True,
        'limits': 'Supplemental source/approval/hash/state audit only; original HR01 regression still failed on optional E17 existence. No new E17 review, inference, scoring or independent review.'},
        ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
