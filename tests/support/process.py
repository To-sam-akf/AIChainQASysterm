"""Shared process fixtures and helpers; no collected tests."""
from __future__ import annotations
import json
import os
from tests.support.centralized import SingleRagIndex, StructuredMultiAgentLLM


def record(root, phase, kind, **fields):
    row=json.dumps({'phase':phase,'kind':kind,**fields},ensure_ascii=False,separators=(',',':'))+'\n'
    fd=os.open(root/'calls.jsonl',os.O_APPEND|os.O_CREAT|os.O_WRONLY,0o600)
    try:
        os.write(fd,row.encode());os.fsync(fd)
    finally:
        os.close(fd)


class FileModel(StructuredMultiAgentLLM):
    def __init__(self,root,phase,parallel):
        self.root,self.phase,self.parallel=root,phase,parallel
    def chat_json(self,**kwargs):
        system=kwargs['system_prompt']
        category=next((name for fragment,name in [('中心调度 Agent','dispatch'),('查询 Agent','rewrite'),
            ('证据审核 Agent','review'),('证据归纳 Agent','summary')] if fragment in system),'planning')
        record(self.root,self.phase,'model',method='chat_json',category=category)
        if self.parallel and category=='dispatch':
            return {'assignments':[
                {'agent_type':'rag','query':'A查询','filters':{},'coverage_goals':[]},
                {'agent_type':'research','query':'B查询','filters':{},'coverage_goals':[]}]}
        return super().chat_json(**kwargs)
    def chat_messages(self,**kwargs):
        record(self.root,self.phase,'model',method='chat_messages',category='answer')
        return super().chat_messages(**kwargs)
    def chat_text(self,**kwargs):
        record(self.root,self.phase,'model',method='chat_text',category='answer')
        return super().chat_text(**kwargs)


class FileIndex(SingleRagIndex):
    def __init__(self,root,phase):self.root,self.phase=root,phase
    def search(self,*args,**kwargs):
        record(self.root,self.phase,'read',assignment='A')
        return super().search(*args,**kwargs)


def rows(root):
    return [json.loads(row) for row in (root/'calls.jsonl').read_text().splitlines()]
