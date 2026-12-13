"""Docker execution boundary. Only the worker calls this module."""
from __future__ import annotations
import io,json,os,re,selectors,subprocess,tarfile,tempfile,time
from pathlib import Path
from urllib.parse import urlsplit
from ..config import settings
from .recovery import labels

IMAGE='ai-quality-runner:1'
MAX_OUTPUT=32*1024*1024

def command(args,*,timeout=30):
    p=subprocess.run(['docker',*args],capture_output=True,text=True,timeout=timeout)
    if p.returncode: raise RuntimeError('Docker操作失败：'+p.stderr[-1200:])
    return p.stdout.strip()

def policy():
    return {'version':1, 'memoryMiB':1536, 'cpus':1.5, 'pidsLimit':256, 'timeoutSeconds':180,
            'outputLimitBytes':MAX_OUTPUT, 'network':'internal-fixed-proxy', 'readOnly':True, 'user':'1000:1000'}


def freeze_executor(*, kind='pytest', needs_browser=True, allure=False):
    image=('ai-quality-runner:allure3' if allure else IMAGE if needs_browser else 'ai-quality-api-runner:1') if kind=='pytest' else 'grafana/k6:latest'
    proxy='nginx:1.28-alpine'
    frozen = {'kind':kind, 'image':image, 'imageId':command(['image','inspect',image,'--format','{{.Id}}']),
              'proxyImage':proxy, 'proxyImageId':command(['image','inspect',proxy,'--format','{{.Id}}'])}
    if allure: frozen['allurePytestVersion'] = '2.16.2'
    return frozen


def verify_executor(executor, kind):
    if executor.get('kind')!=kind:raise ValueError('执行器类型与冻结清单不符')
    for key in ('imageId','proxyImageId'):
        value=executor.get(key,'')
        if not re.fullmatch(r'sha256:[a-f0-9]{64}',value):raise ValueError('执行清单缺少有效的镜像ID')
        if command(['image','inspect',value,'--format','{{.Id}}'])!=value:
            raise RuntimeError('已审批镜像不在本机，请恢复该镜像或创建新运行')

def upstream(url):
    parts=urlsplit(url)
    host=parts.hostname or ''
    if not re.fullmatch(r'[A-Za-z0-9.:-]+',host): raise ValueError('非法目标主机')
    if host in {'localhost','127.0.0.1','::1'}: host='host.docker.internal'
    if ':' in host: host='['+host+']'
    return f'{parts.scheme}://{host}:{parts.port or (443 if parts.scheme=="https" else 80)}'

def output_root(run_id):
    if not re.fullmatch(r'QX-[a-f0-9]{32}',run_id): raise ValueError('非法运行ID')
    path=Path(settings.upload_dir).resolve()/'runtime'/run_id
    path.mkdir(parents=True,exist_ok=True)
    return path

def copy_output(container,destination):
    process=subprocess.Popen(['docker','exec',container,'tar','-C','/output','-cf','-','.'],
                             stdout=subprocess.PIPE,stderr=subprocess.DEVNULL)
    data=bytearray();deadline=time.monotonic()+15
    try:
        with selectors.DefaultSelector() as selector:
            selector.register(process.stdout,selectors.EVENT_READ)
            while True:
                remaining=deadline-time.monotonic()
                if remaining<=0:raise TimeoutError('执行产物回收超时')
                if not selector.select(remaining):raise TimeoutError('执行产物回收超时')
                chunk=os.read(process.stdout.fileno(),65536)
                if not chunk:break
                data.extend(chunk)
                if len(data)>MAX_OUTPUT:raise RuntimeError('执行产物超过32MiB限制')
        if process.wait(timeout=max(.1,deadline-time.monotonic())):
            raise RuntimeError('读取执行产物失败')
    finally:
        if process.poll() is None:process.kill();process.wait(timeout=5)
        process.stdout.close()
    files=[]
    with tarfile.open(fileobj=io.BytesIO(data)) as archive:
        for member in archive:
            if not member.isfile(): continue
            relative=Path(member.name)
            if relative.is_absolute() or '..' in relative.parts: raise RuntimeError('产物路径非法')
            if len(files)>=100 or member.size>16*1024*1024: raise RuntimeError('产物数量或单文件大小超限')
            target=destination/relative
            target.parent.mkdir(parents=True,exist_ok=True)
            target.write_bytes(archive.extractfile(member).read())
            files.append(target)
    return files

def execute(run_id,source,environment,check_cancel,*,executor,timeout=180,kind="pytest",input_files=None):
    """Execute immutable pytest source with a fixed-target proxy; no host credentials."""
    verify_executor(executor,kind)
    image=executor['image'];image_id=executor['imageId']
    suffix=run_id[-16:]+('-perf' if kind=='k6' else '')
    network='quality-net-'+suffix;runner='quality-run-'+suffix;proxy='quality-proxy-'+suffix
    out=output_root(run_id)/(kind if kind!='pytest' else '')
    out.mkdir(exist_ok=True)
    started=time.monotonic(); exit_code=None
    with tempfile.TemporaryDirectory(prefix='input-',dir=output_root(run_id)) as temp:
        work=Path(temp);work.chmod(0o755);(work/('test_generated.py' if kind=='pytest' else 'performance.js')).write_text(source)
        for name, content in (input_files or {}).items():
            if name not in {'automation_harness.py', 'credentials.json'}:
                raise ValueError('不允许的受控执行输入文件')
            target = work / name
            target.write_text(content, encoding='utf-8')
            target.chmod(0o444)
        config='pid /tmp/nginx.pid;\nevents {}\nhttp { access_log off; server_tokens off; client_max_body_size 1m;\n'
        if input_files:
            web_origin = environment['webUrl'].rstrip('/')
            config += f'map $http_origin $target_origin {{ default $http_origin; "http://target-proxy:18081" "{web_origin}"; }}\n'
        for port,key in [(18080,'apiUrl'),(18081,'webUrl')]:
            origin_header = 'proxy_set_header Origin $target_origin;' if input_files else ''
            config+=f'''server {{ listen {port}; location / {{ proxy_pass {upstream(environment[key])}; proxy_set_header Host {urlsplit(environment[key]).netloc}; {origin_header} proxy_ssl_server_name on; proxy_ssl_verify on; proxy_ssl_trusted_certificate /etc/ssl/certs/ca-certificates.crt; proxy_connect_timeout 10s; proxy_read_timeout 30s; }} }}\n'''
        config+='}\n';(work/'nginx.conf').write_text(config)
        try:
            check_cancel()
            command(['network','create',*labels(run_id),'--internal',network])
            command(['run','-d',*labels(run_id),'--name',proxy,'--network','bridge','--add-host','host.docker.internal:host-gateway',
                     '--read-only','--user','101:101','--cap-drop','ALL','--security-opt','no-new-privileges',
                     '--memory','64m','--cpus','0.25','--pids-limit','64',
                     '--tmpfs','/var/cache/nginx:rw,size=8m,mode=1777','--tmpfs','/tmp:rw,size=8m,mode=1777',
                     '-v',str(work/'nginx.conf')+':/etc/nginx/nginx.conf:ro',executor['proxyImageId']],timeout=120)
            command(['network','connect','--alias','target-proxy',network,proxy])
            # Keep tmpfs mounted until the host has collected bounded evidence.
            allure_options = ' -p allure_pytest.plugin --alluredir=/output/allure-raw' if executor.get('allurePytestVersion') else ''
            test_command = ('python -m pytest -p no:cacheprovider /input/test_generated.py --junitxml=/output/junit.xml -q' + allure_options
                            if kind == 'pytest' else 'k6 run --summary-export=/output/k6.json /input/performance.js')
            supervisor = test_command + '; result=$?; printf "%s" "$result" > /output/.exit-code; sleep 300'
            check_cancel()
            command(['create',*labels(run_id),'--entrypoint','/bin/sh','--name',runner,'--network',network,'--read-only','--cap-drop','ALL',
                     '--security-opt','no-new-privileges','--memory','1536m','--cpus','1.5','--pids-limit','256',
                     '--shm-size','256m','--tmpfs','/tmp:rw,size=128m,mode=1777',
                     '--tmpfs','/output:rw,size=64m,mode=1777','--user','1000:1000',
                     '-v',str(work)+':/input:ro',
                     '-e','HOME=/tmp','-e','API_TARGET=http://target-proxy:18080','-e','WEB_TARGET=http://target-proxy:18081',image_id,
                     '-c',supervisor])
            check_cancel()
            command(['start',runner])
            while True:
                check_cancel()
                status=json.loads(command(['inspect',runner,'--format','{{json .State}}']))
                if not status['Running']:
                    raise RuntimeError(f"执行容器提前退出（exit={status['ExitCode']}，OOM={status.get('OOMKilled')}），证据不完整")
                marker=subprocess.run(['docker','exec',runner,'cat','/output/.exit-code'],capture_output=True,text=True,timeout=10)
                if marker.returncode == 0:
                    exit_code=int(marker.stdout.strip());break
                if time.monotonic()-started>timeout: raise TimeoutError('隔离执行超时')
                time.sleep(.5)
            logs=command(['logs','--tail','300',runner])
            (out/'runner.log').write_text(logs)
            files=copy_output(runner,out)
            results_path=out/'results.jsonl'
            results=[json.loads(line) for line in results_path.read_text().splitlines()] if results_path.exists() else []
            if kind=='pytest' and not results: raise RuntimeError('执行器没有输出用例结果：'+logs[-500:])
            metrics=json.loads((out/'k6.json').read_text()) if kind=='k6' and (out/'k6.json').exists() else None
            if kind=='k6' and metrics is None: raise RuntimeError('k6没有输出指标：'+logs[-500:])
            return {'exitCode':exit_code,'results':results,'metrics':metrics,'files':[str(f) for f in files]+[str(out/'runner.log')],
                    'executor':{'kind':'docker-'+kind,'image':image,'imageId':image_id,'proxyImageId':executor['proxyImageId'],'network':'internal-fixed-proxy',
                                'memoryMiB':1536,'cpus':1.5,'timeoutSeconds':timeout},
                    'durationSeconds':round(time.monotonic()-started,2)}
        finally:
            for name in (runner,proxy):
                subprocess.run(['docker','rm','-f',name],capture_output=True,timeout=20)
            subprocess.run(['docker','network','rm',network],capture_output=True,timeout=20)
