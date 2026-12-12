"""Generate requirement artifacts using the real local model, then validate contracts."""
from __future__ import annotations
import json
import yaml
from pydantic import BaseModel,Field
from .runtime.model_gateway import call

class Section(BaseModel):
    name:str
    items:list[str]
class Page(BaseModel):
    name:str
    sections:list[Section]
class Prototype(BaseModel):
    flow:str
    pages:list[Page]=Field(min_length=1,max_length=12)

API_SCHEMA={'type':'object','properties':{'openapi':{'type':'string'},'info':{'type':'object'},'paths':{'type':'object'}},'required':['openapi','info','paths']}

def generate(requirement,kind):
    payload={'title':requirement['title'],'description':requirement.get('description',''),'points':requirement.get('points',[])}
    if kind=='prototype':
        raw,trace=call('根据需求生成页面结构。不得复用无关业务模板；未知事实标为待确认。',payload,Prototype.model_json_schema())
        prototype=Prototype.model_validate(raw).model_dump()
        return {'prototype':prototype,'modelTrace':trace,'checks':[{'label':'页面结构契约校验通过；业务语义待人工审核','status':'通过'}]}
    raw,trace=call('根据需求设计OpenAPI 3.0文档，包含info.title/version、paths操作及每个操作的responses；不得使用无关固定模板。',payload,API_SCHEMA)
    if not str(raw.get('openapi','')).startswith('3.') or not raw.get('paths') or not raw.get('info',{}).get('title'):
        raise ValueError('模型未生成有效OpenAPI文档')
    endpoints=[]
    for path,methods in raw['paths'].items():
        if not str(path).startswith('/') or not isinstance(methods,dict): raise ValueError('OpenAPI paths格式无效')
        for method,operation in methods.items():
            if method.lower() not in {'get','post','put','patch','delete','head','options'}:continue
            if not isinstance(operation,dict) or not operation.get('responses'):raise ValueError('OpenAPI操作缺少responses')
            endpoints.append({'method':method.upper(),'path':path,'summary':operation.get('summary','')})
    if not endpoints:raise ValueError('OpenAPI没有可用操作')
    return {'yaml':yaml.safe_dump(raw,allow_unicode=True,sort_keys=False),'endpoints':endpoints,'modelTrace':trace,
            'checks':[{'label':'OpenAPI基础结构与响应定义已校验；业务语义待人工审核','status':'通过'}]}
