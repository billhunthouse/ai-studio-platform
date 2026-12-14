"""SIGKILL a dedicated local sandbox executor with the production heartbeat and reaper.
This is a resource recovery experiment, not a complete graph restart or business pass.
"""
from __future__ import annotations
import json,os,signal,subprocess,sys,time,threading
from datetime import timedelta
from pathlib import Path
from uuid import uuid4
ROOT=Path(__file__).resolve().parents[1]
STATE=ROOT/'.planning/2026-12-06-agent-platform-acceptance/platform'
os.environ.update(json.loads((STATE/'environment.json').read_text()))
sys.path.insert(0,str(ROOT/'backend'))
import app.models  # Register the referenced projects table before creating runtime rows.
from app.db import SessionLocal
from app.runtime import service,sandbox,recovery
from app.runtime.models import Run,Task,Event
from sqlalchemy import select


def child(run_id):
    def renew():
        while True:
            if not service.heartbeat(run_id,'recovery-acceptance'):return
            time.sleep(5)
    threading.Thread(target=renew,daemon=True).start()
    source='import time\ndef test_slow():\n    time.sleep(300)\n'
    sandbox.execute(run_id,source,{'apiUrl':'http://127.0.0.1:8086','webUrl':'http://127.0.0.1:5274'},
                    lambda:service.check_cancel(run_id),executor=sandbox.freeze_executor(needs_browser=False),timeout=360)


def main():
    OUT=ROOT/'docs/agent-platform/evidence'/('runtime-recovery-'+uuid4().hex[:12]);OUT.mkdir()
    with SessionLocal.begin() as db:
        task=Task(id=service.identifier('QT'),project_id='ecommerce',idempotency_key=uuid4().hex,
                  request_hash=service.digest({'experiment':'sandbox-executor-sigkill'}),
                  request={'requirement':'隔离执行进程强杀与资源回收实验（非业务验收）','experiment':'sandbox-executor-sigkill','businessValidation':False},created_by='local-acceptance')
        db.add(task);db.flush()
        run=Run(id=service.identifier('QX'),task_id=task.id,project_id='ecommerce',status='running',
                graph_version=service.graph_version(),environment={'name':'local recovery experiment'},
                worker_id='recovery-acceptance',lease_until=service.now()+timedelta(seconds=45))
        db.add(run);db.flush();run_id=run.id
    receipt={'runId':run_id,'scope':'Dedicated executor SIGKILL with production heartbeat/sandbox/reaper; not full graph or business validation'}
    filters=['--filter',f'label=quality.run={run_id}','--filter',f'label=quality.scope={recovery.scope()}']
    with (OUT/'executor.log').open('w') as log:
        process=subprocess.Popen([sys.executable,__file__,'--child',run_id],stdout=log,stderr=subprocess.STDOUT)
    try:
        deadline=time.monotonic()+30
        while time.monotonic()<deadline:
            ids=sandbox.command(['ps','-q',*filters]).splitlines()
            if len(ids)==2:break
            if process.poll() is not None:raise RuntimeError('Executor exited before SIGKILL')
            time.sleep(.3)
        else:raise TimeoutError('Sandbox resources were not created')
        assert recovery.reap_orphans()==[], 'Healthy active resources must survive'
        receipt['beforeKill']=ids
        os.kill(process.pid,signal.SIGKILL);process.wait(timeout=5)
        receipt['exitCode']=process.returncode;assert process.returncode==-signal.SIGKILL
        assert len(sandbox.command(['ps','-q',*filters]).splitlines())==2
        receipt['resourcesSurvivedProcessKill']=True
        with SessionLocal() as db:receipt['leaseExpiresAt']=db.get(Run,run_id).lease_until.isoformat()
        print('Dedicated executor killed; waiting for real lease expiry',flush=True)
        started=time.monotonic();deadline=started+75;removed=[]
        while time.monotonic()<deadline:
            removed.extend(recovery.reap_orphans())
            containers=sandbox.command(['ps','-aq',*filters]).splitlines()
            networks=sandbox.command(['network','ls','-q',*filters]).splitlines()
            if not containers and not networks:break
            time.sleep(2)
        else:raise TimeoutError('Orphan resources were not reclaimed')
        with SessionLocal() as db:
            run=db.get(Run,run_id)
            assert run.status=='failed' and not run.worker_id
            events=[{'kind':e.kind,'detail':e.detail} for e in db.scalars(select(Event).where(Event.run_id==run_id))]
        assert not service.heartbeat(run_id,'recovery-acceptance')
        receipt.update(status='passed',waitSeconds=round(time.monotonic()-started,2),removed=removed,events=events,
                       runStatus=run.status,remainingContainers=containers,remainingNetworks=networks)
        (OUT/'receipt.json').write_text(json.dumps(receipt,ensure_ascii=False,indent=2))
        print('Recovery acceptance passed: '+str(OUT),flush=True)
    finally:
        if process.poll() is None:process.kill();process.wait(timeout=5)
        with SessionLocal.begin() as db:
            row=db.get(Run,run_id)
            if row.status=='running':row.status='cancelled';row.finished_at=service.now()
        recovery.reap_orphans()

if __name__=='__main__':
    if len(sys.argv)>1 and sys.argv[1]=='--child':child(sys.argv[2])
    else:main()
