"""Mutation tests use a preserved real acceptance receipt; they never claim new tool execution."""
import json
from copy import deepcopy
from pathlib import Path
import pytest
from app.quality.trajectory_audit import evaluate

ROOT=Path(__file__).resolve().parents[2]

def receipt(name='commerce-tools'):
    return json.loads((ROOT/f'docs/agent-platform/evidence/trial-20261206T073005-98c8cc/{name}.json').read_text(encoding='utf-8'))


def raw_evidence(run):
    folder=ROOT/'docs/agent-platform/evidence/trial-20261206T073005-98c8cc'/run['id']
    return {name:(folder/name).read_text(encoding='utf-8') for name in ('results.jsonl','.exit-code')}


def audit(run):return evaluate(run,{a['id']:True for a in run['artifacts']},raw_evidence(run))

@pytest.mark.parametrize('name',['commerce-pass','commerce-intentional-failure','commerce-tools'])
def test_preserved_real_trajectories(name):
    result=audit(receipt(name));assert result['verdict']=='pass',result
    assert result['qualityVerdict']==('block' if name=='commerce-intentional-failure' else 'pass')

@pytest.mark.parametrize('mutation',['missing-node','wrong-version','missing-event','early-execute','event-approval','manifest','script','executor','missing-junit','missing-k6','scan-origin','missing-tool','report','file-hash','raw-result','raw-exit'])
def test_each_missing_or_tampered_evidence_blocks(mutation):
    run=receipt();art={a['name']:a for a in run['artifacts']};steps={s['name']:s for s in run['steps']}
    files={a['id']:True for a in run['artifacts']};raw=raw_evidence(run)
    if mutation=='missing-node':run['steps'].pop()
    if mutation=='wrong-version':run['steps'][0]['version']='other'
    if mutation=='missing-event':run['events'].pop(2)
    if mutation=='early-execute':
        review=next(i for i,e in enumerate(run['events']) if e['kind']=='reviewed')
        execute=next(i for i,e in enumerate(run['events']) if e['kind']=='node_started' and e['detail']['node']=='execute')
        run['events'][review],run['events'][execute]=run['events'][execute],run['events'][review]
    if mutation=='event-approval':next(e for e in run['events'] if e['kind']=='reviewed')['detail']['reviewerId']='other'
    if mutation=='manifest':run['approval']['manifestSha256']='wrong'
    if mutation=='script':art['test_generated.py']['content']['source']+='\n# changed'
    if mutation=='executor':steps['execute']['output']['execution']['executor']['imageId']='sha256:other'
    if mutation=='missing-junit':run['artifacts'].remove(art['junit.xml'])
    if mutation=='missing-k6':run['artifacts'].remove(art['performance/k6.json'])
    if mutation=='scan-origin':art['security-report.json']['provenance']['origin']='external'
    if mutation=='missing-tool':steps['tools']['output']['toolResults'].pop()
    if mutation=='report':run['output']['results']=[]
    if mutation=='file-hash':files[art['results.jsonl']['id']]=False
    if mutation=='raw-result':raw['results.jsonl']='{}\n'
    if mutation=='raw-exit':raw['.exit-code']='2'
    assert evaluate(run,files,raw)['verdict']=='block'
