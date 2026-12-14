"""Executed inside a restricted container. No platform imports or credentials."""
import json,os,time
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request,build_opener,HTTPRedirectHandler

OUTPUT=Path('/output')
VALUES={}
def substitute(value):
    import re
    if isinstance(value,str):
        match = re.fullmatch(r'\{\{([A-Za-z0-9_]+)\}\}', value)
        if match: return VALUES[match.group(1)]
        return re.sub(r'\{\{([A-Za-z0-9_]+)\}\}',lambda m:str(VALUES[m.group(1)]),value)
    if isinstance(value,dict): return {k:substitute(v) for k,v in value.items()}
    if isinstance(value,list): return [substitute(v) for v in value]
    return value
class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs): return None

def resolve(value,path):
    for key in path.split('.') if path else []:
        value=value[int(key)] if isinstance(value,list) else value[key]
    return value

def assertion(body,rule):
    actual=resolve(body,rule['path'])
    op=rule['operator']; expected=rule.get('expected')
    if op=='equals': assert actual==expected, f"{rule['path']}: expected {expected!r}, got {actual!r}"
    elif op=='contains': assert expected in actual, f"{rule['path']}: missing {expected!r}"
    elif op=='exists': assert actual is not None, f"{rule['path']}: null"
    elif op=='not_empty': assert bool(actual), f"{rule['path']}: empty"
    elif op=='gte': assert actual>=expected, f"{rule['path']}: {actual!r} < {expected!r}"
    else: raise ValueError('Unknown assertion')

def record(result):
    with (OUTPUT/'results.jsonl').open('a') as f: f.write(json.dumps(result,ensure_ascii=False)+'\n')

def api(case):
    started=time.perf_counter(); result={'id':case['id'],'title':case['title'],'kind':'api','outcome':'passed','assertions':0}
    try:
        case=substitute(case)
        body=json.dumps(case['body']).encode() if case.get('body') is not None else None
        req=Request(os.environ['API_TARGET']+case['path'],data=body,method=case['method'],headers={'Content-Type':'application/json',**case.get('headers',{})})
        try: response=build_opener(NoRedirect).open(req,timeout=15)
        except HTTPError as exc: response=exc
        with response:
            result['httpStatus']=response.status
            raw=response.read(2*1024*1024+1)
            assert len(raw)<=2*1024*1024,'response exceeds limit'
        assert result['httpStatus']==case['status'],f"HTTP {result['httpStatus']} != {case['status']}"
        parsed=json.loads(raw)
        for rule in case['assertions']:
            assertion(parsed,rule);result['assertions']+=1
        for key,path in case.get('captures',{}).items(): VALUES[key]=resolve(parsed,path)
        result['responseKeys']=list(parsed)[:30] if isinstance(parsed,dict) else ['array']
    except AssertionError as exc: result.update(outcome='failed',error=str(exc)[:800])
    except Exception as exc: result.update(outcome='error',error=type(exc).__name__+': '+str(exc)[:400])
    result['durationMs']=round((time.perf_counter()-started)*1000,2)
    record(result)
    assert result['outcome']=='passed',result.get('error')

def web(case):
    from playwright.sync_api import sync_playwright,expect
    started=time.perf_counter(); result={'id':case['id'],'title':case['title'],'kind':'web','outcome':'passed','assertions':0}
    browser=None;context=None;page=None;tracing=False
    try:
        with sync_playwright() as pw:
            try:
                browser=getattr(pw,case['browser']).launch(headless=True)
                context=browser.new_context(viewport={'width':390,'height':844} if case['viewport']=='mobile' else {'width':1440,'height':960},record_video_dir=str(OUTPUT/'video'))
                page=context.new_page()
                errors=[];page.on('pageerror',lambda e:errors.append(str(e)[:200]))
                context.tracing.start(screenshots=True,snapshots=True,sources=False);tracing=True
                page.goto(os.environ['WEB_TARGET']+case['path'],wait_until='networkidle',timeout=30000)
                expect(page.get_by_text(case['text'],exact=False).first).to_be_visible(timeout=10000)
                result['assertions']=1;result['consoleErrors']=errors
                assert not errors,'browser page errors: '+str(errors)
            except AssertionError as exc: result.update(outcome='failed',error=str(exc)[:800])
            except Exception as exc: result.update(outcome='error',error=type(exc).__name__+': '+str(exc)[:600])
            finally:
                if page:
                    try:
                        name=case['id']+'.png';page.screenshot(path=str(OUTPUT/name),full_page=False)
                        result['screenshot']=name
                    except Exception as exc: result.update(outcome='error',error='Screenshot evidence failed: '+str(exc)[:300])
                if context:
                    try:
                        if tracing: context.tracing.stop(path=str(OUTPUT/(case['id']+'-trace.zip')))
                        context.close()
                    except Exception as exc: result.update(outcome='error',error='Trace/video evidence failed: '+str(exc)[:300])
                if browser: browser.close()
    except Exception as exc: result.update(outcome='error',error=type(exc).__name__+': '+str(exc)[:600])
    result['durationMs']=round((time.perf_counter()-started)*1000,2)
    record(result)
    assert result['outcome']=='passed',result.get('error')
