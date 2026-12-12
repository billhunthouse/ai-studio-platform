"""Read selected committed source only. No checkout, build, hooks or project code."""
import os
import re
import subprocess
import tempfile
from dataclasses import asdict
from pathlib import Path, PurePosixPath
from fastapi import HTTPException
from .. import repos
from . import service

REF = re.compile(r'^[A-Za-z0-9][A-Za-z0-9._/-]{0,159}$')
SUFFIXES = {'.java', '.vue', '.ts', '.js', '.xml', '.json', '.md'}


def git(root, *args):
    env = {'PATH': os.environ.get('PATH', '/usr/bin:/bin'), 'GIT_TERMINAL_PROMPT': '0',
           'GIT_CONFIG_NOSYSTEM': '1', 'GIT_CONFIG_GLOBAL': os.devnull, 'GIT_NO_REPLACE_OBJECTS': '1'}
    try:
        result = subprocess.run(['git', '--no-optional-locks', '-c', 'core.fsmonitor=false',
                                 '-C', str(root), *args], env=env, capture_output=True, timeout=20)
    except subprocess.TimeoutExpired as exc:
        raise HTTPException(422, '读取仓库超时') from exc
    if result.returncode:
        raise HTTPException(422, '无法读取已登记仓库或指定提交；请先完成克隆/同步并检查版本')
    return result.stdout


def path_scope(value):
    path = PurePosixPath(value)
    if not value or path.is_absolute() or '..' in path.parts or value.startswith('-') or '\\' in value or '\x00' in value:
        raise HTTPException(422, '模块路径必须是仓库内的相对路径')
    return value.rstrip('/')


def freeze(pid, repo_id, ref, scopes):
    if not REF.fullmatch(ref) or '..' in ref or '@{' in ref:
        raise HTTPException(422, '请选择明确分支、Tag或Commit，不接受Git表达式')
    repo = repos.get_repo(pid, repo_id); root = Path(repo['path']).resolve()
    commit = git(root, 'rev-parse', '--verify', '--end-of-options', ref + '^{commit}').decode().strip()
    scopes = [path_scope(p) for p in scopes]
    raw = git(root, 'ls-tree', '-rz', '--full-tree', commit)
    if len(raw) > 8_000_000:
        raise HTTPException(422, '仓库目录过大，首版请使用业务模块独立仓库')
    sources = []; total = 0; excluded = 0
    for entry in raw.split(b'\0'):
        if not entry: continue
        meta, name = entry.split(b'\t', 1); mode, kind, oid = meta.decode().split(); name = name.decode('utf-8')
        if not any(name == s or name.startswith(s + '/') for s in scopes): continue
        if mode not in {'100644', '100755'} or kind != 'blob' or Path(name).suffix not in SUFFIXES:
            excluded += 1; continue
        if any(part in {'node_modules', 'target', 'dist', '.git'} for part in PurePosixPath(name).parts):
            excluded += 1; continue
        path_scope(name)
        size = int(git(root, 'cat-file', '-s', oid))
        total += size
        if size > 100_000 or total > 240_000 or len(sources) >= 40:
            raise HTTPException(422, '范围超过40文件/240KB或单文件100KB，请选择更具体业务文件')
        data = git(root, 'cat-file', 'blob', oid)
        try: text = data.decode('utf-8')
        except UnicodeDecodeError as exc: raise HTTPException(422, '来源文件不是UTF-8文本') from exc
        if '\0' in text: raise HTTPException(422, '不支持二进制来源')
        sources.append({'id': 'S-' + service.digest(name)[:12], 'path': name, 'commit': commit,
                        'sha256': service.digest(data), 'text': text, 'lineCount': len(text.splitlines())})
    if not sources: raise HTTPException(422, '所选版本和范围没有受支持源码文件')
    if not any(s['path'].endswith('.java') for s in sources):
        raise HTTPException(422, '首版要求范围内包含Java/Spring业务源码，可同时选择Vue文件')
    dirty = bool(git(root, 'status', '--porcelain', '--untracked-files=no').strip())
    return {'repositoryId': repo_id, 'repositoryName': repo['name'], 'ref': ref, 'commit': commit,
            'scopes': scopes, 'sourceMode': 'committed-only', 'workingTreeChangesExcluded': dirty,
            'excludedFiles': excluded, 'sources': sources, 'snapshotSha256': service.digest(sources)}


def facts(snapshot):
    # Reuse the existing Spring scanner on frozen text, never scan the moving worktree.
    from scanners.java_scanner import parse_controller, parse_entity
    apis = []; entities = []; warnings = []
    with tempfile.TemporaryDirectory(prefix='repository-source-') as tmp:
        root = Path(tmp)
        for src in snapshot['sources']:
            file = root / src['path']; file.parent.mkdir(parents=True, exist_ok=True); file.write_text(src['text'])
        for src in snapshot['sources']:
            if not src['path'].endswith('.java'): continue
            file = root / src['path']
            try:
                if '@RestController' in src['text'] or '@Controller' in src['text']:
                    for a in parse_controller(file, root, []):
                        fact = asdict(a)
                        # Existing scanner defaults auth for its original commerce project.
                        # No security configuration was resolved for this selected snapshot.
                        fact['auth'] = 'unverified'
                        apis.append({'sourceId': src['id'], 'fact': fact})
                entity = parse_entity(file, root)
                if entity: entities.append({'sourceId': src['id'], 'fact': asdict(entity)})
            except Exception as exc:
                warnings.append({'sourceId': src['id'], 'message': '解析未完成：' + type(exc).__name__})
    # Only explicit fields from supplied DTOs; absent DTOs remain unknown.
    classes = {}
    for src in snapshot['sources']:
        if src['path'].endswith('.java'):
            classes[Path(src['path']).stem] = dict((name, typ) for typ, name in re.findall(
                r'private\s+([\w<>?,. ]+)\s+(\w+)\s*(?:=[^;]*)?;', src['text']) if 'static' not in typ)
    for api in apis:
        fact = api['fact']; wrapper = fact.get('response_wrapper', '').split('<')[0]
        fields = dict(classes.get(wrapper, {}))
        if 'data' in fields:
            fields.update({'data.' + k: v for k, v in classes.get(fact.get('response_type'), {}).items()})
        fact['responseContract'] = fields
    return {'files': len(snapshot['sources']), 'springApis': apis, 'entities': entities,
            'vueFiles': [s['id'] for s in snapshot['sources'] if s['path'].endswith('.vue')],
            'warnings': warnings, 'scopeNote': '仅所选提交和文件；关联依赖、权限与完整业务流程仍须确认，扫描结果不是业务预期。'}
