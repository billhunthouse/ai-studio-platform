"""Approval must bind all executable inputs, not merely the main pytest source."""
from copy import deepcopy
from unittest.mock import patch
import pytest
from app.runtime import execution_manifest as contracts, sandbox, service


def prepared(monkeypatch):
    monkeypatch.setattr(sandbox,'freeze_executor',lambda **kw:{'kind':kw.get('kind','pytest'),
        'image':'fixture','imageId':'sha256:'+'1'*64,'proxyImage':'proxy','proxyImageId':'sha256:'+'2'*64})
    state={'plan':{'capabilities':['api','performance','security']},
           'request':{'allowWrites':False,'performanceRequests':5,'maxP95Ms':1000,'maxErrorRate':0},
           'environment':{'apiUrl':'http://127.0.0.1:8086','webUrl':'http://127.0.0.1:5274'},
           'design':{'apiCases':[{'method':'GET','path':'/api/products','status':200}]},'script':'assert True\n'}
    manifest,performance=contracts.build(state,state['script'])
    state.update(executionManifest=manifest,manifestHash=service.digest(manifest),performanceScript=performance,
                 approval={'decision':'approved','manifestSha256':service.digest(manifest)})
    return state


def test_manifest_freezes_performance_and_executor_versions(monkeypatch):
    state=prepared(monkeypatch);contracts.verify(state)
    assert set(state['executionManifest']['scripts'])=={'test_generated.py','performance.js'}
    assert set(state['executionManifest']['executors'])=={'pytest','k6'}
    assert state['executionManifest']['tools']['bandit']
    assert 'iterations' in state['performanceScript'] and '/api/products' in state['performanceScript']


@pytest.mark.parametrize('field',['script','performanceScript','environment','approval','manifest','tool-version'])
def test_changed_executable_input_cannot_use_approval(monkeypatch,field):
    state=prepared(monkeypatch)
    if field in {'script','performanceScript'}:state[field]+='\n// changed'
    elif field=='environment':state['environment']={**state['environment'],'apiUrl':'http://127.0.0.1:9999'}
    elif field=='approval':state['approval']['manifestSha256']='0'*64
    elif field=='manifest':state['executionManifest']=deepcopy(state['executionManifest']);state['executionManifest']['allowWrites']=True
    else:monkeypatch.setattr(contracts.importlib.metadata,'version',lambda _: 'changed-version')
    with pytest.raises(RuntimeError):contracts.verify(state)


def test_image_verification_resolves_only_frozen_ids(monkeypatch):
    calls=[]
    monkeypatch.setattr(sandbox,'command',lambda args,**kw: calls.append(args) or args[2])
    executor={'kind':'pytest','image':'mutable-tag','imageId':'sha256:'+'1'*64,'proxyImageId':'sha256:'+'2'*64}
    sandbox.verify_executor(executor,'pytest')
    assert all(call[2].startswith('sha256:') for call in calls)
    with pytest.raises(ValueError):sandbox.verify_executor({**executor,'imageId':'mutable-tag'},'pytest')
    with pytest.raises(ValueError):sandbox.verify_executor(executor,'k6')
