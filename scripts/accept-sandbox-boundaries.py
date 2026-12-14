"""Real local Docker boundary experiments; these test the executor, not business quality."""
import json,os,sys,time
from pathlib import Path
from uuid import uuid4
ROOT=Path(__file__).resolve().parents[1]
STATE=ROOT/'.planning/2026-12-06-agent-platform-acceptance/platform'
os.environ.update(json.loads((STATE/'environment.json').read_text()))
sys.path.insert(0,str(ROOT/'backend'))
from app.runtime import sandbox,recovery
OUT=ROOT/'docs/agent-platform/evidence'/('sandbox-boundaries-'+uuid4().hex[:12]);OUT.mkdir()
ENV={'apiUrl':'http://127.0.0.1:8086','webUrl':'http://127.0.0.1:5274'}
receipt={'scope':'Direct sandbox boundary experiments; no graph or business verdict','checks':[]}

def save(): (OUT/'receipt.json').write_text(json.dumps(receipt,ensure_ascii=False,indent=2))

def execute(name,source,expected=None,timeout=180,cancel=False,executor=None):
    run_id='QX-'+uuid4().hex;calls=0
    def checkpoint():
        nonlocal calls
        calls+=1
        if cancel and calls>=4:raise RuntimeError('acceptance cancellation')
    started=time.monotonic();item={'name':name,'runId':run_id}
    try:
        result=sandbox.execute(run_id,source,ENV,checkpoint,executor=executor or sandbox.freeze_executor(needs_browser=False),timeout=timeout)
        item.update(exitCode=result['exitCode'],executor=result['executor'],results=result['results'])
        if expected:raise AssertionError('Expected boundary rejection: '+expected)
        assert result['exitCode']==0 and result['results'][0]['outcome']=='passed',result
        for file in result['files']:
            path=Path(file)
            if path.suffix in {'.json','.jsonl','.xml','.log'}:(OUT/(name+'-'+path.name)).write_bytes(path.read_bytes())
    except Exception as exc:
        item['error']=f'{type(exc).__name__}: {exc}'
        if not expected or expected not in str(exc):
            item['status']='failed';receipt['checks'].append(item);save();raise
    finally:
        filters=['--filter',f'label=quality.run={run_id}','--filter',f'label=quality.scope={recovery.scope()}']
        item['remainingContainers']=sandbox.command(['ps','-aq',*filters]).splitlines()
        item['remainingNetworks']=sandbox.command(['network','ls','-q',*filters]).splitlines()
        item['seconds']=round(time.monotonic()-started,2)
    assert not item['remainingContainers'] and not item['remainingNetworks'],item
    item['status']='passed';receipt['checks'].append(item);save();print(name+' passed',flush=True)

SUCCESS="""import json
from pathlib import Path
def test_result():
    Path('/output/results.jsonl').write_text(json.dumps({'id':'boundary','kind':'api','outcome':'passed'})+'\\n')
"""
execute('timeout','import time\ndef test_slow():\n    time.sleep(20)\n',expected='隔离执行超时',timeout=3)
execute('cancel','import time\ndef test_slow():\n    time.sleep(20)\n',expected='acceptance cancellation',cancel=True)
execute('output-cap',SUCCESS+"\ndef test_large():\n    with open('/output/large.bin','wb') as f:\n        for _ in range(33):f.write(b'x'*1024*1024)\n",expected='产物超过32MiB限制')
source="""import json,os,urllib.request,urllib.error,socket
from pathlib import Path
def test_network_and_filesystem():
    assert os.getuid()==1000
    assert not Path('/var/run/docker.sock').exists()
    assert 'APP_SECRET' not in os.environ and 'DATABASE_URL' not in os.environ
    try:
        Path('/etc/acceptance-write').write_text('blocked')
    except OSError:pass
    else:raise AssertionError('Root filesystem writable')
    response=urllib.request.urlopen(os.environ['API_TARGET']+'/api/products',timeout=10)
    assert response.status==200
    try:
        urllib.request.urlopen('http://host.docker.internal:8086/api/products',timeout=2)
    except (urllib.error.URLError,TimeoutError,socket.timeout):pass
    else:raise AssertionError('Direct host access bypassed fixed proxy')
    Path('/output/results.jsonl').write_text(json.dumps({'id':'boundary','kind':'api','outcome':'passed'})+'\\n')
"""
execute('network-and-filesystem',source)
# Change only a unique experiment tag, never the platform's runner tag.
alias='quality-image-pin-probe:'+uuid4().hex[:12]
sandbox.command(['tag','ai-quality-api-runner:1',alias]);old=sandbox.IMAGE
try:
    sandbox.IMAGE=alias;frozen=sandbox.freeze_executor(needs_browser=True)
    sandbox.command(['tag','nginx:1.28-alpine',alias])
    assert sandbox.command(['image','inspect',alias,'--format','{{.Id}}'])!=frozen['imageId']
    execute('immutable-image-id',SUCCESS,executor=frozen)
finally:
    sandbox.IMAGE=old;sandbox.command(['image','rm',alias])
receipt['status']='passed';save();print('Sandbox boundary acceptance passed: '+str(OUT),flush=True)
