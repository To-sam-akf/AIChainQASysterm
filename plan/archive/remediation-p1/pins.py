"""New code identity, immutable historical input and original integrity gates."""
import hashlib
import json
from pathlib import Path


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def verify(root):
    root = Path(root)
    assert sha(root / 'config.json') == (root / 'config.sha256').read_text().split()[0], 'config drift'
    cfg = json.loads((root / 'config.json').read_text())
    assert cfg['allowed_business_code_changes'] == [], 'baseline cannot authorize business changes'
    assert not any(cfg['switches'].values()), 'baseline optimization switch enabled'
    for name, expected in cfg['code_sha256'].items():
        assert sha(Path(cfg['repo']) / name) == expected, ('application code drift', name)
    for name, expected in cfg['scripts_sha256'].items():
        assert sha(root / name) == expected, ('driver code drift', name)
    for filename, key in [('originals.json', 'originals_manifest_sha256'),
                          ('backup-manifest.json', 'backup_manifest_sha256'),
                          ('history-before.json', 'historical_manifest_sha256'),
                          ('p3-fixture/fixture.json', 'fixture_json_sha256')]:
        assert sha(root / filename) == cfg[key], ('manifest drift', filename)
    for name, info in json.loads((root / 'originals.json').read_text()).items():
        assert sha(name) == info['sha256'], ('original drift', name)
    return cfg
