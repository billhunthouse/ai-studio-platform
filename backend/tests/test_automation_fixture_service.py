"""Synthetic authorization is explicit and cannot silently approve business cases."""
from copy import deepcopy
from uuid import uuid4

import pytest
from sqlalchemy import delete

from app.automation import service
from app.db import SessionLocal
from app.models import Document


@pytest.fixture
def contract():
    key = uuid4().hex
    return {'status': 'authorized_fixture', 'source': 'authorized-acceptance-fixture',
        'fixtureId': 'fixture-' + key, 'fixtureVersion': '1', 'caseId': 'AUTO-' + key,
        'basis': 'User-authorized synthetic order query only', 'authority': 'current-task-explicit-authorization',
        'sourceManifestHash': 'a' * 64, 'steps': ['query'], 'checks': ['status'],
        'intent': {'steps': [{'id': 'query', 'asset_id': 'api.orders', 'operation': 'list'}],
                   'assertions': [{'id': 'status', 'kind': 'api_status', 'oracle_id': 'o-status',
                                   'api_asset_id': 'api.orders', 'api_operation': 'list'}],
                   'coverage': {'steps': {'0': ['query']}, 'assertions': {'0': ['status']}}},
        'assertions': [{'id': 'o-status', 'expected': 401, 'basis': 'Frozen synthetic unauthenticated access contract'}]}


def test_fixture_requires_explicit_approval_and_never_uses_business_status(app_client, contract):
    with SessionLocal() as db:
        fixture = service.register_fixture(db, 'ecommerce', contract)
        with pytest.raises(ValueError, match='authorization'):
            service.register_fixture_oracles(db, 'ecommerce', 'developer', fixture['id'])
        with pytest.raises(ValueError, match='authorization'):
            service.fixture_case_record(db, 'ecommerce', fixture['id'])
        approval = service.approve_fixture_oracles(db, 'ecommerce', fixture['id'], 'reviewer', 'Explicit user-authorized isolated fixture contract')
        assert approval['scope'] == 'authorized-synthetic-acceptance-not-business-approval'
        assert service.approve_fixture_oracles(db, 'ecommerce', fixture['id'], 'reviewer', 'Repeated explicit authorization note')['id'] == approval['id']
        case = service.fixture_case_record(db, 'ecommerce', fixture['id'])
        assert case['status'] == 'authorized_fixture'
        assert case['fixtureHash'] == fixture['fixtureHash']
        oracles = service.register_fixture_oracles(db, 'ecommerce', 'different-actor', fixture['id'])
        assert oracles[0]['oracle']['approved_by'] == 'reviewer'
        assert oracles[0]['oracle']['source_hash'] == fixture['fixtureHash']
        db.rollback()


def test_fixture_cannot_override_project_or_duplicate_assertion(contract):
    with SessionLocal() as db:
        with pytest.raises(ValueError, match='unknown'):
            service.register_fixture(db, 'ecommerce', {**contract, 'projectId': 'other'})
        bad = deepcopy(contract); bad['assertions'] *= 2
        with pytest.raises(ValueError, match='unique'):
            service.register_fixture(db, 'ecommerce', bad)


def test_fixture_cannot_overwrite_existing_case(app_client, contract):
    with SessionLocal() as db:
        db.add(Document(collection='testCases', doc_id=contract['caseId'], data={'id': contract['caseId'], 'projectId': 'ecommerce', 'status': '待评审'}))
        db.flush()
        fixture = service.register_fixture(db, 'ecommerce', contract)
        service.approve_fixture_oracles(db, 'ecommerce', fixture['id'], 'reviewer', 'Explicit synthetic only, never replace real case')
        with pytest.raises(ValueError, match='overwrite'):
            service.fixture_case_record(db, 'ecommerce', fixture['id'])
        db.rollback()


def test_fixture_oracle_rejects_replaced_expectation(app_client, contract):
    with SessionLocal() as db:
        fixture = service.register_fixture(db, 'ecommerce', contract)
        service.approve_fixture_oracles(db, 'ecommerce', fixture['id'], 'reviewer', 'Explicit fixed synthetic source reviewed')
        original = service.register_fixture_oracles(db, 'ecommerce', 'reviewer', fixture['id'])[0]['oracle']
        with pytest.raises(ValueError, match='differs'):
            service.approve_oracle(db, 'ecommerce', 'reviewer', {**original, 'expected': 200})
        with pytest.raises(LookupError):
            service.read(db, service.FIXTURES, fixture['id'], 'payment')
        db.rollback()
