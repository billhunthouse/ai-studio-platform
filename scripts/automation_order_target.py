#!/usr/bin/env python3
"""Local real Shang Pivot order-query target. Run with python3 -I; no platform DB use.

Usage: python3 -I scripts/automation_order_target.py [all|prepare|build|up|verify|status|stop]
Only task-labelled containers are managed. stop retains every container and volume.
No original source, original database, or original container is modified.
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import secrets
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / '.planning/2026-12-12-untitled-31e40306/automation-target'
ORIGINAL = Path('/Users/imac/Downloads/E_commerce/shang-pivot')
SOURCE = OUT / 'source'
PREFIX = 'asset-order-31e40306'
LABEL = 'automation.task=asset-order-31e40306'
UI = 'http://127.0.0.1:18087'
API = 'http://127.0.0.1:18086'
IMAGES = {'pg': 'postgres:16', 'redis': 'redis:7', 'app': 'maven:3.9-eclipse-temurin-21', 'web': 'nginx:1.28-alpine'}
FIXTURE = {
    'fixture_id': 'asset-order-31e40306-v1',
    'authority': 'User-authorized isolated synthetic order-query fixture; expectations fixed before observation.',
    'account_id': '91212001',
    'orders': [
        {'id': '91212101', 'orderNo': 'AUTO-20261212-3101', 'payAmount': '128.50', 'status': 'PENDING_SHIP', 'statusLabel': '待发货', 'itemTitle': '合成订单商品甲', 'quantity': 1},
        {'id': '91212102', 'orderNo': 'AUTO-20261212-3102', 'payAmount': '39.90', 'status': 'COMPLETED', 'statusLabel': '已完成', 'itemTitle': '合成订单商品乙', 'quantity': 1},
    ],
    'empty_status': 'PENDING_RECEIVE',
    'excluded': ['payment', 'notification', 'checkout', 'shipping', 'original_business_data'],
}


def digest(path):
    h = hashlib.sha256()
    with Path(path).open('rb') as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b''):
            h.update(chunk)
    return h.hexdigest()


def save(name, value, private=False):
    path = OUT / name
    path.parent.mkdir(parents=True, exist_ok=True)
    flags = os.O_WRONLY | os.O_CREAT | os.O_TRUNC
    fd = os.open(path, flags, 0o600 if private else 0o644)
    with os.fdopen(fd, 'w') as f:
        f.write(json.dumps(value, ensure_ascii=False, indent=2) + '\n')
    if private:
        path.chmod(0o600)


def event(stage, **data):
    with (OUT / 'ledger.jsonl').open('a') as f:
        f.write(json.dumps({'at': dt.datetime.now(dt.timezone.utc).isoformat(), 'stage': stage, **data}, ensure_ascii=False) + '\n')


def run(args, *, log=None, data=None, check=True, env=None):
    # Deliberately never execute from the downloaded original or copied source directory.
    result = subprocess.run([str(x) for x in args], cwd=OUT, input=data, text=True,
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=env)
    if log:
        path = OUT / 'logs' / log
        path.parent.mkdir(exist_ok=True)
        with path.open('a') as f:
            f.write(result.stdout)
        path.chmod(0o600)
    if check and result.returncode:
        raise RuntimeError(f'{Path(str(args[0])).name} exited {result.returncode}; evidence: logs/{log}' if log else f'{Path(str(args[0])).name} exited {result.returncode}')
    return result


def credentials():
    path = OUT / 'private/credentials.json'
    if not path.exists():
        save('private/credentials.json', {
            'phone': '19900003101', 'code': '123456', 'clientType': 'web',
            'db_password': secrets.token_urlsafe(32), 'redis_password': secrets.token_urlsafe(32),
            'jwt_secret': secrets.token_urlsafe(48),
        }, private=True)
    path.chmod(0o600)
    path.parent.chmod(0o700)
    return json.loads(path.read_text())


def prepare():
    identity = OUT / 'source-identity.json'
    if identity.exists():
        record = json.loads(identity.read_text())
        for rel, expected in record['files'].items():
            if digest(SOURCE / rel) != expected:
                raise RuntimeError(f'Frozen source changed: {rel}')
        if json.loads((OUT / 'fixture.json').read_text()) != FIXTURE:
            raise RuntimeError('Frozen fixture differs from script; refusing silent expectation change')
        event('prepare', status='reused_frozen_source')
        return
    if SOURCE.exists():
        raise RuntimeError('Partial source directory exists without identity; preserve for inspection, do not overwrite')
    SOURCE.mkdir()
    paths = run(['git', '-C', ORIGINAL, 'ls-files', '-z']).stdout.split('\0')
    files = {}
    for rel in paths:
        if not rel or not rel.startswith(('backend/', 'shang-mall/', 'docs/01-requirements/', 'docs/04-architecture/v2.0/')):
            continue
        p = Path(rel)
        if any(x in {'target', 'dist', 'node_modules', '.mvn', 'logs'} for x in p.parts) or p.name.startswith('.env') or p.suffix in {'.sh', '.cmd'} or p.name == 'mvnw':
            continue
        src = ORIGINAL / p
        if src.is_symlink() or not src.is_file():
            raise RuntimeError(f'Unsupported tracked source: {rel}')
        dest = SOURCE / p
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, dest)
        files[rel] = digest(dest)
    prebuilt = {}
    jar = ORIGINAL / 'backend/shang-server/target/shang-server-0.0.1-SNAPSHOT.jar'
    if jar.exists():
        prebuilt[str(jar)] = digest(jar)
    for p in (ORIGINAL / 'shang-mall/dist').rglob('*'):
        if p.is_file() and not p.is_symlink():
            prebuilt[str(p)] = digest(p)
    record = {
        'original': str(ORIGINAL), 'source': str(SOURCE),
        'commit': run(['git', '-C', ORIGINAL, 'rev-parse', 'HEAD']).stdout.strip(),
        'original_status': run(['git', '-C', ORIGINAL, 'status', '--short']).stdout,
        'files': files,
        'source_sha256': hashlib.sha256(json.dumps(files, sort_keys=True).encode()).hexdigest(),
        'prebuilt_artifacts': prebuilt,
        'prebuilt_equivalence': 'UNVERIFIED: no source attestation; not used for running target; rebuilt frozen source instead',
        'case_sources': [
            {'path': str(ROOT / 'scripts/accept-commerce-order.py'), 'lines': '20,27-28,30', 'scope': 'Existing login/ownership/detail checks; do not execute lifecycle mutations'},
            {'path': str(ORIGINAL / 'docs/01-requirements/PRD-V2.0-购物网站.md'), 'lines': '455-474', 'scope': 'FR-011 order filtering/detail requirements, not proof of approved test-case version'},
            {'path': str(ORIGINAL / 'docs/04-architecture/v2.0/接口设计.md'), 'lines': '219-225', 'scope': 'Current customer list/detail contract'},
        ],
    }
    save('source-identity.json', record)
    save('fixture.json', FIXTURE)
    credentials()
    event('prepare', status='complete', source_sha256=record['source_sha256'], files=len(files))


def build():
    prepare()
    manifest = OUT / 'build-identity.json'
    if manifest.exists():
        record = json.loads(manifest.read_text())
        for rel, sha in record['artifacts'].items():
            if digest(OUT / rel) != sha:
                raise RuntimeError(f'Built artifact changed: {rel}')
        event('build', status='reused_verified_local_build')
        return
    cache = OUT / 'cache'
    cache.mkdir(exist_ok=True)
    repo = cache / 'm2'
    if not repo.exists():
        run(['cp', '-cR', Path.home() / '.m2/repository', repo], log='copy-maven-cache.log')
    node_modules = SOURCE / 'shang-mall/node_modules'
    if not node_modules.exists():
        run(['cp', '-cR', ORIGINAL / 'shang-mall/node_modules', node_modules], log='copy-node-cache.log')
    env = dict(os.environ)
    env['JAVA_HOME'] = str(Path(shutil.which('java')).resolve().parent.parent)
    env['npm_config_cache'] = str(cache / 'npm')
    env['MAVEN_OPTS'] = '-Djava.awt.headless=true'
    run([shutil.which('mvn'), '-o', '-B', '-f', SOURCE / 'backend/pom.xml', f'-Dmaven.repo.local={repo}', '-Dmaven.test.skip=true', 'package'], log='build-backend.log', env=env)
    run([shutil.which('node'), node_modules / 'vue-tsc/bin/vue-tsc.js', '-b', SOURCE / 'shang-mall/tsconfig.json'], log='build-frontend-types.log', env=env)
    run([shutil.which('node'), node_modules / 'vite/bin/vite.js', 'build', SOURCE / 'shang-mall', '--config', SOURCE / 'shang-mall/vite.config.ts'], log='build-frontend.log', env=env)
    artifacts = {}
    jar = SOURCE / 'backend/shang-server/target/shang-server-0.0.1-SNAPSHOT.jar'
    for p in [jar, *sorted((SOURCE / 'shang-mall/dist').rglob('*'))]:
        if p.is_file():
            artifacts[str(p.relative_to(OUT))] = digest(p)
    save('build-identity.json', {
        'source_sha256': json.loads((OUT / 'source-identity.json').read_text())['source_sha256'],
        'artifacts': artifacts, 'method': 'offline Maven package + vue-tsc + Vite from isolated source; dependency caches copied, no install hooks',
        'java': run([shutil.which('java'), '-version']).stdout,
        'node': run([shutil.which('node'), '--version']).stdout.strip(),
        'tests': 'Target tests not run; platform pytest intentionally not run',
    })
    event('build', status='complete', artifacts=len(artifacts))


def inspect(kind, name):
    result = run(['docker', kind, 'inspect', name], check=False)
    return json.loads(result.stdout)[0] if result.returncode == 0 else None


def owned(kind, name):
    info = inspect(kind, name)
    if info:
        labels = info.get('Config', {}).get('Labels', {}) if kind == 'container' else info.get('Labels', {})
        if not name.startswith(PREFIX + '-') or (labels or {}).get('automation.task') != PREFIX:
            raise RuntimeError(f'Refusing to manage unowned {kind} {name}')
    return info


def container(role, args):
    name = PREFIX + '-' + role
    info = owned('container', name)
    if info:
        if not info['State']['Running']:
            run(['docker', 'start', name], log='docker.log')
        return
    run(['docker', 'run', '-d', '--name', name, '--label', LABEL, '--network', PREFIX + '-net', '--network-alias', role,
         '--restart', 'unless-stopped', *args], log='docker.log')


def wait_for(fn, label, timeout=120):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        try:
            if fn():
                return
        except (OSError, ValueError, urllib.error.URLError):
            pass
        time.sleep(2)
    raise RuntimeError(f'Timed out waiting for {label}')


def request(path, *, data=None, token=None, base=API):
    headers = {'Content-Type': 'application/json', 'Origin': base}
    if token:
        headers['Authorization'] = 'Bearer ' + token
    req = urllib.request.Request(base + path, data=json.dumps(data).encode() if data is not None else None, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=8) as r:
            body = r.read().decode()
            return r.status, json.loads(body)
    except urllib.error.HTTPError as e:
        text = e.read().decode()
        try:
            body = json.loads(text)
        except ValueError:
            body = {'body': text}
        return e.code, body


def sql(text):
    owned('container', PREFIX + '-pg') or (_ for _ in ()).throw(RuntimeError('Isolated PG missing'))
    return run(['docker', 'exec', '-i', PREFIX + '-pg', 'psql', '-X', '-v', 'ON_ERROR_STOP=1', '-U', 'automation', '-d', 'automation_orders'], data=text, log='fixture-sql.log')


def seed():
    c = credentials()
    phone = c['phone']
    if not phone.isdigit() or len(phone) != 11:
        raise ValueError('Synthetic phone must be eleven digits')
    statements = ["BEGIN;", f"INSERT INTO identity.customer(id,phone,nickname,status) VALUES (91212001,'{phone}','隔离自动化合成用户','NORMAL') ON CONFLICT(id) DO NOTHING;"]
    for n, o in enumerate(FIXTURE['orders']):
        statements.extend([
            f'''INSERT INTO commerce."order"(id,order_no,customer_id,customer_name,status,total_amount,pay_amount,freight,client_type,remark,created_at)
            VALUES ({o['id']},'{o['orderNo']}',91212001,'隔离自动化合成用户','{o['status']}',{o['payAmount']},{o['payAmount']},0,'web','synthetic query fixture; no payment performed','2026-12-12T00:00:00Z') ON CONFLICT(id) DO NOTHING;''',
            f"INSERT INTO commerce.order_item(id,order_id,title,price,quantity,subtotal) VALUES ({91212201+n},{o['id']},'{o['itemTitle']}',{o['payAmount']},1,{o['payAmount']}) ON CONFLICT(id) DO NOTHING;",
        ])
    statements.append('COMMIT;')
    sql('\n'.join(statements))
    event('seed', status='complete', fixture_sha256=digest(OUT / 'fixture.json'))


def up():
    build()
    c = credentials()
    net = PREFIX + '-net'
    if not owned('network', net):
        run(['docker', 'network', 'create', '--internal', '--label', LABEL, net], log='docker.log')
    for role in ['pg', 'redis']:
        name = PREFIX + '-' + role + '-data'
        if not owned('volume', name):
            run(['docker', 'volume', 'create', '--label', LABEL, name], log='docker.log')
    private = OUT / 'private'
    pg_env = private / 'postgres.env'
    pg_env.write_text(f"POSTGRES_DB=automation_orders\nPOSTGRES_USER=automation\nPOSTGRES_PASSWORD={c['db_password']}\n")
    pg_env.chmod(0o600)
    redis_conf = private / 'redis.conf'
    redis_conf.write_text(f"bind 0.0.0.0\nappendonly yes\nrequirepass {c['redis_password']}\n")
    redis_conf.chmod(0o600)
    app_env = private / 'application.env'
    app_env.write_text('\n'.join([
        'DB_URL=jdbc:postgresql://pg:5432/automation_orders', 'DB_USERNAME=automation', f"DB_PASSWORD={c['db_password']}",
        'REDIS_HOST=redis', 'REDIS_PORT=6379', f"REDIS_PASSWORD={c['redis_password']}", 'SERVER_PORT=8080',
        f"JWT_SECRET={c['jwt_secret']}", 'JWT_ACCESS_TTL=86400',
        'MINIO_ENDPOINT=http://127.0.0.1:9', 'MINIO_ACCESS_KEY=isolated-unused', 'MINIO_SECRET_KEY=isolated-unused-secret',
        'SPRING_CONFIG_IMPORT=', 'LOG_HOME=/tmp/shang-logs',
    ]) + '\n')
    app_env.chmod(0o600)
    container('pg', ['-p', '127.0.0.1:55436:5432', '--env-file', pg_env, '-v', f'{PREFIX}-pg-data:/var/lib/postgresql/data', IMAGES['pg']])
    container('redis', ['-p', '127.0.0.1:56382:6379', '-v', f'{redis_conf}:/etc/redis/task.conf:ro', '-v', f'{PREFIX}-redis-data:/data', IMAGES['redis'], 'redis-server', '/etc/redis/task.conf'])
    wait_for(lambda: run(['docker', 'exec', PREFIX + '-pg', 'pg_isready', '-U', 'automation', '-d', 'automation_orders'], check=False).returncode == 0, 'isolated PostgreSQL')
    jar = SOURCE / 'backend/shang-server/target/shang-server-0.0.1-SNAPSHOT.jar'
    container('app', ['--env-file', app_env, '-v', f'{jar}:/app/server.jar:ro', '--workdir', '/app', '--memory', '1200m', IMAGES['app'], 'java', '-Xmx640m', '-jar', '/app/server.jar'])
    nginx = OUT / 'nginx.conf'
    nginx.write_text('''server {
      listen 80;
      root /usr/share/nginx/html;
      proxy_set_header Host $http_host;
      add_header Content-Security-Policy "default-src 'self' data:; connect-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; script-src 'self' 'unsafe-inline'" always;
      location = /api/auth/phone { limit_except POST { deny all; } proxy_pass http://app:8080; }
      location = /api/auth/login { limit_except POST { deny all; } proxy_pass http://app:8080; }
      location ~ ^/api/(orders(/[0-9]+(/logistics)?)?|me|cart|site/brand|categories|home)$ { limit_except GET { deny all; } proxy_pass http://app:8080; }
      location /api/ { return 403; }
      location /admin/ { return 403; }
      location / { try_files $uri $uri/ /index.html; }
    }
''')
    container('web', ['-p', '127.0.0.1:18087:80', '-p', '127.0.0.1:18086:80', '-v', f'{nginx}:/etc/nginx/conf.d/default.conf:ro', '-v', f'{SOURCE}/shang-mall/dist:/usr/share/nginx/html:ro', IMAGES['web']])
    # Docker Desktop does not publish ports on internal-only networks. Only the
    # nginx gateway joins an ingress bridge; app/PG/Redis remain internal-only.
    ingress = PREFIX + '-ingress'
    if not owned('network', ingress):
        run(['docker', 'network', 'create', '--label', LABEL, ingress], log='docker.log')
    web = owned('container', PREFIX + '-web')
    if ingress not in web['NetworkSettings']['Networks']:
        run(['docker', 'network', 'connect', ingress, PREFIX + '-web'], log='docker.log')
        run(['docker', 'restart', PREFIX + '-web'], log='docker.log')
    run(['docker', 'exec', PREFIX + '-web', 'nginx', '-t'], log='docker.log')
    run(['docker', 'exec', PREFIX + '-web', 'nginx', '-s', 'reload'], log='docker.log')
    try:
        wait_for(lambda: request('/api/orders')[0] == 401, 'real backend HTTP authentication', timeout=150)
        seed()
    finally:
        run(['docker', 'logs', PREFIX + '-app'], log='backend-startup.log', check=False)
    event('up', status='ready', api=API, ui=UI)


def verify():
    prepare()
    c = credentials()
    checks = []
    status, body = request('/api/orders')
    checks.append({'name': 'unauthenticated_list', 'expected_status': 401, 'actual_status': status, 'passed': status == 401})
    status, login = request('/api/auth/phone', data={k: c[k] for k in ['phone', 'code', 'clientType']})
    if status != 200 or login.get('code') != 0:
        raise RuntimeError(f'Real authentication failed: HTTP {status}, code {login.get("code")}')
    token = login['data']['accessToken']
    save('private/session.json', login['data'], private=True)
    status, listing = request('/api/orders', token=token)
    save('evidence/api-orders.json', listing)
    expected_ids = {o['id'] for o in FIXTURE['orders']}
    got_ids = {str(o['id']) for o in listing.get('data', {}).get('records', [])}
    checks.append({'name': 'list_exact_fixture_ids', 'passed': status == 200 and got_ids == expected_ids, 'expected': sorted(expected_ids), 'actual': sorted(got_ids)})
    for o in FIXTURE['orders']:
        status, filtered = request('/api/orders?status=' + o['status'], token=token)
        save('evidence/api-filter-' + o['status'] + '.json', filtered)
        rows = filtered.get('data', {}).get('records', [])
        checks.append({'name': 'filter_' + o['status'], 'passed': status == 200 and len(rows) == 1 and str(rows[0]['id']) == o['id']})
        status, detail = request('/api/orders/' + o['id'], token=token)
        save('evidence/api-detail-' + o['id'] + '.json', detail)
        actual = detail.get('data', {}).get('order', {})
        for key in ['orderNo', 'payAmount', 'status']:
            value = format(float(actual[key]), '.2f') if key == 'payAmount' and key in actual else actual.get(key)
            checks.append({'name': o['id'] + '_' + key, 'expected': o[key], 'actual': value, 'passed': status == 200 and value == o[key]})
    status, empty = request('/api/orders?status=' + FIXTURE['empty_status'], token=token)
    checks.append({'name': 'empty_status', 'passed': status == 200 and empty.get('data', {}).get('records') == []})
    for route in ['/api/payment/sandbox', '/api/auth/sms/send']:
        status, _ = request(route, data={}, token=token)
        checks.append({'name': 'blocked_' + route, 'actual_status': status, 'passed': status == 403})
    with urllib.request.urlopen(UI + '/orders', timeout=8) as r:
        html = r.read().decode()
        checks.append({'name': 'real_frontend_served', 'passed': r.status == 200 and '/assets/' in html})
    build_record = json.loads((OUT / 'build-identity.json').read_text())
    source_record = json.loads((OUT / 'source-identity.json').read_text())
    containers = {}
    for role in IMAGES:
        info = owned('container', PREFIX + '-' + role)
        containers[role] = {'id': info['Id'], 'image': info['Image'], 'running': info['State']['Running'], 'networks': sorted(info['NetworkSettings']['Networks'])}
    checks.append({'name': 'business_services_internal_only', 'passed': owned('network', PREFIX + '-net')['Internal'] and all(containers[r]['networks'] == [PREFIX + '-net'] for r in ['pg', 'redis', 'app'])})
    web_info = owned('container', PREFIX + '-web')
    bindings = web_info['NetworkSettings']['Ports']['80/tcp']
    checks.append({'name': 'gateway_loopback_only', 'passed': bool(bindings) and all(p['HostIp'] == '127.0.0.1' for p in bindings)})
    original_unchanged = all(digest(ORIGINAL / rel) == sha for rel, sha in source_record['files'].items())
    checks.append({'name': 'original_source_unchanged', 'passed': original_unchanged})
    checks.append({'name': 'original_worktree_status_unchanged', 'passed': run(['git', '-C', ORIGINAL, 'status', '--short']).stdout == source_record['original_status']})
    checks.append({'name': 'original_prebuilt_unchanged', 'passed': all(digest(Path(p)) == sha for p, sha in source_record['prebuilt_artifacts'].items())})
    checks.append({'name': 'private_credentials_permissions', 'passed': all((OUT / 'private' / p).stat().st_mode & 0o777 == 0o600 for p in ['credentials.json', 'session.json', 'postgres.env', 'redis.conf', 'application.env'])})
    receipt = {
        'status': 'API_READY' if all(x['passed'] for x in checks) else 'FAILED',
        'api_url': API, 'ui_url': UI, 'login_url': UI + '/login?redirect=/orders',
        'orders_url': UI + '/orders', 'detail_url': UI + '/orders/' + FIXTURE['orders'][0]['id'],
        'credentials_file': str(OUT / 'private/credentials.json'),
        'session_file': str(OUT / 'private/session.json'), 'credential_mode': '0600',
        'fixture_file': str(OUT / 'fixture.json'), 'fixture_sha256': digest(OUT / 'fixture.json'),
        'source_path': str(SOURCE), 'source_commit': source_record['commit'],
        'source_sha256': source_record['source_sha256'], 'build_identity': str(OUT / 'build-identity.json'),
        'prebuilt_equivalence': source_record['prebuilt_equivalence'],
        'containers': containers,
        'network': {'name': PREFIX + '-net', 'internal': True, 'ingress_network': PREFIX + '-ingress', 'ingress_members': ['web'], 'database_host_ports': 'not published by internal network; use task-owned docker exec only'},
        'checks': checks,
        'ui_browser_validation': {'evidence': str(OUT / 'evidence/ui-browser.json'), 'sha256': digest(OUT / 'evidence/ui-browser.json'), 'scope': 'Recorded browser smoke, not rerun by this API verify command'} if (OUT / 'evidence/ui-browser.json').exists() else 'NOT_YET_RUN',
        'boundaries': ['Only real application and synthetic order-query records', 'No payment/notification called; gateway rejects both', 'No original service/DB/container modified', 'Original migrations run only in fresh isolated database and may include upstream demo catalog rows', 'No platform pytest'],
        'case_sources': source_record['case_sources'],
        'evidence': {str(p.relative_to(OUT)): digest(p) for p in (OUT / 'evidence').glob('*.json')},
        'artifact_count': len(build_record['artifacts']),
    }
    save('receipt.json', receipt)
    event('verify', status=receipt['status'], passed=sum(x['passed'] for x in checks), total=len(checks))
    print(json.dumps({'status': receipt['status'], 'ui': UI, 'api': API, 'receipt': str(OUT / 'receipt.json')}, ensure_ascii=False))
    if receipt['status'] == 'FAILED':
        raise RuntimeError('Verification failed; inspect receipt checks')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', nargs='?', default='all', choices=['all', 'prepare', 'build', 'up', 'verify', 'status', 'stop'])
    action = parser.parse_args().action
    OUT.mkdir(parents=True, exist_ok=True)
    try:
        if action == 'all':
            up()
            verify()
        elif action in {'prepare', 'build', 'up', 'verify'}:
            globals()[action]()
        elif action == 'status':
            for role in IMAGES:
                info = owned('container', PREFIX + '-' + role)
                print(role, info['State']['Status'] if info else 'absent')
        elif action == 'stop':
            for role in ['web', 'app', 'redis', 'pg']:
                if owned('container', PREFIX + '-' + role):
                    run(['docker', 'stop', PREFIX + '-' + role], log='docker.log')
            event('stop', status='containers_stopped_all_volumes_retained')
    except Exception as exc:
        event(action, status='failed', error=str(exc))
        save('last-failure.json', {'action': action, 'error': str(exc), 'at': dt.datetime.now(dt.timezone.utc).isoformat()})
        print(str(exc), file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
