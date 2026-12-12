"""Independent acceptance of P7 sample counts, single-variable fixtures and I/O census."""
import csv
import hashlib
import json
from collections import Counter
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from aika.research_state import ResearchState
from aika.research_workspace import ResearchWorkspace, decode_json, encode_json

results = Path(__file__).parent/'results'
verification = json.loads((results/'verification.json').read_bytes())
root = Path(verification['atomic_target']).parents[1]
source = Path('/tmp/aika-stream-perf-yUs0ZU/p3-fixture/seed')
meta = json.loads(Path('/tmp/aika-stream-perf-yUs0ZU/p3-fixture/fixture.json').read_bytes())
seed = decode_json((source/f"conversation_{meta['conversation_id']}.json").read_bytes())
base = seed['turns'][0]['research']
samples = list(csv.DictReader((results/'samples.csv').open()))
census = list(csv.DictReader((results/'micro-census.csv').open()))
assert len(samples) == 290 and len(census) == 29
counts = Counter((r['fixture'], r['operation']) for r in samples)
assert len(counts) == 29 and set(counts.values()) == {10}
for key in counts:
    rows = [r for r in samples if (r['fixture'],r['operation']) == key]
    assert sorted(int(r['repeat']) for r in rows) == list(range(1,11))
    assert all(int(r['end_ns'])-int(r['start_ns']) == int(r['wall_ns']) > 0 for r in rows)
fixtures = json.loads((results/'fixtures.json').read_bytes())
for f in fixtures:
    name = f['fixture']
    path = source/f"conversation_{meta['conversation_id']}.json" if name=='fixed' else root/(name+'.json')
    blob = path.read_bytes(); payload = decode_json(blob); state = payload['turns'][0]['research']
    assert hashlib.sha256(blob).hexdigest() == f['session_sha256']
    assert hashlib.sha256(encode_json(state)).hexdigest() == f['state_sha256']
    ResearchState.model_validate(state)
    if name.startswith('events'):
        assert state == base
        assert payload['turns'][0]['events'][:1383] == seed['turns'][0]['events']
    elif name.startswith('objects'):
        assert payload['turns'][0]['events'] == seed['turns'][0]['events']
        retained = dict(state); retained['manifest'] = base['manifest']
        assert retained == base
        assert all(state['manifest'][k] == v for k,v in base['manifest'].items())
    workspace = ResearchWorkspace(root/'synthetic' if name.startswith('objects') else source)
    workspace.verify(ResearchState.model_validate(state))
    row = next(r for r in census if r['fixture']==name and r['operation']=='workspace_verify')
    assert int(row['verify']) == 1 and int(row['object_reads']) == int(row['file_reads']) == f['unique_objects']
    assert int(row['file_read_bytes']) == f['verify_bytes']
historical = json.loads((results/'historical-closure-verification.json').read_bytes())
checked = 0
for row in csv.DictReader((results/'counters.csv').open()):
    case = Path('/tmp/aika-stream-perf-yUs0ZU/runs')/row['phase']/row['run_id']/'conversations'
    state = decode_json((case/f"conversation_{meta['conversation_id']}.json").read_bytes())['turns'][0]['research']
    assert state['manifest'] == base['manifest']
    ResearchWorkspace(case).verify(ResearchState.model_validate(state))
    checked += 1
assert checked == historical['cases'] == 30 and historical['passed']
assert verification['guard_denied'] == {} and verification['source_after_unchanged']
print('PASS: 290 timings / 29 operations; seven valid state+object closures; isolated event/object axes; I/O census; source hashes; 30 historical closures; atomic sync checks in execution verification.')
