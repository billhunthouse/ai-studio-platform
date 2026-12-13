"""Independent worker: python -m app.runtime.worker. Web never starts this thread."""
from __future__ import annotations
import argparse,os,signal,threading,time,logging
from uuid import uuid4
from langgraph.checkpoint.postgres import PostgresSaver
from langgraph.types import Command
from ..config import settings
from ..db import SessionLocal
from .. import knowledge_jobs
from . import service
from .graph import build
from .models import Run,Task

STOP=threading.Event()

def process(run_id,worker_id,checkpointer,worker_version=None):
    alive=threading.Event()
    def renew():
        while not alive.wait(10):
            if not service.heartbeat(run_id,worker_id): break
    thread=threading.Thread(target=renew,daemon=True);thread.start()
    try:
        with SessionLocal() as db:
            run=db.get(Run,run_id);task=db.get(Task,run.task_id)
            if run.graph_version!=(worker_version or service.graph_version()): raise RuntimeError('运行绑定的Graph版本与当前代码不同，请创建新运行')
            initial={'run_id':run.id,'project_id':run.project_id,'request':task.request,'environment':run.environment}
            decision=dict(run.approval)
        if initial['request'].get('kind') == 'automation-engine':
            from .automation import build as build_automation
            graph=build_automation(checkpointer)
        elif initial['request'].get('kind') in {'repository-profile', 'repository-design'}:
            from .repository_testing import build as build_repository
            graph=build_repository(checkpointer)
        elif initial['request'].get('kind') == 'retrieval-evaluation':
            from .retrieval_evaluation import build as build_evaluation
            graph=build_evaluation(checkpointer)
        elif initial['request'].get('kind') == 'model-semantic-evaluation':
            from .model_semantic_evaluation import build as build_semantic
            graph=build_semantic(checkpointer)
        elif initial['request'].get('kind') in {'commerce-agent-evaluation', 'commerce-agent-evaluation-v2'}:
            graph=None
        elif initial['request'].get('kind') == 'agent-capability':
            from .capabilities import build as build_capability
            graph=build_capability(checkpointer)
        else:
            graph=build(checkpointer)
        payload=Command(resume=decision) if decision else initial
        config={'configurable':{'thread_id':run_id},'recursion_limit':30}
        if initial['request'].get('kind') in {'commerce-agent-evaluation', 'commerce-agent-evaluation-v2'}:
            import asyncio
            from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
            from ..config import settings
            dsn=settings.database_url.replace('postgresql+psycopg://','postgresql://')
            async def run_commerce_evaluation():
                async with AsyncPostgresSaver.from_conn_string(dsn) as async_checkpointer:
                    await async_checkpointer.setup()
                    if initial['request'].get('kind') == 'commerce-agent-evaluation-v2':
                        from ..agent_evaluation.evaluation import build as build_commerce_evaluation
                    else:
                        from .commerce_agent_evaluation import build as build_commerce_evaluation
                    async_graph=build_commerce_evaluation(async_checkpointer)
                    return await async_graph.ainvoke(payload,config)
            result=asyncio.run(run_commerce_evaluation())
        else:
            result=graph.invoke(payload,config)
        with SessionLocal() as db:
            run=db.get(Run,run_id)
            if run.worker_id!=worker_id or run.status!='running' or not run.lease_until or run.lease_until<service.now(): return
            if run.cancel_requested:
                run.status='cancelled';run.finished_at=service.now()
            elif result.get('__interrupt__'):
                run.status='waiting_approval';run.stage='approval'
            else:
                run.status='completed';run.output=result.get('report',{});run.finished_at=service.now()
            run.worker_id=None;run.lease_until=None
            service.event(db,run_id,run.status);db.commit()
            if run.status == 'completed' and initial['request'].get('kind') == 'automation-engine' and run.output.get('finalStatus') == 'PASS':
                from ..automation.assets import verify_package
                try:
                    verify_package(db, run.project_id, initial['request']['prepared']['packageId'], run.id, run.output)
                    service.event(db, run.id, 'assets_verified')
                except (ValueError, OSError) as exc:
                    service.event(db, run.id, 'asset_verification_failed', error=str(exc)[:1000])
                db.commit()
    except Exception as exc:
        with SessionLocal() as db:
            run=db.get(Run,run_id)
            if run and run.worker_id==worker_id and run.status=='running':
                run.status='cancelled' if run.cancel_requested else 'failed'
                run.error=f'{type(exc).__name__}: {exc}'[:3000];run.finished_at=service.now()
                run.worker_id=None;run.lease_until=None
                service.event(db,run_id,run.status,error=run.error);db.commit()
    finally:
        alive.set();thread.join(timeout=2)


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--once',action='store_true');args=parser.parse_args()
    service.initialize();worker_id='worker-'+uuid4().hex[:16];worker_version=service.graph_version()
    dsn=settings.database_url.replace('postgresql+psycopg://','postgresql://')
    signal.signal(signal.SIGTERM,lambda *args:STOP.set())
    signal.signal(signal.SIGINT,lambda *args:STOP.set())
    from .recovery import reap_orphans
    def recover():
        while not STOP.is_set():
            try: reap_orphans()
            except Exception: logging.exception('Sandbox recovery sweep failed')
            STOP.wait(15)
    reaper = threading.Thread(target=recover, daemon=True); reaper.start()
    with PostgresSaver.from_conn_string(dsn) as checkpointer:
        checkpointer.setup()
        print(f'Quality worker ready: {worker_id}',flush=True)
        while not STOP.is_set():
            run_id=service.claim(worker_id)
            if run_id:
                print(f'Claimed {run_id}',flush=True);process(run_id,worker_id,checkpointer,worker_version)
            job_id=knowledge_jobs.claim(worker_id) if not STOP.is_set() else None
            if job_id:
                print(f'Indexing {job_id}',flush=True);knowledge_jobs.process(job_id,worker_id)
            if args.once: break
            if not run_id and not job_id: STOP.wait(1)
if __name__=='__main__':main()
