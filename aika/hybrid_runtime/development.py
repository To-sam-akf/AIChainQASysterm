"""Explicit DeepSeek development requests with a durable stage budget.

No application config, annotation, or database modules are imported here.
"""
from dataclasses import dataclass, field
import datetime
import fcntl
import json
import os
from pathlib import Path
import shlex
import time
import urllib.request


def now():
    return datetime.datetime.now(datetime.timezone.utc).isoformat()


@dataclass(frozen=True)
class DeepSeekSettings:
    key: str = field(repr=False)
    base: str = 'https://api.deepseek.com'
    model: str = 'deepseek-v4-pro'

    @classmethod
    def from_dotenv(cls, path):
        # Read only the two credentials/endpoint fields used by this provider.
        values = {}
        for line in Path(path).read_text().splitlines():
            name, sep, raw = line.strip().removeprefix('export ').partition('=')
            name = name.strip()
            if sep and name in {'LLM_API_KEY', 'LLM_BASE_URL'}:
                if name in values:
                    raise ValueError('duplicate DeepSeek connection field')
                parts = shlex.split(raw, comments=True)
                if len(parts) != 1:
                    raise ValueError('invalid DeepSeek connection field')
                values[name] = parts[0]
        key = values.get('LLM_API_KEY', '')
        base = values.get('LLM_BASE_URL', '').rstrip('/')
        if base in {'https://api.deepseek.com/v1', 'https://api.deepseek.com/anthropic'}:
            base = 'https://api.deepseek.com'
        if base != 'https://api.deepseek.com' or not key or key.casefold() in {'replace-me', 'changeme'}:
            raise ValueError('explicit official DeepSeek connection required')
        if any(c.isspace() for c in key):
            raise ValueError('invalid credential format')
        return cls(key=key, base=base)


class StageBudget:
    """Append-only attempts; failures retain the full conservative reservation."""
    def __init__(self, path, *, cap_usd=1.0, report_usd=0.1, max_requests=8,
                 input_price=1.32, output_price=3.96):
        self.path = Path(path)
        self.cap, self.report, self.max_requests = cap_usd, report_usd, max_requests
        self.input_price, self.output_price = input_price, output_price
        if not (0 < report_usd <= cap_usd and max_requests > 0):
            raise ValueError('invalid stage budget')

    def cost(self, prompt, completion):
        return (prompt * self.input_price + completion * self.output_price) / 1_000_000

    def _append(self, stream, row):
        stream.seek(0, 2)
        stream.write(json.dumps(row, ensure_ascii=False) + '\n')
        stream.flush()
        os.fsync(stream.fileno())

    def reserve(self, job_id, prompt_bytes, max_tokens):
        if not 0 < prompt_bytes <= 4096 or not 0 < max_tokens <= 512:
            raise ValueError('request exceeds authorized token/input bounds')
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open('a+') as stream:
            fcntl.flock(stream, fcntl.LOCK_EX)
            stream.seek(0)
            rows = [json.loads(s) for s in stream if s.strip()]
            attempts = [r for r in rows if r['event'] == 'reserved']
            if any(r['job_id'] == job_id for r in attempts):
                raise ValueError('attempt already reserved; no automatic retry')
            if len(attempts) >= self.max_requests:
                raise ValueError('stage request limit exhausted')
            # Keep every reservation charged at its conservative bound even after
            # success; the stage cannot gain extra request allowance from savings.
            reserved = sum(r['reserved_usd'] for r in attempts)
            amount = self.cost(prompt_bytes + 1024, max_tokens)
            if reserved + amount > self.cap:
                raise ValueError('stage cost cap would be exceeded')
            if reserved + amount >= self.report:
                raise ValueError('report threshold reached; report before further requests')
            row = {'event': 'reserved', 'job_id': job_id, 'reservation': len(attempts) + 1,
                   'at_utc': now(), 'prompt_bytes': prompt_bytes, 'max_tokens': max_tokens,
                   'input_token_bound': prompt_bytes + 1024, 'reserved_usd': amount}
            self._append(stream, row)
        return row

    def finish(self, reservation, metadata):
        row = {'event': 'finished', 'job_id': reservation['job_id'],
               'reservation': reservation['reservation'], 'at_utc': now(), **metadata}
        with self.path.open('a+') as stream:
            fcntl.flock(stream, fcntl.LOCK_EX)
            self._append(stream, row)


class DevelopmentHyDE:
    """One bounded request per selected job; no retry or generated-text evidence."""
    def __init__(self, settings, budget, *, max_tokens=512, timeout=45):
        if max_tokens != 512 or timeout != 45:
            raise ValueError('unexpected authorized development settings')
        self.settings, self.budget = settings, budget
        self.max_tokens, self.timeout = max_tokens, timeout
        self.job_id = None
        self.last_metadata = self.last_usage = None
        self.identity = {'backend': 'DeepSeek OpenAI-compatible HTTP', 'model': settings.model,
                         'max_tokens': max_tokens, 'thinking': False, 'retries': 0}

    def generate(self, question):
        self.last_metadata = self.last_usage = None
        if not self.job_id:
            raise ValueError('explicit job ID required')
        messages = [{'role': 'system', 'content': '生成一段用于检索的中文假想资料，最多160字。仅扩展问题的术语与可能的描述；这是未经证实的假设，不得声称查阅资料，不给投资建议。'},
                    {'role': 'user', 'content': question}]
        prompt_bytes = len(json.dumps(messages, ensure_ascii=False).encode())
        reservation = self.budget.reserve(self.job_id, prompt_bytes, self.max_tokens)
        payload = {'model': self.settings.model, 'messages': messages, 'max_tokens': self.max_tokens,
                   'thinking': {'type': 'disabled'}, 'temperature': 0, 'stream': False}
        request = urllib.request.Request(self.settings.base + '/chat/completions',
            data=json.dumps(payload).encode(), headers={'Content-Type': 'application/json',
            'Authorization': 'Bearer ' + self.settings.key})
        start = time.monotonic()
        metadata = {'reservation': reservation['reservation'], 'job_id': self.job_id,
                    'requested_model': self.settings.model, 'prompt_bytes': prompt_bytes,
                    'requested_max_tokens': self.max_tokens, 'thinking': False,
                    'actual_billed_usd': None, 'reserved_usd': reservation['reserved_usd']}
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                result = json.load(response)
            usage = result.get('usage')
            choice = result['choices'][0]
            text = choice['message']['content']
            metadata.update(usage=usage, returned_model=result.get('model'),
                            finish_reason=choice.get('finish_reason'), http_status=200)
            if not isinstance(text, str) or not text.strip() or result.get('model') != self.settings.model:
                raise ValueError('invalid model response')
            if not isinstance(usage, dict) or not all(type(usage.get(k)) is int and usage[k] >= 0
                                                      for k in ('prompt_tokens', 'completion_tokens')):
                raise ValueError('usage missing; stop further paid tasks')
            if usage['prompt_tokens'] > reservation['input_token_bound'] or usage['completion_tokens'] > self.max_tokens:
                raise ValueError('service usage exceeded reservation bound')
            metadata.update(status='completed', estimated_usd=self.budget.cost(
                usage['prompt_tokens'], usage['completion_tokens']))
            self.last_usage = usage
            return {'text': text, **metadata}
        except Exception as exc:
            # Do not persist exception text or response bodies: they may echo credentials.
            metadata.update(status='failed', error_type=type(exc).__name__,
                            http_status=getattr(exc, 'code', metadata.get('http_status')))
            raise RuntimeError('bounded DeepSeek attempt failed') from None
        finally:
            metadata['elapsed_seconds'] = time.monotonic() - start
            self.last_metadata = metadata
            self.last_usage = metadata.get('usage')
            self.budget.finish(reservation, metadata)
