"""Seal independently labelled correctness fixtures before formal timing."""
import hashlib
import json
from pathlib import Path
import sys


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main(root):
    index = {}
    for name in ['fixtures/synthetic', 'fixtures/historical-defect']:
        index[name] = {str(p.relative_to(root / name)): {
            'bytes': p.stat().st_size, 'sha256': digest(p)}
            for p in sorted((root / name).rglob('*')) if p.is_file()}
        assert index[name], ('missing fixture', name)
    path = root / 'fixture-index.json'
    checksum = root / 'fixture-index.sha256'
    if path.exists():
        assert json.loads(path.read_text()) == index
        assert checksum.read_text().split()[0] == digest(path)
    else:
        path.write_text(json.dumps(index, ensure_ascii=False, indent=2) + '\n')
        checksum.write_text(digest(path) + '  fixture-index.json\n')
    for name in index:
        for p in (root / name).rglob('*'):
            p.chmod(0o555 if p.is_dir() else 0o444)
        (root / name).chmod(0o555)
    path.chmod(0o444)
    checksum.chmod(0o444)
    print(json.dumps({'passed': True, 'fixture_index_sha256': digest(path),
                      'freezer_sha256': digest(Path(__file__))}))


if __name__ == '__main__':
    main(Path(sys.argv[1]))
