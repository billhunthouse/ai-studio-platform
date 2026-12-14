"""Launch a separate local platform DB/API/UI/worker without copying user data."""
from __future__ import annotations
import argparse,json,os,secrets,signal,socket,subprocess,time
import httpx
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
STATE=ROOT/'.planning/2026-12-06-agent-platform-acceptance/platform'
DB_NAME='ai_quality_acceptance'

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--restart',action='store_true',help='Reload only owned acceptance API and worker')
    args=parser.parse_args()
    STATE.mkdir(parents=True,exist_ok=True)
    secret_file=STATE/'credentials.json'
    if not secret_file.exists():
        secret_file.write_text(json.dumps({'email':'zhangwei@corp.com','password':secrets.token_urlsafe(18),'appSecret':secrets.token_urlsafe(48)}))
        secret_file.chmod(0o600)
    creds=json.loads(secret_file.read_text())
    sql=['docker','exec','ai-test-platform-postgres','psql','-U','ai','-d','postgres','-tAc']
    exists=subprocess.check_output([*sql,f"SELECT 1 FROM pg_database WHERE datname='{DB_NAME}'"],text=True).strip()
    if not exists:
        subprocess.run([*sql,'CREATE DATABASE '+DB_NAME],check=True,stdout=subprocess.DEVNULL)
        schema=subprocess.check_output(['docker','exec','ai-test-platform-postgres','pg_dump','-U','ai','--schema-only','--no-owner','--no-privileges','ai_test_platform'])
        subprocess.run(['docker','exec','-i','ai-test-platform-postgres','psql','-U','ai','-d',DB_NAME,'-v','ON_ERROR_STOP=1'],input=schema,check=True,stdout=subprocess.DEVNULL)
    env={**os.environ,'DATABASE_URL':f'postgresql+psycopg://ai:ai_local_password@127.0.0.1:55432/{DB_NAME}',
         'APP_ENV':'test','APP_SECRET':creds['appSecret'],'SEED_ADMIN_PASSWORD':creds['password'],
         'FRONTEND_URL':'http://127.0.0.1:8444','VITE_API_BASE_URL':'http://127.0.0.1:8001/api/v1',
         'UPLOAD_DIR':str(STATE/'uploads'),'COOKIE_SECURE':'false','QUALITY_MODEL_TIMEOUT_SECONDS':'600'}
    # This private file is for reproducible worker/test startup; never included in course material.
    (STATE/'environment.json').write_text(json.dumps({k:env[k] for k in ['DATABASE_URL','APP_ENV','APP_SECRET','SEED_ADMIN_PASSWORD','FRONTEND_URL','UPLOAD_DIR','COOKIE_SECURE','QUALITY_MODEL_TIMEOUT_SECONDS']}))
    (STATE/'environment.json').chmod(0o600)
    py=str(ROOT/'backend/.venv/bin/python')
    commands=[('api',8001,ROOT/'backend',[py,'-m','uvicorn','app.main:app','--host','127.0.0.1','--port','8001']),
              ('ui',8444,ROOT,['pnpm','exec','vite','--host','127.0.0.1','--port','8444','--strictPort'])]
    process_file=STATE/'processes.json'
    launched=json.loads(process_file.read_text()) if process_file.exists() else {}
    worker_file=STATE/'worker-process.json'
    if args.restart:
        owned=[('api',launched.get('api',{}),'--port 8001')]
        if worker_file.exists(): owned.append(('worker',json.loads(worker_file.read_text()),'app.runtime.worker'))
        for name,record,signature in owned:
            pid=record.get('pid')
            if not pid: continue
            process=subprocess.run(['ps','-p',str(pid),'-o','args='],capture_output=True,text=True)
            if process.returncode: continue
            if signature not in process.stdout or py not in process.stdout:
                raise RuntimeError('Refusing to stop an unrelated '+name+' process')
            os.kill(pid,signal.SIGTERM)
            for _ in range(50):
                if subprocess.run(['ps','-p',str(pid)],stdout=subprocess.DEVNULL).returncode:break
                time.sleep(.1)
            else: raise RuntimeError(name+' is still stopping; wait for active work to finish')
    for name,port,cwd,cmd in commands:
        try:
            with socket.create_connection(('127.0.0.1',port),timeout=.2): print(f'{name}: existing listener retained');continue
        except OSError: pass
        with (STATE/(name+'.log')).open('w') as log:
            process=subprocess.Popen(cmd,cwd=cwd,env=env,stdout=log,stderr=subprocess.STDOUT,start_new_session=True)
        launched[name]={'pid':process.pid,'port':port};print(f'{name} started on {port}',flush=True)
    process_file.write_text(json.dumps(launched,indent=2))
    worker_alive=False
    if worker_file.exists():
        record=json.loads(worker_file.read_text())
        process=subprocess.run(['ps','-p',str(record['pid']),'-o','args='],capture_output=True,text=True)
        worker_alive=process.returncode==0 and py in process.stdout and 'app.runtime.worker' in process.stdout
    if not worker_alive:
        with (STATE/'worker.log').open('a') as log:
            process=subprocess.Popen([py,'-m','app.runtime.worker'],cwd=ROOT/'backend',env=env,
                                     stdout=log,stderr=subprocess.STDOUT,start_new_session=True)
        worker_file.write_text(json.dumps({'pid':process.pid}));print('Independent acceptance worker started')
    deadline=time.monotonic()+30
    with httpx.Client(trust_env=False,timeout=2) as client:
        while time.monotonic()<deadline:
            try:
                health=client.get('http://127.0.0.1:8001/healthz')
                ui=client.get('http://127.0.0.1:8444')
                if health.status_code==200 and ui.status_code==200:break
            except httpx.HTTPError:pass
            time.sleep(.25)
        else:raise RuntimeError('Acceptance services did not become healthy within 30 seconds; inspect private process logs')
    current=json.loads(worker_file.read_text())
    if subprocess.run(['ps','-p',str(current['pid'])],stdout=subprocess.DEVNULL).returncode:
        raise RuntimeError('Acceptance Worker exited during startup; inspect worker.log')
    print('Acceptance services ready: http://127.0.0.1:8444 ; credentials stay in private planning files.')
if __name__=='__main__': main()
