"""Read-only DeepSeek auth diagnosis. Never prints or persists the API key.

Default mode is local-only (no network). --probe-models performs one GET /models
request with no model tokens; it is never run automatically.
"""
import argparse
import json
import os
import urllib.request


def bucket(value):
    if not value:
        return 'absent'
    if len(value) < 20:
        return 'under_20'
    if len(value) <= 80:
        return '20_to_80'
    return 'over_80'


def prefix_category(value):
    if not value:
        return 'absent'
    if value.startswith('sk-ant-'):
        return 'anthropic_style'
    if value.startswith('sk-'):
        return 'sk_style'
    return 'other'


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--probe-models',action='store_true',
                        help='one GET /models request, no model tokens; not run by default')
    args = parser.parse_args()
    key = os.environ.get('ANTHROPIC_API_KEY','')
    base_raw = os.environ.get('ANTHROPIC_BASE_URL','')
    base = base_raw.rstrip('/')
    model = os.environ.get('ANTHROPIC_MODEL','')
    normalized = 'https://api.deepseek.com' if base == 'https://api.deepseek.com/anthropic' else base
    result = {
        'mode': 'probe_models' if args.probe_models else 'local_only',
        'key_present': bool(key),
        'key_length_bucket': bucket(key),
        'key_prefix_category': prefix_category(key),
        'base_url_present': bool(base_raw),
        'base_url': base_raw,
        'base_url_normalized': normalized,
        'base_url_supported': normalized == 'https://api.deepseek.com',
        'model': model,
        'model_supported': model == 'deepseek-v4-pro',
        'secret_values_persisted': False,
        'conclusions': [],
    }
    if not key:
        result['conclusions'].append('no API key visible in this process environment; recorded 401 cannot be re-tested here')
    elif prefix_category(key) == 'anthropic_style':
        result['conclusions'].append('key looks like an Anthropic-style key; DeepSeek official endpoint expects a DeepSeek key')
    if base_raw and not result['base_url_supported']:
        result['conclusions'].append('base URL is not the exact official DeepSeek origin or /anthropic path')
    if model and not result['model_supported']:
        result['conclusions'].append('ANTHROPIC_MODEL is not the exact supported model id deepseek-v4-pro')
    if args.probe_models:
        if not key or normalized != 'https://api.deepseek.com':
            result['models_probe'] = {'status': 'skipped', 'reason': 'key/base not usable'}
        else:
            request = urllib.request.Request(normalized+'/models',
                                             headers={'Authorization':'Bearer '+key})
            try:
                with urllib.request.urlopen(request,timeout=10) as response:
                    result['models_probe'] = {'http_status': response.status, 'model_tokens': 0}
            except Exception as exc:
                result['models_probe'] = {'error_type': type(exc).__name__,
                                          'http_status': getattr(exc,'code',None),
                                          'model_tokens': 0,
                                          'note': 'no retry; response body and credentials not logged'}
    print(json.dumps(result,ensure_ascii=False,indent=2))


if __name__ == '__main__':
    main()
