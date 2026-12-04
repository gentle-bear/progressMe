"""Exclude explicitly selected technical attempts, retaining the audit trail."""
from fastapi import APIRouter, HTTPException
from sqlalchemy import select
from .db import Session
from .models import Attempt, Assessment, Knowledge, KnowledgeEvent, Lesson
from .services import MIN_ITEMS

router=APIRouter(prefix='/api/attempt-quality',tags=['attempt-quality'])

def inventory(db):
    return [{'id':a.id,'title':title,'generator':generator,'score':a.result['score'],
             'topics':a.result['topics'],'technical':a.result.get('technical',False)}
            for a,title,generator in db.execute(select(Attempt,Assessment.title,Assessment.generator).join(Assessment,Attempt.assessment_id==Assessment.id).order_by(Attempt.id))]

def exclude(db, attempt_id):
    a=db.get(Attempt,attempt_id)
    if a is None: raise HTTPException(404,'Attempt not found')
    if a.result.get('technical'): return {'id':a.id,'technical':True,'changed':False}
    plans=[]
    for topic in sorted(a.result['topics']):
        k=db.get(Knowledge,topic)
        events=list(db.scalars(select(KnowledgeEvent).where(KnowledgeEvent.topic==topic).order_by(KnowledgeEvent.id)))
        if not k or not events or events[0].before not in ('in_progress','awaiting_assessment'):
            raise HTTPException(409,'Cannot establish original knowledge state; no changes made')
        targets=[e for e in events if e.source=='assessment' and e.details.get('attempt_id')==a.id]
        if len(targets)!=1: raise HTTPException(409,'Attempt history is incomplete; no changes made')
        # Rebuild using original inputs, not the historical after-states of excluded attempts.
        status=events[0].before; score=None; source=None
        for e in events:
            if e in targets or e.details.get('technical'): continue
            if e.source=='manual':
                if e.after not in ('mastered','needs_review'): raise HTTPException(409,'Unknown manual event')
                status=e.after; source='manual' if status=='mastered' else None
            elif e.source in ('assessment','external'):
                correct,total=e.details.get('correct'),e.details.get('total')
                if not isinstance(correct,int) or not isinstance(total,int) or not 0<=correct<=total or total==0:
                    raise HTTPException(409,'Invalid historical score; no changes made')
                score=correct/total*100
                if total>=MIN_ITEMS:
                    if correct*5>total*4: status='mastered'; source=e.source
                    else:
                        status='needs_review' if status in ('mastered','needs_review') else 'needs_practice'; source=None
            else: raise HTTPException(409,'Unknown history event; no changes made')
        if status=='in_progress' and any(l.completed and topic in l.topics for l in db.scalars(select(Lesson))): status='awaiting_assessment'
        plans.append((k,targets,status,score,source))
    a.result={**a.result,'technical':True}
    for k,targets,status,score,source in plans:
        for e in targets: e.details={**e.details,'technical':True}
        k.status=status; k.score=score; k.mastery_source=source
    db.flush()
    return {'id':a.id,'technical':True,'changed':True,'knowledge':[{'topic':k.topic,'status':k.status,'score':k.score,'mastery_source':k.mastery_source} for k,*_ in plans]}

@router.get('')
def list_attempts():
    with Session() as db: return inventory(db)

@router.post('/{attempt_id}/exclude')
def exclude_attempt(attempt_id:int):
    with Session.begin() as db: return exclude(db,attempt_id)
