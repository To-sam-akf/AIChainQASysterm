"""HR-03 isolated source retrieval. No gold annotations are runtime inputs."""
import hashlib
from pathlib import Path

RUNTIME_VERSION = 'hr03_v2'


def runtime_code_sha256():
    """Stable hash of the runtime Python sources, recorded in every trace."""
    digest = hashlib.sha256()
    for path in sorted(Path(__file__).resolve().parent.glob('*.py')):
        digest.update(path.name.encode('utf-8'))
        digest.update(b'\x00')
        digest.update(path.read_bytes())
        digest.update(b'\x00')
    return digest.hexdigest()
