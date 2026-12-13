"""Model output is an operation proposal, never a new assertion or expected value."""
from copy import deepcopy

import pytest

from app.automation import model_mapper


@pytest.fixture(scope='session', autouse=True)
def prepare_database():
    yield


@pytest.fixture
def inputs():
    def asset(key, operations):
        return {'asset_id': key, 'operations': operations}
    def operation(name, action, parameters=None, path=None, locator=None):
        return {'name': name, 'action': action, 'parameters': parameters or [], 'path': path,
                'locator': locator, 'calls': []}
    package = {'assets': [asset('page.orders', [operation('open', 'navigate', path='/orders'),
        operation('open_detail', 'click', ['id'], locator={'value': 'a[href="/orders/{id}"]'})]),
        asset('business.login', [operation('login', 'compose', ['phone', 'code'])]),
        asset('api.orders', [operation('list', 'api_get', ['status', 'page', 'size'], '/api/orders')])]}
    assertions = [{'id': 'status', 'kind': 'api_json', 'oracle_id': 'oracle-status', 'json_path': 'data.order.status'}]
    case = {'id': 'case', 'steps': ['使用合成账户登录', '打开订单列表', '点击订单详情', '调用订单列表API'],
            'assertions': assertions}
    oracles = [{'id': 'oracle-status', 'expected': 'PREDECLARED'}]
    return case, package, oracles, {'id': 'test-order', 'status': 'PENDING_SHIP', 'page': 1, 'size': 10}


def test_model_selects_bounded_operations_and_preserves_oracles(inputs, monkeypatch):
    case, package, oracles, data = inputs
    before = deepcopy(inputs)
    def call(prompt, payload, schema, **kwargs):
        assert 'PREDECLARED' not in str(payload)
        assert 'page.orders.open' not in schema['properties']['step_2']['enum']
        return {'step_0': 'business.login.login', 'step_1': 'page.orders.open',
                'step_2': 'page.orders.open_detail', 'step_3': 'api.orders.list'}, {'inputTokens': 11, 'outputTokens': 12}
    monkeypatch.setattr(model_mapper.model_gateway, 'call', call)
    intent, trace = model_mapper.propose(*inputs)
    assert inputs == before
    assert intent['assertions'] == case['assertions']
    assert intent['steps'][0]['arguments'] == {'phone': {'secret': 'cPhone'}, 'code': {'secret': 'cSms'}}
    assert intent['steps'][2]['arguments'] == {'id': 'test-order'}
    assert intent['steps'][3]['arguments'] == {'status': 'PENDING_SHIP', 'page': 1, 'size': 10}
    assert intent['execution_policy']['login'] is True
    assert trace['inputTokens'] == 11


@pytest.mark.parametrize('bad', [
    {'step_0': 'business.login.login'},
    {'step_0': 'business.login.login', 'step_1': 'page.orders.open', 'step_2': 'page.orders.open', 'step_3': 'api.orders.list'},
    {'step_0': 'business.login.login', 'step_1': 'page.orders.open', 'step_2': 'page.orders.open_detail', 'step_3': 'api.orders.delete'},
    {'step_0': 'business.login.login', 'step_1': 'page.orders.open', 'step_2': 'page.orders.open_detail', 'step_3': 'api.orders.list', 'expected': 'changed'},
])
def test_model_cannot_omit_invent_or_replace_action_kind(inputs, monkeypatch, bad):
    monkeypatch.setattr(model_mapper.model_gateway, 'call', lambda *args, **kwargs: (bad, {'inputTokens': 11, 'outputTokens': 12}))
    with pytest.raises(model_mapper.MappingError) as error:
        model_mapper.propose(*inputs)
    assert error.value.trace['inputTokens'] == 11


def test_unresolved_is_not_fallback_success(inputs, monkeypatch):
    monkeypatch.setattr(model_mapper.model_gateway, 'call', lambda *args, **kwargs: (
        {'step_0': 'UNRESOLVED', 'step_1': 'page.orders.open', 'step_2': 'page.orders.open_detail', 'step_3': 'api.orders.list'},
        {'inputTokens': 7, 'outputTokens': 2}))
    with pytest.raises(model_mapper.MappingError, match='no reliable'):
        model_mapper.propose(*inputs)


def test_missing_oracle_never_calls_model(inputs, monkeypatch):
    case, package, _, data = inputs
    monkeypatch.setattr(model_mapper.model_gateway, 'call', lambda *args, **kwargs: pytest.fail('must not call model'))
    with pytest.raises(model_mapper.MappingError, match='Oracle'):
        model_mapper.propose(case, package, [], data)
