#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Build and start the selected business app with task-owned, offline containers."""
from __future__ import annotations
import argparse
import hashlib
import json
import os
from pathlib import Path
import secrets
import shutil
import subprocess
import time
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
STATE = ROOT / '.planning/2026-12-06-agent-platform-acceptance/yingyue'
PROJECT = 'agent-yingyue-acceptance'


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def private_json(path, data):
    with path.open('w') as handle:
        os.chmod(path, 0o600)
        json.dump(data, handle, ensure_ascii=False, indent=2)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--repo', type=Path, default=Path('/Users/imac/Downloads/yingyue-cloud'))
    args = parser.parse_args()
    repo = args.repo.resolve()
    backend = repo / 'backend'
    sql = backend / 'script/sql/postgres'
    manifest = json.loads((sql / 'postgres_local_schema_manifest.json').read_text())
    sources = [(group, sql / name) for group in ('base', 'runtime', 'codegen', 'demo') for name in manifest[group]]
    for _, path in sources:
        if not path.is_file() or not path.resolve().is_relative_to(sql):
            raise RuntimeError('Invalid schema source: ' + path.name)
    STATE.mkdir(parents=True, exist_ok=True, mode=0o700)
    marker = STATE / 'schema.json'
    schema_hashes = {str(path.relative_to(sql)): sha(path) for _, path in sources}
    if marker.exists() and json.loads(marker.read_text()) != schema_hashes:
        raise RuntimeError('Schema differs from initialized acceptance DB; inspect before creating a new isolated experiment')
    with (STATE / 'build.log').open('w') as log:
        subprocess.run([shutil.which('mvn'), '-pl', 'ruoyi-admin', '-am', 'package', '-DskipTests'],
                       cwd=backend, stdout=log, stderr=subprocess.STDOUT, check=True)
    jar = backend / 'ruoyi-admin/target/ruoyi-admin.jar'
    frozen_jar = STATE / ('app-' + sha(jar) + '.jar')
    if not frozen_jar.exists():
        shutil.copy2(jar, frozen_jar)
    if sha(frozen_jar) != sha(jar):
        raise RuntimeError('Frozen application artifact hash mismatch')
    credential = STATE / 'credentials.json'
    if not credential.exists():
        private_json(credential, {'db': secrets.token_urlsafe(24), 'redis': secrets.token_urlsafe(24)})
    secret = json.loads(credential.read_text())
    for key in ('fieldEncryption', 'jwt', 'photoToken', 'orderToken', 'publicToken'):
        if key not in secret:
            secret[key] = secrets.token_hex(16) if key == 'fieldEncryption' else secrets.token_urlsafe(48)
    private_json(credential, secret)
    config = {'services': {
        'postgres': {'image': 'postgres:16-alpine', 'environment': {'POSTGRES_DB': 'yingyue_acceptance',
            'POSTGRES_USER': 'postgres', 'POSTGRES_PASSWORD': secret['db']},
            'volumes': ['database:/var/lib/postgresql/data'], 'mem_limit': '768m',
            'healthcheck': {'test': ['CMD-SHELL', 'pg_isready -U postgres -d yingyue_acceptance'],
                            'interval': '2s', 'timeout': '3s', 'retries': 30}},
        'redis': {'image': 'redis:7', 'command': ['redis-server', '--requirepass', secret['redis']], 'mem_limit': '256m'},
        'app': {'image': 'maven:3.9-eclipse-temurin-21',
            'entrypoint': ['java', '-Xmx1024m', '-jar', '/app/app.jar', '--spring.profiles.active=dev',
                '--spring.boot.admin.client.enabled=false', '--snail-job.enabled=false',
                '--spring.datasource.dynamic.p6spy=false',
                '--spring.data.redis.host=redis', '--spring.data.redis.port=6379',
                '--server.port=8080', '--logging.file.path=/tmp/logs'],
            'working_dir': '/tmp',
            'volumes': [str(frozen_jar) + ':/app/app.jar:ro'],
            'read_only': True, 'tmpfs': ['/tmp:size=256m'], 'cap_drop': ['ALL'],
            'security_opt': ['no-new-privileges:true'], 'mem_limit': '1536m', 'cpus': 2,
            'environment': {'DB_URL': 'jdbc:postgresql://postgres:5432/yingyue_acceptance',
                'DB_USERNAME': 'postgres', 'DB_PASSWORD': secret['db'], 'REDIS_PASSWORD': secret['redis'],
                'MYBATIS_ENCRYPTOR_PASSWORD': secret['fieldEncryption'],
                'MYBATIS_ENCRYPTOR_KEY_VERSION': 'acceptance-v1', 'MYBATIS_ENCRYPTOR_ALGORITHM_VERSION': 'v1',
                'SA_TOKEN_JWT_SECRET_KEY': secret['jwt'], 'YY_CLIENT_PHOTO_TOKEN_SECRET': secret['photoToken'],
                'YY_CLIENT_ORDER_TOKEN_SECRET': secret['orderToken'], 'YY_CLIENT_PUBLIC_TOKEN_SECRET': secret['publicToken'],
                'API_DECRYPT_ENABLED': 'false', 'YY_NOTIFICATION_WORKER_ENABLED': 'false',
                'YY_BOOKING_HOLD_EXPIRY_WORKER_ENABLED': 'false', 'YY_SCHEDULE_INVENTORY_RENEWAL_WORKER_ENABLED': 'false',
                'YY_MARKETPLACE_GRANT_WORKER_ENABLED': 'false', 'YY_SMS_ENABLED': 'false',
                'YY_CLIENT_PUBLIC_PAYMENT_ENABLED': 'false', 'YY_SAAS_PAYMENT_ENABLED': 'false',
                'YY_CUSTOMER_NOTIFICATION_WECHAT_ENABLED': 'false'}}},
        'volumes': {'database': {}}, 'networks': {'default': {'internal': True}, 'ingress': {}}}
    proxy = STATE / 'nginx.conf'
    proxy.write_text('events {}\nhttp { server { listen 8080; location / { proxy_set_header Host $http_host; proxy_pass http://app:8080; } } }\n')
    config['services']['ingress'] = {'image': 'nginx:1.28-alpine',
        'ports': ['127.0.0.1:8088:8080'], 'networks': ['default', 'ingress'],
        'volumes': [str(proxy) + ':/etc/nginx/nginx.conf:ro'],
        'read_only': True, 'tmpfs': ['/var/cache/nginx', '/var/run', '/tmp'],
        'mem_limit': '128m', 'security_opt': ['no-new-privileges:true']}

    compose_file = STATE / 'compose.json'
    private_json(compose_file, config)
    command = ['docker', 'compose', '-p', PROJECT, '-f', str(compose_file)]
    subprocess.run([*command, 'up', '-d', '--wait', 'postgres', 'redis'], check=True)
    count = subprocess.check_output([*command, 'exec', '-T', 'postgres', 'psql', '-X', '-U', 'postgres',
        '-d', 'yingyue_acceptance', '-tAc', "select count(*) from information_schema.tables where table_schema='public'"], text=True)
    if not marker.exists():
        if int(count.strip()) != 0:
            raise RuntimeError('Unmarked or partially initialized database; stop and inspect schema.log, do not replay imports')
        with (STATE / 'schema.log').open('w') as log:
            subprocess.run([*command, 'exec', '-T', 'postgres', 'psql', '-X', '-U', 'postgres', '-d', 'yingyue_acceptance',
                            '-v', 'ON_ERROR_STOP=1', '-c', 'CREATE ROLE yingyue NOLOGIN'], stdout=log, stderr=log, check=True)
            for group, path in sources:
                print('Initializing', path.name, flush=True)
                with path.open('rb') as source:
                    subprocess.run([*command, 'exec', '-T', 'postgres', 'psql', '-X', '-U', 'postgres', '-d', 'yingyue_acceptance',
                                    '-v', 'ON_ERROR_STOP=1', '-v', 'runtime_role=yingyue', '-f', '-'],
                                   stdin=source, stdout=log, stderr=log, check=True)
        private_json(marker, schema_hashes)
    subprocess.run([*command, 'up', '-d', 'app', 'ingress'], check=True)
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    for _ in range(90):
        state = subprocess.check_output(['docker', 'inspect', '--format', '{{.State.Status}}',
                                         PROJECT + '-app-1'], text=True).strip()
        if state != 'running':
            with (STATE / 'app.log').open('w') as log:
                subprocess.run([*command, 'logs', '--no-color', 'app'], stdout=log, stderr=log, check=True)
            raise RuntimeError('Application exited before readiness; see task-owned app.log')
        try:
            with opener.open('http://127.0.0.1:8088/auth/code', timeout=2) as response:
                data = json.load(response)
                if data.get('code') == 200:
                    break
        except (OSError, ValueError):
            pass
        time.sleep(2)
    else:
        raise RuntimeError('Business readiness failed; inspect task-owned Docker app logs')
    receipt = {'repo': str(repo), 'commit': subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=repo, text=True).strip(),
        'jarSha256': sha(jar), 'schemaFiles': schema_hashes,
        'sourceStatusSha256': hashlib.sha256(subprocess.check_output(['git', 'status', '--porcelain'], cwd=repo)).hexdigest(),
        'apiUrl': 'http://127.0.0.1:8088', 'dockerProject': PROJECT, 'networkInternal': True,
        'build': 'passed', 'buildTests': 'skipped', 'readiness': 'auth-code-200', 'businessAcceptance': 'pending'}
    private_json(STATE / 'receipt.json', receipt)
    print('Local isolated API ready: http://127.0.0.1:8088; business acceptance pending', flush=True)


if __name__ == '__main__':
    main()
