"""Request-before-send quotas for the isolated P16 run, including retries."""
from contextlib import contextmanager
import fcntl
import json
import os
from pathlib import Path
import time
from unittest.mock import patch
from uuid import uuid4


class BudgetExceeded(RuntimeError):
    pass


class PhysicalBudget:
    def __init__(self, config_path, ledger_path):
        self.config = json.loads(Path(config_path).read_text())
        self.ledger = Path(ledger_path)

    def reserve(self, kind, payload):
        # UTF-8 serialized text bytes provide a deliberately loose input bound.
        # Only text messages/inputs are admitted, with an extra framing reserve.
        if payload.get('tools') or payload.get('tool_choice') or payload.get('functions'):
            raise BudgetExceeded('Tools require a separately priced budget')
        content = payload.get('messages') if kind == 'model' else payload.get('input')
        if kind == 'model':
            if not isinstance(content, list) or any(not isinstance(m.get('content'), str) for m in content):
                raise BudgetExceeded('Only text chat is admitted')
        elif not isinstance(content, (str, list)) or isinstance(content, list) and any(not isinstance(t, str) for t in content):
            raise BudgetExceeded('Only text embedding inputs are admitted')
        output = payload.get('max_tokens', 0) if kind == 'model' else 0
        if kind == 'model' and (type(output) is not int or output <= 0):
            raise BudgetExceeded('Missing finite output limit')
        tokens = len(json.dumps(content, ensure_ascii=False).encode()) + 4096 + output
        cost_micros = tokens * self.config['reserved_cny_micros_per_token']
        identity = uuid4().hex
        with self.ledger.open('r+b') as stream:
            fcntl.flock(stream, fcntl.LOCK_EX)
            stream.seek(0)
            raw = stream.read()
            baseline = self.config.get('continuation', {}).get('ledger_baseline')
            if baseline:
                import hashlib
                prefix = raw[:baseline['bytes']]
                if len(prefix) != baseline['bytes'] or hashlib.sha256(prefix).hexdigest() != baseline['sha256']:
                    raise BudgetExceeded('Inherited ledger prefix changed')
            if raw and not raw.endswith(b'\n'):
                raise BudgetExceeded('Torn physical ledger')
            rows = [json.loads(line) for line in raw.splitlines()]
            reserved = [r for r in rows if r['event'] == 'reserved']
            known = {}
            for record in rows:
                usage = record.get('usage')
                if record['event'] == 'usage' and isinstance(usage, dict):
                    total = usage.get('total_tokens')
                    if type(total) is int and total >= 0:
                        if record['id'] in known and known[record['id']] != total:
                            raise BudgetExceeded('Conflicting provider usage receipts')
                        known[record['id']] = total
            held_tokens = 0
            for reservation in reserved:
                held = known.get(reservation['id'], reservation['reserved_tokens'])
                if held > reservation['reserved_tokens']:
                    raise BudgetExceeded('Provider usage exceeded the reserved bound')
                held_tokens += held
            if time.time() >= self.config['deadline_unix']:
                raise BudgetExceeded('Run deadline reached')
            if sum(r['kind'] == kind for r in reserved) >= self.config['request_limits'][kind]:
                raise BudgetExceeded('Physical request count reached')
            if tokens + held_tokens > self.config['max_reserved_tokens']:
                raise BudgetExceeded('Reserved token limit reached')
            if cost_micros + held_tokens * self.config['reserved_cny_micros_per_token'] > self.config['max_cost_micros']:
                raise BudgetExceeded('Reserved fee limit reached')
            row = dict(event='reserved', id=identity, kind=kind, at_ns=time.monotonic_ns(),
                       reserved_tokens=tokens, reserved_cost_micros=cost_micros)
            stream.seek(0, 2)
            stream.write((json.dumps(row) + '\n').encode())
            stream.flush()
            os.fsync(stream.fileno())
        return row

    def record(self, row):
        with self.ledger.open('r+b') as stream:
            fcntl.flock(stream, fcntl.LOCK_EX)
            stream.seek(0, 2)
            stream.write((json.dumps(row) + '\n').encode())
            stream.flush()
            os.fsync(stream.fileno())

    @contextmanager
    def intercept(self, targets, observe):
        import requests
        original = requests.sessions.Session.send
        budget = self

        def send(session, request, **kwargs):
            if request.method != 'POST' or request.url not in targets:
                raise BudgetExceeded('Provider URL/method outside frozen allowlist')
            adapter = session.get_adapter(request.url)
            if adapter.max_retries.total not in (0, False):
                raise BudgetExceeded('Adapter retries must be individually intercepted')
            kind = targets[request.url]
            payload = json.loads(request.body)
            if payload.get('model') != budget.config['models'][kind]:
                raise BudgetExceeded('Provider model changed')
            row = budget.reserve(kind, payload)
            kwargs['allow_redirects'] = False
            try:
                response = original(session, request, **kwargs)
                budget.record(dict(event='headers', id=row['id'], status=response.status_code,
                                   at_ns=time.monotonic_ns()))
                if kwargs.get('stream'):
                    original_lines = response.iter_lines
                    def lines(*args, **options):
                        for line in original_lines(*args, **options):
                            text = line.decode('utf-8') if isinstance(line, bytes) else line
                            if text.startswith('data:') and text[5:].strip() != '[DONE]':
                                parsed = json.loads(text[5:])
                                if parsed.get('usage'):
                                    budget.record(dict(event='usage', id=row['id'], usage=parsed['usage']))
                            observe(dict(event='provider_line', id=row['id'], kind=kind,
                                         at_ns=time.monotonic_ns(), line=line.decode('utf-8') if isinstance(line, bytes) else line))
                            yield line
                    response.iter_lines = lines
                else:
                    try:
                        usage = response.json().get('usage')
                    except (ValueError, AttributeError):
                        usage = None
                    budget.record(dict(event='usage', id=row['id'], usage=usage or 'unknown'))
                return response
            except BaseException:
                budget.record(dict(event='unknown', id=row['id']))
                raise
        with patch.object(requests.sessions.Session, 'send', send):
            yield
