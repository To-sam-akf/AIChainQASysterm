"""Download exactly the nine authorized public PDFs. Never overwrite originals.

Run: python3 -B docs/hr01/rounds/r04/download.py
Uses curl; records every attempt including network failures. No credentials.
"""
from concurrent.futures import ThreadPoolExecutor
import datetime
import hashlib
import json
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[4]
OUT = Path(__file__).resolve().parent


def now():
    return datetime.datetime.now(datetime.timezone.utc).isoformat()


def download(m):
    target = ROOT / m['local_path']
    assert target.resolve().is_relative_to(ROOT)
    rid = m['report_id']
    logs = OUT / 'downloads'
    logs.mkdir(exist_ok=True)
    prior = sorted(logs.glob(rid + '.attempt*.json'))
    index = len(prior) + 1
    prefix = logs / (rid + f'.attempt{index}')
    if target.exists():
        raw = target.read_bytes()
        record = dict(report_id=rid, status='existing_file_preserved', observed_at_utc=now(),
                      path=m['local_path'], actual_sha256=hashlib.sha256(raw).hexdigest(),
                      historical_sha256=m['sha256'], bytes=len(raw))
    else:
        tmp = prefix.with_suffix(prefix.suffix + '.part')
        headers = prefix.with_suffix(prefix.suffix + '.headers.txt')
        argv = ['curl', '--fail', '--location', '--connect-timeout', '15', '--max-time', '90',
                '--user-agent', 'AIKA-HR01-source-verification/1.0',
                '--dump-header', str(headers), '--output', str(tmp),
                '--write-out', '%{http_code}\n%{url_effective}\n%{content_type}\n%{size_download}\n',
                m['pdf_url']]
        start = now()
        r = subprocess.run(argv, capture_output=True, text=True)
        record = dict(report_id=rid, argv=argv, started_at_utc=start, completed_at_utc=now(),
                      exit_code=r.returncode, stdout=r.stdout, stderr=r.stderr,
                      historical_sha256=m['sha256'], url=m['pdf_url'], path=m['local_path'])
        if r.returncode == 0 and tmp.is_file() and tmp.read_bytes().startswith(b'%PDF-'):
            raw = tmp.read_bytes()
            record.update(status='downloaded_pdf', actual_sha256=hashlib.sha256(raw).hexdigest(), bytes=len(raw))
            record['historical_hash_matches'] = record['actual_sha256'] == m['sha256']
            target.parent.mkdir(parents=True, exist_ok=True)
            # Exclusive create protects a concurrently provided file.
            with target.open('xb') as f:
                f.write(raw)
            # Preserve the attempt payload in the round alongside download provenance.
        else:
            record['status'] = 'failed_network_or_non_pdf'
    prefix.with_suffix(prefix.suffix + '.json').write_text(json.dumps(record, ensure_ascii=False, indent=2) + '\n')
    return {k:v for k,v in record.items() if k in {'report_id','status','actual_sha256','historical_hash_matches','exit_code','bytes'}}


def main():
    assert Path.cwd().resolve() == ROOT
    request = json.loads((OUT / 'download-request.json').read_text())
    assert len(request) == 9
    with ThreadPoolExecutor(max_workers=3) as pool:
        result = list(pool.map(download, request))
    print(json.dumps(result, ensure_ascii=False, indent=2))
    raise SystemExit(0 if all(r['status'] in {'downloaded_pdf','existing_file_preserved'} for r in result) else 1)


if __name__ == '__main__':
    main()
