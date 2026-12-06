"""Execute the visual editor's nodes. Unknown or unconfigured nodes fail closed."""
from __future__ import annotations
import json
from typing import Any
from jsonschema import Draft202012Validator
from . import agent_tools,kb
from .logic import uid,now_label
from .quality.engine import CATALOG,execute
from .runtime.model_gateway import call
from .store import store


def run(name:str,nodes:list[dict[str,Any]],pid:str,operator:str,role:str):
    states={str(n['id']):'pending' for n in nodes}
    record={'id':uid('WR'),'projectId':pid,'workflow':name,'status':'进行中','startedAt':now_label(),
            'nodeStates':states,'logs':[],'nodeOutputs':{}}
    value:Any=None
    for node in nodes:
        key=str(node['id']);kind=node.get('type');config=node.get('config') or {}
        try:
            if kind=='开始':
                value=config.get('input')
                if not value: raise ValueError('开始节点需要配置真实 input 材料')
            elif kind=='知识库检索':
                query=value if isinstance(value,str) else json.dumps(value,ensure_ascii=False)
                hits=kb.search(pid,query,min(int(config.get('topK') or 5),20),config.get('kbId'))
                value={'input':value,'retrievals':hits}
            elif kind=='LLM 调用':
                prompt=config.get('prompt')
                if not prompt: raise ValueError('模型节点缺少 prompt')
                value,usage=call(prompt,{'upstream':value},{'type':'object'})
                record['logs'].append(f"{key} · 真实模型 {usage['model']}，输出Token {usage['outputTokens']}")
            elif kind=='工具/Skill':
                skill_id=config.get('skillId') or node.get('label')
                data=config.get('input',value)
                if isinstance(data,str): data=json.loads(data)
                if skill_id in CATALOG: value=execute(skill_id,data)
                elif skill_id in agent_tools.TOOLS: value=agent_tools.execute(skill_id,pid,operator,data,role=role)
                else: raise ValueError('未注册的Skill/工具，请填写准确skillId')
            elif kind=='代码节点':
                schema=config.get('schema')
                if not isinstance(schema,dict) or not schema: raise ValueError('校验节点需要非空JSON Schema；不执行任意代码')
                Draft202012Validator.check_schema(schema);Draft202012Validator(schema).validate(value)
            elif kind=='条件分支':
                field=config.get('field');expected=config.get('equals')
                if not field or not isinstance(value,dict): raise ValueError('条件节点需要field及对象输入')
                if value.get(field)!=expected: raise ValueError('条件不满足，后续节点未执行')
            else: raise ValueError('不支持的节点类型：'+str(kind))
            states[key]='success';record['nodeOutputs'][key]=value
            record['logs'].append(f"{kind} · {node.get('label','')} 已实际执行")
        except Exception as exc:
            states[key]='failed';record['status']='失败'
            record['logs'].append(f'{key} · {type(exc).__name__}: {str(exc)[:500]}')
            break
        finally:
            store.put('workflowRuns',record['id'],record)
    else: record['status']='已完成'
    record['finishedAt']=now_label();store.put('workflowRuns',record['id'],record)
    return record
