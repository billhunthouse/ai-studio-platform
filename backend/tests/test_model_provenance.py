from copy import deepcopy
import pytest
from app.runtime import model_gateway as gateway

SNAPSHOT={'model':'qwen3:1.7b','modelDigest':'a'*64,'endpointSha256':'b'*64}

class Response:
    def __init__(self,body):self.body=body
    def raise_for_status(self):pass
    def json(self):return self.body


def test_request_hash_covers_actual_system_payload_schema_options(monkeypatch):
    requests=[]
    monkeypatch.setattr(gateway,'snapshot',lambda:dict(SNAPSHOT))
    def post(url,**kwargs):
        requests.append(deepcopy(kwargs['json']))
        return Response({'model':SNAPSHOT['model'],'done':True,'message':{'content':'{"ok":true}'},'prompt_eval_count':3,'eval_count':4})
    monkeypatch.setattr(gateway,'checked_post',post)
    _,trace=gateway.call('system',{'input':'one'},{'type':'object'},expected_model=SNAPSHOT)
    assert trace['requestSha256']==gateway.digest(requests[0])
    assert trace['promptSha256']==gateway.digest('system'+gateway.SYSTEM_SUFFIX)
    _,other=gateway.call('system',{'input':'two'},{'type':'object'})
    assert trace['requestSha256']!=other['requestSha256']
    assert trace['modelDigest']=='a'*64 and trace['inputTokens']==3


def test_changed_model_is_rejected_before_request(monkeypatch):
    monkeypatch.setattr(gateway,'snapshot',lambda:dict(SNAPSHOT))
    monkeypatch.setattr(gateway,'checked_post',lambda *a,**k:pytest.fail('Should not call model'))
    with pytest.raises(RuntimeError,match='快照'):gateway.call('s',{}, {},expected_model={**SNAPSHOT,'modelDigest':'c'*64})


def test_changed_model_during_request_rejected(monkeypatch):
    snapshots=iter([SNAPSHOT,{**SNAPSHOT,'modelDigest':'c'*64}])
    monkeypatch.setattr(gateway,'snapshot',lambda:next(snapshots))
    monkeypatch.setattr(gateway,'checked_post',lambda *a,**k:Response({'model':SNAPSHOT['model'],'done':True,'message':{'content':'{}'}}))
    with pytest.raises(RuntimeError,match='期间'):gateway.call('s',{}, {})


def test_invalid_json_retains_raw_response_and_provenance(monkeypatch):
    monkeypatch.setattr(gateway,'snapshot',lambda:dict(SNAPSHOT))
    monkeypatch.setattr(gateway,'checked_post',lambda *a,**k:Response({'model':SNAPSHOT['model'],'done':True,'message':{'content':'{broken'}}))
    with pytest.raises(gateway.ModelOutputError) as error:gateway.call('s',{}, {})
    assert error.value.raw=='{broken' and error.value.trace['responseSha256']
