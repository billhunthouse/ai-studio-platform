"""Trusted observation runner. Expected values are deliberately absent from its input."""
from __future__ import annotations

import hashlib
import json
import os
import re
from pathlib import Path
from urllib.parse import quote, urlsplit

OUTPUT = Path('/output')


def digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()).hexdigest()


def write(name, value):
    (OUTPUT / name).write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding='utf-8')


def resolve(value, arguments, secrets):
    if isinstance(value, dict):
        if set(value) == {'secret'}:
            return secrets[value['secret']]
        return {key: resolve(item, arguments, secrets) for key, item in value.items()}
    if isinstance(value, list):
        return [resolve(item, arguments, secrets) for item in value]
    if isinstance(value, str):
        full = re.fullmatch(r'\{([A-Za-z0-9_]+)\}', value)
        if full:
            return arguments[full.group(1)]
        return re.sub(r'\{([A-Za-z0-9_]+)\}', lambda match: quote(str(arguments[match.group(1)]), safe=''), value)
    return value


def locate(page, locator):
    strategy, value = locator['strategy'], locator['value']
    if strategy == 'css': return page.locator(value)
    if strategy == 'role': return page.get_by_role(value, name=locator.get('name'), exact=locator.get('exact', True))
    if strategy == 'placeholder': return page.get_by_placeholder(value, exact=locator.get('exact', True))
    if strategy == 'text': return page.get_by_text(value, exact=locator.get('exact', True))
    if strategy == 'label': return page.get_by_label(value, exact=locator.get('exact', True))
    raise ValueError('unsupported locator strategy')


def operation(assets, asset_id, name):
    asset = assets[asset_id]
    found = [item for item in asset['operations'] if item['name'] == name]
    if len(found) != 1: raise ValueError('missing or ambiguous asset operation')
    return found[0]


def _resolve_path(value, path):
    for part in path.split('.') if path else []:
        if isinstance(value, dict): value = value[part]
        elif isinstance(value, list) and part.isdigit(): value = value[int(part)]
        else: raise KeyError('JSON observation path is missing')
    return value


def url(base, path):
    parts = urlsplit(path)
    if not path.startswith('/') or path.startswith('//') or parts.scheme or parts.netloc:
        raise ValueError('target must remain inside frozen environment')
    return base.rstrip('/') + path


def clean_json(value):
    if isinstance(value, dict):
        return {key: '[REDACTED]' if any(word in key.lower() for word in ('token', 'password', 'secret', 'phone', 'address')) else clean_json(item) for key, item in value.items()}
    if isinstance(value, list): return [clean_json(item) for item in value]
    return value


def scrub_trace(values):
    import zipfile
    trace = OUTPUT / 'trace.zip'
    if not trace.is_file(): return
    replacement = OUTPUT / 'trace-redacted.zip'
    with zipfile.ZipFile(trace) as source, zipfile.ZipFile(replacement, 'w', zipfile.ZIP_DEFLATED) as target:
        for item in source.infolist():
            data = source.read(item.filename)
            try:
                text = data.decode('utf-8')
                for value in values:
                    if isinstance(value, str) and len(value) >= 6: text = text.replace(value, '[REDACTED]')
                data = text.encode('utf-8')
            except UnicodeDecodeError:
                pass
            target.writestr(item, data)
    replacement.replace(trace)


def run(payload):
    from playwright.sync_api import sync_playwright, expect
    ir, assets = payload['ir'], {a['asset_id']: a for a in payload['assets']}
    secret_path = Path('/input/credentials.json')
    secrets = json.loads(secret_path.read_text()) if secret_path.is_file() else {}
    policy = ir['execution_policy']
    data = ir['test_data']
    observation = {'schemaVersion': 'automation-observation-v1', 'testId': ir['test_id'], 'irHash': digest(ir),
                   'assetHashes': {a['asset_id']: a['version'] for a in ir['asset_references']},
                   'steps': [], 'assertions': []}
    console, network = [], []
    page = context = browser = None
    tracing = False
    failed = None
    with sync_playwright() as pw:
        try:
            browser = pw.chromium.launch(headless=True)
            context = browser.new_context(viewport={'width': 1440, 'height': 960})
            allowed_origin = urlsplit(os.environ['WEB_TARGET'])
            def restrict(route):
                request = route.request
                target = urlsplit(request.url)
                same_origin = (target.scheme, target.netloc) == (allowed_origin.scheme, allowed_origin.netloc)
                login = policy.get('login') and request.method == 'POST' and target.path in {'/api/auth/login', '/api/auth/phone'}
                if same_origin and (request.method in {'GET', 'HEAD', 'OPTIONS'} or login):
                    route.continue_()
                else:
                    route.abort('blockedbyclient')
            context.route('**/*', restrict)
            page = context.new_page()
            page.set_default_timeout(12000)
            if not policy.get('login'):
                context.tracing.start(screenshots=True, snapshots=True, sources=False)
                tracing = True
            page.on('pageerror', lambda error: console.append({'type': 'pageerror', 'message': str(error)[:500]}))
            page.on('response', lambda response: network.append({'url': response.url.split('?')[0], 'status': response.status, 'method': response.request.method}))
            page.on('requestfailed', lambda request: network.append({'url': request.url.split('?')[0],
                'method': request.method, 'failure': request.failure}))

            def token():
                key = policy.get('auth_storage_key')
                return (page.evaluate('(key) => localStorage.getItem(key)', key) if key else None) or secrets.get('authToken', '')

            def api_call(op, arguments, authenticated=True):
                path = resolve(op['path'], arguments, secrets)
                path_params = set(re.findall(r'\{([A-Za-z0-9_]+)\}', op['path']))
                query = {key: arguments[key] for key in op['parameters'] if key in arguments and key not in path_params}
                headers = {'Authorization': 'Bearer ' + token()} if authenticated and token() else {}
                response = context.request.get(url(os.environ['API_TARGET'], path), params=query, headers=headers, timeout=15000, max_redirects=0)
                raw = response.body()
                if len(raw) > 2 * 1024 * 1024: raise RuntimeError('API evidence exceeds size limit')
                try: body = response.json()
                except ValueError: body = {'unparsed': response.text()[:2000]}
                return {'status': response.status, 'body': clean_json(body)}

            def act(asset_id, name, arguments, depth=0):
                if depth > 8: raise ValueError('business dependency recursion limit')
                op = operation(assets, asset_id, name)
                values = {**data, **arguments}
                action = op['action']
                templates = [op.get('path') or '', (op.get('locator') or {}).get('value', ''), (op.get('locator') or {}).get('name') or '']
                required = set(op['parameters']) if action in {'fill', 'compose'} else set()
                for template in templates: required.update(re.findall(r'\{([A-Za-z0-9_]+)\}', template))
                missing = required - values.keys()
                if missing: raise ValueError('missing operation parameters: ' + ','.join(sorted(missing)))
                if action == 'compose':
                    for call in op['calls']:
                        act(call['asset_id'], call['operation'], resolve(call.get('arguments', {}), values, secrets), depth + 1)
                elif action == 'navigate':
                    response = page.goto(url(os.environ['WEB_TARGET'], resolve(op['path'], values, secrets)), wait_until='networkidle', timeout=30000)
                    if response is not None and response.status >= 500:
                        raise ConnectionError(f'EnvironmentUnavailable: navigation returned HTTP {response.status}')
                elif action in {'fill', 'click'}:
                    locator = resolve(op['locator'], values, secrets)
                    target = locate(page, locator)
                    expect(target).to_have_count(1)
                    expect(target).to_be_visible()
                    if action == 'fill':
                        target.fill(str(values.get('value', '')))
                    else:
                        if asset_id == 'page.login' and name == 'submit' and policy.get('login'):
                            with page.expect_response(lambda response: response.request.method == 'POST'
                                    and urlsplit(response.url).path in {'/api/auth/login', '/api/auth/phone'}, timeout=15000) as pending:
                                target.click()
                            response = pending.value
                            write('login-result.json', {'status': response.status, 'url': response.url.split('?')[0]})
                            if response.status != 200: raise RuntimeError('login prerequisite HTTP status was not 200')
                            page.wait_for_function('(key) => !!localStorage.getItem(key)',
                                                   arg=policy['auth_storage_key'], timeout=15000)
                        else:
                            target.click()
                        page.wait_for_load_state('networkidle')
                elif action == 'api_get':
                    api_call(op, values)
                else:
                    raise ValueError('unsupported action')

            for step in ir['steps']:
                try:
                    act(step['asset_id'], step['operation'], resolve(step['arguments'], data, secrets))
                    if step['asset_id'] == 'business.login' and policy.get('login'):
                        if not token(): raise RuntimeError('login prerequisite did not establish authentication')
                        write('login-state.json', {'url': page.url, 'authenticated': True})
                    if policy.get('login') and not tracing and token():
                        context.tracing.start(screenshots=True, snapshots=True, sources=False)
                        tracing = True
                    observation['steps'].append({'id': step['id'], 'status': 'completed'})
                except Exception as exc:
                    observation['steps'].append({'id': step['id'], 'status': 'error', 'error': type(exc).__name__})
                    raise

            for rule in ir['assertions']:
                source = 'api-' + rule['id'] + '.json' if rule['kind'].startswith('api_') else 'page-url.json' if rule['kind'] == 'ui_url' else 'dom.html'
                record = {'id': rule['id'], 'kind': rule['kind'], 'sourceFile': source, 'status': 'observed'}
                try:
                    if rule['kind'].startswith('api_'):
                        op = operation(assets, rule['api_asset_id'], rule['api_operation'])
                        args = {**data, **resolve(rule['arguments'], data, secrets)}
                        response = api_call(op, args, rule['authenticated'])
                        write(source, response)
                        if rule['kind'] == 'api_json':
                            record['actual'] = _resolve_path(response['body'], rule['json_path'])
                        elif rule['kind'] == 'api_status':
                            record['actual'] = response['status']
                    elif rule['kind'] in {'ui_text', 'ui_count'}:
                        target = locate(page, resolve(rule['locator'], data, secrets))
                        if rule['kind'] == 'ui_text':
                            expect(target).to_have_count(1)
                            expect(target).to_be_visible()
                            record['actual'] = target.inner_text()
                        else: record['actual'] = target.count()
                    else: record['actual'] = page.url
                except Exception as exc:
                    record.update(status='error', error=type(exc).__name__)
                    failed = exc
                observation['assertions'].append(record)
        except Exception as exc:
            failed = exc
            detail = str(exc)
            key = 'environmentError' if any(word in detail for word in ('EnvironmentUnavailable', 'ERR_CONNECTION', 'ECONNREFUSED', 'ENOTFOUND', 'Executable doesn', 'browserType.launch')) else 'runnerError'
            observation[key] = type(exc).__name__ + ': ' + detail[:400]
        finally:
            for step in ir['steps']:
                if not any(row['id'] == step['id'] for row in observation['steps']):
                    observation['steps'].append({'id': step['id'], 'status': 'error', 'error': 'not executed after earlier failure'})
            for rule in ir['assertions']:
                if not any(row['id'] == rule['id'] for row in observation['assertions']):
                    source = 'api-' + rule['id'] + '.json' if rule['kind'].startswith('api_') else 'page-url.json' if rule['kind'] == 'ui_url' else 'dom.html'
                    observation['assertions'].append({'id': rule['id'], 'kind': rule['kind'], 'sourceFile': source, 'status': 'error', 'error': 'not executed after earlier failure'})
            if page:
                try:
                    (OUTPUT / 'dom.html').write_text(page.content(), encoding='utf-8')
                    write('page-url.json', {'url': page.url})
                    page.screenshot(path=str(OUTPUT / 'page.png'), mask=[page.locator('input')])
                except Exception as exc:
                    observation['runnerError'] = 'UI evidence capture failed: ' + type(exc).__name__
                    failed = exc
            redact = list(secrets.values())
            if page and policy.get('auth_storage_key'):
                try: redact.append(page.evaluate('(key) => localStorage.getItem(key)', policy['auth_storage_key']))
                except Exception: pass
            if context:
                try:
                    if tracing: context.tracing.stop(path=str(OUTPUT / 'trace.zip'))
                    context.close()
                except Exception as exc: observation['runnerError'] = 'Trace capture failed'; failed = exc
            if browser: browser.close()
            scrub_trace(redact)
            write('console.json', console)
            write('network.json', network)
            write('observations.json', observation)
            (OUTPUT / 'results.jsonl').write_text(json.dumps({'id': ir['test_id'], 'kind': 'web', 'outcome': 'error' if failed else 'passed'}) + '\n')
    if failed:
        raise RuntimeError('automation observation failed; consult observations.json') from failed
