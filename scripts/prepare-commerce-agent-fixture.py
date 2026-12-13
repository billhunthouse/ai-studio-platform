"""Create task-owned synthetic customers and, on request, one unpaid test order.

Runs only against the existing local commerce acceptance instance. Credentials are
stored with owner-only permissions in the ignored task directory, never printed.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
from pathlib import Path
from uuid import uuid4

import httpx

ROOT = Path(__file__).resolve().parents[1]
DIRECTORY = ROOT / '.planning/2026-12-13-ecommerce-llm-independent-evaluation'
FIXTURE = DIRECTORY / 'commerce-fixture.json'
CONTAINER = 'agent-commerce-acceptance-postgres-1'
PHONES = ('19900006131', '19900006132')
BASE = 'http://127.0.0.1:8086/api'


def assert_isolated() -> None:
    config = json.loads(subprocess.check_output(['docker', 'inspect', CONTAINER], text=True))[0]
    ports = config['NetworkSettings']['Ports']['5432/tcp']
    assert any(port['HostIp'] == '127.0.0.1' and port['HostPort'] == '55434' for port in ports)
    env = dict(item.split('=', 1) for item in config['Config']['Env'] if '=' in item)
    assert env['POSTGRES_DB'] == 'shang'
    if not FIXTURE.exists():
        query = "SELECT count(*) FROM identity.customer WHERE phone IN ('19900006131','19900006132')"
        count = subprocess.check_output(['docker', 'exec', CONTAINER, 'psql', '-U', env['POSTGRES_USER'], '-d', 'shang', '-Atc', query], text=True).strip()
        assert count == '0', 'Synthetic account identifiers already in use; do not modify them'


def request(client, method, path, **kwargs):
    response = client.request(method, path, **kwargs)
    response.raise_for_status()
    body = response.json()
    assert body['code'] == 0, {'path': path, 'code': body['code']}
    return body['data']


def save(data):
    DIRECTORY.mkdir(parents=True, exist_ok=True)
    descriptor = os.open(FIXTURE, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    os.fchmod(descriptor, 0o600)
    with os.fdopen(descriptor, 'w') as file:
        json.dump(data, file, ensure_ascii=False, indent=2)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--order', action='store_true')
    args = parser.parse_args()
    assert_isolated()
    fixture = json.loads(FIXTURE.read_text()) if FIXTURE.exists() else {'scope': 'commerce-agent-eval-20261213', 'accounts': []}
    assert fixture['scope'] == 'commerce-agent-eval-20261213'
    previous = fixture.get('accounts', [])
    with httpx.Client(base_url=BASE, timeout=20, trust_env=False) as client:
        accounts = []
        for index, phone in enumerate(PHONES):
            login = request(client, 'POST', '/auth/login', json={'phone': phone, 'code': '123456', 'clientType': 'web'})
            account = {'customerId': str(login['customer']['id']), 'token': login['accessToken']}
            if previous:
                assert account['customerId'] == previous[index]['customerId']
            accounts.append(account)
        fixture['accounts'] = accounts
        save(fixture)
        token = accounts[0]['token']
        client.headers['Authorization'] = 'Bearer ' + token
        request(client, 'PUT', '/me', json={'nickname': 'Agent能力验证合成顾客'})
        addresses = request(client, 'GET', '/addresses')
        own = next((item for item in addresses if item.get('detail') == '隔离合成测试地址，不发货'), None)
        if not own:
            address_id = request(client, 'POST', '/addresses', json={'name': '合成验收顾客', 'phone': PHONES[0], 'province': '测试省', 'city': '测试市', 'district': '隔离区', 'detail': '隔离合成测试地址，不发货', 'isDefault': True})
        else:
            address_id = own['id']
        fixture['addressId'] = str(address_id)
        if args.order:
            current = request(client, 'GET', '/orders/' + fixture['orderId']) if fixture.get('orderId') else None
            if current and current['order']['status'] == 'PENDING_PAY':
                print('Existing task order remains unpaid; reusing it')
            else:
                product = request(client, 'GET', '/products/111')
                sku = next(item for item in product['skus'] if item['availableStock'] > 0)
                key = 'agent-eval-' + uuid4().hex
                order = request(client, 'POST', '/orders', json={'addressId': address_id, 'skuId': sku['skuId'], 'quantity': 1, 'idempotentKey': key})
                fixture['orderId'] = str(order['orderId'])
                fixture['orderKey'] = key
                actual = request(client, 'GET', '/orders/' + fixture['orderId'])
                assert str(actual['order']['customerId']) == accounts[0]['customerId']
                assert actual['order']['status'] == 'PENDING_PAY'
        save(fixture)
    print(json.dumps({'scope': fixture['scope'], 'customers': len(accounts), 'orderPrepared': bool(fixture.get('orderId')), 'credentialsPrinted': False}, ensure_ascii=False))


if __name__ == '__main__':
    main()
