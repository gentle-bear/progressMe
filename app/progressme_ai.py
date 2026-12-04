"""Opt-in cloud extraction. Separate cache; no change to existing mastery or local bank."""
import json, os, re
from urllib.request import Request, build_opener, HTTPRedirectHandler
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from fastapi import APIRouter, HTTPException
from sqlalchemy import JSON, String
from sqlalchemy.orm import Mapped, mapped_column
from .db import Base, Session
from .progressme import digest
from .progressme_knowledge import source_snapshot

VERSION='openai-gateway-extract-v1'
NAMES={'grammar focus':'Grammar Focus','grammar':'Grammar','vocabulary boost':'Vocabulary Boost','vocabulary':'Vocabulary'}
class AIExtraction(Base):
    __tablename__='progressme_ai_extractions'
    lesson_key: Mapped[str]=mapped_column(String(64),primary_key=True)
    revision: Mapped[str]=mapped_column(String(64))
    payload: Mapped[dict]=mapped_column(JSON)

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl): return None

def gateway(operation, **payload):
    url=os.getenv('ENGLISHLAB_GATEWAY_URL',''); key=os.getenv('ENGLISHLAB_GATEWAY_KEY','')
    parts=urlsplit(url)
    if not (parts.scheme=='https' and re.fullmatch(r'[a-z0-9]+\.supabase\.co',parts.netloc) and re.fullmatch(r'/functions/v1/[a-zA-Z0-9_-]+',parts.path) and not parts.query and not parts.fragment and len(key)>=32):
        raise HTTPException(503,'AI gateway configuration missing or invalid')
    req=Request(url,data=json.dumps({'operation':operation,**payload},ensure_ascii=False).encode(),headers={'Content-Type':'application/json','x-englishlab-key':key},method='POST')
    try:
        with build_opener(NoRedirect()).open(req,timeout=100) as r: result=json.load(r)
    except HTTPError as e:
        try: error=json.loads(e.read(8000)); detail={k:error.get(k) for k in ('error','upstream_status','upstream_error')}
        except (ValueError,AttributeError): detail={'error':'gateway_http_error'}
        raise HTTPException(502,{'gateway_status':e.code,**detail}) from None
    except (URLError,TimeoutError,ValueError): raise HTTPException(502,'AI gateway unavailable or invalid response') from None
    if not isinstance(result,dict) or result.get('ok') is not True: raise HTTPException(502,'Invalid AI gateway response')
    return result

def prepare(sections):
    selected=[]
    for key,_,name,text in sections:
        if name.strip().casefold() not in NAMES: continue
        # Only visible text, not exercise answer objects; text may itself contain answers.
        selected.append({'source':key,'name':NAMES[name.strip().casefold()],'text':text})
    if not selected: raise HTTPException(422,'No grammar or vocabulary sections')
    if len(selected)>12 or any(len(s['text'])>12000 for s in selected) or sum(len(s['text']) for s in selected)>16000: raise HTTPException(422,'Source exceeds extraction limit; no data sent')
    return selected

def validate(output, sections):
    texts={s['source']:s['text'] for s in sections}; out=[]; seen=set()
    if not isinstance(output,dict) or not isinstance(output.get('topics'),list) or len(output['topics'])>25: raise HTTPException(502,'Invalid topic output')
    for t in output['topics']:
        if not isinstance(t,dict) or not isinstance(t.get('topic'),str): raise HTTPException(502,'Invalid topic')
        topic=' '.join(t['topic'].split()).casefold(); cat=t.get('category'); evidence=t.get('evidence')
        if not topic or len(topic)>160 or cat not in ('grammar','vocabulary','expression') or not isinstance(evidence,list) or not 1<=len(evidence)<=2: raise HTTPException(502,'Invalid topic fields')
        if (cat,topic) in seen: raise HTTPException(502,'Duplicate AI topic')
        for e in evidence:
            if not isinstance(e,dict) or not isinstance(e.get('source'),str) or not isinstance(e.get('quote'),str): raise HTTPException(502,'Invalid evidence')
            q=e['quote']; src=e['source']
            if not q.strip() or len(q)>300 or src not in texts or q not in texts[src]: raise HTTPException(502,'AI evidence does not match source')
        seen.add((cat,topic)); out.append({'topic':topic,'category':cat,'evidence':evidence,'mastery':'not_assessed'})
    return out

router=APIRouter(prefix='/api/progressme/ai',tags=['progressme-ai'])
@router.get('/preview/{lesson_key}')
def preview(lesson_key:str):
    with Session() as db:
        g,s,_=source_snapshot(db,lesson_key)
        return {'title':g['title'],'sections':prepare(s),'notice':'These texts will be sent to cloud only on explicit extract request.'}

@router.post('/extract/{lesson_key}')
def extract(lesson_key:str):
    with Session() as db:
        g,s,rev=source_snapshot(db,lesson_key); sections=prepare(s); revision=digest([VERSION,rev,sections]); row=db.get(AIExtraction,lesson_key)
        if row and row.revision==revision: return {**row.payload,'cached':True}
    result=gateway('extract',sections=sections)
    topics=validate(result.get('output'),sections)
    payload={'lesson_key':lesson_key,'title':g['title'],'model':result.get('model'),'usage':result.get('usage'),'revision':revision,'topics':topics,'completion_changed':False,'mastery_changed':False}
    with Session.begin() as db:
        _,now,nowrev=source_snapshot(db,lesson_key)
        if digest([VERSION,nowrev,prepare(now)])!=revision: raise HTTPException(409,'Source changed during extraction')
        row=db.get(AIExtraction,lesson_key)
        if row: row.revision=revision; row.payload=payload
        else: db.add(AIExtraction(lesson_key=lesson_key,revision=revision,payload=payload))
    return {**payload,'cached':False}

@router.get('/topics/{lesson_key}')
def topics(lesson_key:str):
    with Session() as db:
        row=db.get(AIExtraction,lesson_key)
        if not row: raise HTTPException(404,'No cloud extraction')
        _,s,rev=source_snapshot(db,lesson_key)
        return {**row.payload,'stale':digest([VERSION,rev,prepare(s)])!=row.revision}
