"""Nested Allure artifacts stay inside the private evidence directory."""
import hashlib
import importlib.util
from pathlib import Path

import httpx
import pytest


@pytest.fixture(scope='session', autouse=True)
def prepare_database():
    yield


@pytest.fixture
def module():
    path = Path(__file__).resolve().parents[2] / 'scripts' / 'accept-automation-order-mvp.py'
    spec = importlib.util.spec_from_file_location('acceptance_download_test', path)
    value = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(value)
    return value


def test_nested_allure_artifacts_are_downloaded(module, monkeypatch, tmp_path):
    payload = b'{"fixture":true}'
    platform = module.Platform.__new__(module.Platform)
    platform.client = httpx.Client(
        base_url='http://platform.test',
        transport=httpx.MockTransport(lambda _: httpx.Response(200, content=payload)),
    )
    monkeypatch.setattr(module, 'EVIDENCE', tmp_path)
    artifacts = [{'id': 'raw-1', 'name': 'allure-raw/raw-result.json', 'download': True,
                  'sha256': hashlib.sha256(payload).hexdigest()},
                 {'id': 'derived-1', 'name': 'allure-results/attachment.json', 'download': True,
                  'sha256': hashlib.sha256(payload).hexdigest()}]
    hashes = platform.download_evidence('QX-' + 'a' * 32, {'artifacts': artifacts})
    assert set(hashes) == {'allure-raw/raw-result.json', 'allure-results/attachment.json'}
    for name in hashes:
        path = tmp_path / ('run-QX-' + 'a' * 32) / name
        assert path.is_file() and path.read_bytes() == payload
        assert path.stat().st_mode & 0o777 == 0o600
        assert path.resolve().is_relative_to(tmp_path)


@pytest.mark.parametrize('name', ['/etc/passwd', '../escape', 'nested//bad', 'nested\\bad', 'nested/\x00bad'])
def test_unsafe_artifact_names_are_rejected(module, monkeypatch, tmp_path, name):
    monkeypatch.setattr(module, 'EVIDENCE', tmp_path)
    platform = module.Platform.__new__(module.Platform)
    payload = b'no secrets'
    platform.client = httpx.Client(transport=httpx.MockTransport(lambda _: httpx.Response(200, content=payload)))
    with pytest.raises(RuntimeError, match='unsafe Runtime artifact name'):
        platform.download_evidence('run', {'artifacts': [{'id': 'bad', 'name': name, 'download': True,
                                                         'sha256': hashlib.sha256(payload).hexdigest()}]})
