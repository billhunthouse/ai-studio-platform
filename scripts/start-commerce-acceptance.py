"""Start the user-selected local commerce project against an isolated acceptance DB."""
from __future__ import annotations
import argparse, json, os, secrets, shutil, socket, subprocess, time
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
STATE=ROOT/'.planning/2026-12-06-agent-platform-acceptance/commerce'

def listening(port):
    try:
        with socket.create_connection(('127.0.0.1',port),timeout=.5): return True
    except OSError: return False

def main():
    parser=argparse.ArgumentParser(); parser.add_argument('--repo',default='/Users/imac/Downloads/E_commerce/shang-pivot')
    args=parser.parse_args(); repo=Path(args.repo).resolve()
    if not (repo/'backend/pom.xml').is_file(): raise SystemExit('Not a shang-pivot checkout')
    STATE.mkdir(parents=True,exist_ok=True)
    envfile=STATE/'runtime.env'
    if not envfile.exists():
        envfile.write_text('ACCEPTANCE_DB_PASSWORD='+secrets.token_urlsafe(24)+'\n')
        envfile.chmod(0o600)
    password=envfile.read_text().split('=',1)[1].strip()
    env={**os.environ,'ACCEPTANCE_DB_PASSWORD':password}
    compose=['docker','compose','-p','agent-commerce-acceptance','--env-file',str(envfile),'-f',str(ROOT/'deploy/acceptance/compose.yml')]
    subprocess.run([*compose,'up','-d','--wait','postgres','redis'],env=env,check=True)
    buildlog=STATE/'build.log'
    with buildlog.open('w') as log:
        subprocess.run([shutil.which('mvn') or str(repo/'backend/mvnw'),'-pl','shang-server','-am','install','-DskipTests'],cwd=repo/'backend',env=env,stdout=log,stderr=subprocess.STDOUT,check=True)
    launch_env={**env,'SERVER_PORT':'8086','DB_URL':'jdbc:postgresql://127.0.0.1:55434/shang?sslmode=disable',
                'DB_USERNAME':'shang','DB_PASSWORD':password,'REDIS_HOST':'127.0.0.1','REDIS_PORT':'56380','REDIS_PASSWORD':'',
                'JWT_SECRET':secrets.token_urlsafe(48)}
    processes={}
    commands=[('backend',8086,repo/'backend',[shutil.which('mvn') or './mvnw','-pl','shang-server','spring-boot:run']),
              ('admin',5273,repo/'shang-admin-web',['npm','run','dev','--','--host','127.0.0.1','--port','5273','--strictPort']),
              ('mall',5274,repo/'shang-mall',['npm','run','dev','--','--host','127.0.0.1','--port','5274','--strictPort'])]
    for name,port,cwd,cmd in commands:
        if listening(port):
            print(f'{name}: port {port} already listening; not replacing existing process',flush=True)
            continue
        with (STATE/(name+'.log')).open('w') as log:
            process=subprocess.Popen(cmd,cwd=cwd,env=launch_env,stdout=log,stderr=subprocess.STDOUT,start_new_session=True)
        processes[name]={'pid':process.pid,'port':port,'log':str(STATE/(name+'.log'))}
        print(f'Started {name}: pid={process.pid}, port={port}',flush=True)
    (STATE/'processes.json').write_text(json.dumps(processes,indent=2))
    print('Processes launched; health and business verification are separate acceptance steps.',flush=True)
if __name__=='__main__': main()
