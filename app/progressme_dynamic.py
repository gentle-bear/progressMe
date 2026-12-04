"""Generate bounded, source-linked assessments from cached cloud topics."""
from threading import Lock
from collections import Counter
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field, ValidationError, StrictInt
from sqlalchemy import select
from .db import Session
from .models import Assessment, Knowledge
from .schemas import Question
from .progressme import digest
from .progressme_knowledge import source_snapshot
from .progressme_ai import AIExtraction, VERSION as EXTRACT_VERSION, prepare, gateway

VERSION='progressme-cloud-bank-v1'
lock=Lock()
class GenerateRequest(BaseModel):
    topics:list[str]=Field(min_length=1,max_length=2)
    variant:StrictInt=Field(default=1,ge=1,le=20)

def selection(db,lesson_key,item):
    g,s,rev=source_snapshot(db,lesson_key)
    row=db.get(AIExtraction,lesson_key)
    if not row or row.revision!=digest([EXTRACT_VERSION,rev,prepare(s)]):
        raise HTTPException(409,'Extract current cloud knowledge first')
    names=[' '.join(t.split()).casefold() for t in item.topics]
    if len(set(names))!=len(names): raise HTTPException(422,'Select distinct topics')
    by_name={t['topic']:t for t in row.payload['topics']}
    if any(n not in by_name for n in names): raise HTTPException(422,'Topic not in current cloud extraction')
    topics=[{'topic':n,'category':by_name[n]['category']} for n in sorted(names)]
    key=digest([VERSION,lesson_key,row.revision,topics,item.variant])
    return g,row.revision,topics,key

def validate_questions(output,topics):
    names={t['topic'] for t in topics}
    if not isinstance(output,dict) or not isinstance(output.get('questions'),list) or len(output['questions'])!=5*len(names):
        raise HTTPException(502,'Incorrect question count')
    questions=[]; prompts=set(); counts=Counter()
    for i,raw in enumerate(output['questions'],1):
        if not isinstance(raw,dict) or raw.get('topic') not in names or type(raw.get('correct_index')) is not int:
            raise HTTPException(502,'Invalid question topic or answer index')
        try: q=Question.model_validate({**raw,'id':f'q{i}'}).model_dump()
        except ValidationError: raise HTTPException(502,'Invalid question format') from None
        p=' '.join(q['prompt'].split()).casefold()
        if p in prompts or any(len(x)>200 for x in q['options']): raise HTTPException(502,'Duplicate prompt or oversized option')
        prompts.add(p); counts[q['topic']]+=1; questions.append(q)
    if any(counts[n]!=5 for n in names): raise HTTPException(502,'Need five questions per topic')
    return questions

def view(a,created):
    return {'assessment_id':a.id,'title':a.title,'questions':len(a.questions),'generator':a.generator,'created':created,'model':a.scope.get('model'),'usage':a.scope.get('usage'),'variant':a.scope.get('variant'),'coverage':a.scope.get('topics'),'validation':'structural_only','completion_changed':False}

router=APIRouter(prefix='/api/progressme/ai',tags=['progressme-ai-assessment'])
@router.post('/assessment/{lesson_key}')
def generate_assessment(lesson_key:str,item:GenerateRequest):
    if not lock.acquire(blocking=False): raise HTTPException(409,'Another generation is running')
    try:
        with Session() as db:
            g,rev,topics,key=selection(db,lesson_key,item)
            a=db.scalar(select(Assessment).where(Assessment.key==key))
            if a:return view(a,False)
        # Only normalized topic labels/categories, not source text or answers.
        result=gateway('assessment',topics=topics,variant=item.variant)
        questions=validate_questions(result.get('output'),topics)
        with Session.begin() as db:
            current,now,_,current_key=selection(db,lesson_key,item)
            if current_key!=key: raise HTTPException(409,'Source changed during generation')
            a=db.scalar(select(Assessment).where(Assessment.key==key))
            if a:return view(a,False)
            # Different variants must not repeat exact prompts from earlier cloud assessments for this lesson.
            old_prompts={ ' '.join(q['prompt'].split()).casefold() for old in db.scalars(select(Assessment).where(Assessment.generator==VERSION)) if old.scope.get('lesson_key')==lesson_key for q in old.questions }
            if any(' '.join(q['prompt'].split()).casefold() in old_prompts for q in questions): raise HTTPException(502,'Generated prompt repeats an earlier variant')
            for t in topics:
                if not db.get(Knowledge,t['topic']):db.add(Knowledge(topic=t['topic'],status='awaiting_assessment'))
            a=Assessment(key=key,title=('AI Diagnostic: '+ ' / '.join(t['topic'] for t in topics))[:200],scope={'kind':'progressme_ai_diagnostic','lesson_key':lesson_key,'catalog_key':g['catalog_key'],'source_revision':rev,'source_title':g['title'],'topics':[t['topic'] for t in topics],'variant':item.variant,'model':result.get('model'),'usage':result.get('usage')},lesson_ids=[],questions=questions,generator=VERSION)
            db.add(a);db.flush();return view(a,True)
    finally:lock.release()
