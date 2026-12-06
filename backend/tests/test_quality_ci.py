"""A completed workflow is not automatically a green CI gate."""
from copy import deepcopy
import importlib.util
from pathlib import Path
import pytest
spec=importlib.util.spec_from_file_location('quality_ci',Path(__file__).resolve().parents[2]/'scripts/quality-ci.py')
ci=importlib.util.module_from_spec(spec);spec.loader.exec_module(ci)


def passing():
    manifest={'graphVersion':'version1'};sha=ci.digest(manifest)
    return {'status':'completed','graphVersion':'version1','approval':{'decision':'approved','manifestSha256':sha},
            'artifacts':[{'name':'execution-manifest.json','sha256':sha,'content':manifest}],
            'output':{'verdict':'pass','source':'platform-executor','planned':1,'executed':1,'integrityIssues':[],
                      'manifestSha256':sha,'evaluation':{'expected':[{'kind':'api','id':'a'}]},
                      'results':[{'kind':'api','id':'a','outcome':'passed'}]}}


def test_pass_and_block_have_distinct_exit_codes():
    run=passing();assert ci.classify(run)[0]==0
    run['output']['verdict']='block';assert ci.classify(run)[0]==1


@pytest.mark.parametrize('status,code',[('queued',3),('running',3),('waiting_approval',3),('cancelled',2),('failed',2),('rejected',2),('unknown',2)])
def test_non_success_states_never_turn_green(status,code):
    run=passing();run['status']=status;assert ci.classify(run)[0]==code


@pytest.mark.parametrize('mutation',['duplicate','missing','unknown','skipped','wrong-denominator','empty-plan','manifest','approval','graph','source'])
def test_forged_pass_with_incomplete_evidence_is_rejected(mutation):
    run=passing();out=run['output']
    if mutation=='duplicate':out['results']*=2
    elif mutation=='missing':out['results']=[]
    elif mutation=='unknown':out['results'][0]['id']='other'
    elif mutation=='skipped':out['results'][0]['outcome']='skipped'
    elif mutation=='wrong-denominator':out['planned']=2
    elif mutation=='empty-plan':out['evaluation']['expected']=[]
    elif mutation=='manifest':run['artifacts'][0]['content']['graphVersion']='other'
    elif mutation=='approval':run['approval']={}
    elif mutation=='graph':run['graphVersion']='other'
    elif mutation=='source':out['source']='simulation'
    assert ci.classify(run)[0]==2


@pytest.mark.parametrize('field,value',[('output',None),('approval',None),('artifacts',None)])
def test_malformed_payload_is_failure_not_crash(field,value):
    run=passing();run[field]=value
    assert ci.classify(run)[0]==2


def test_invalid_result_identity_is_rejected():
    run=passing();run['output']['results'][0]['id']=[]
    assert ci.classify(run)[0]==2
