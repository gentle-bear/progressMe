import asyncio, logging, os
from contextlib import asynccontextmanager, suppress
from fastapi import FastAPI, HTTPException, Depends
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import select
from .db import Base, engine, Session
from .models import Lesson, Assessment, Attempt, Knowledge, KnowledgeEvent
from .schemas import LessonInput, Scope, Submission, Manual, ExternalResult
from .services import import_lesson, make_assessment, evaluate, manual, update_knowledge, complete_lesson
from .worker import tick
from .personal_agent import router as agent_router, tick as agent_tick
from .progressme import router as progressme_router
from .progressme_knowledge import router as progressme_knowledge_router
from .progressme_assessment import router as progressme_assessment_router
from .attempt_quality import router as attempt_quality_router
log=logging.getLogger(__name__)

async def loop():
    while True:
        try: await asyncio.to_thread(tick)
        except Exception: log.exception('Background sync failed')
        try: await asyncio.to_thread(agent_tick)
        except Exception: log.exception('Personal agent worker failed')
        await asyncio.sleep(max(10,int(os.getenv('SYNC_INTERVAL_SECONDS','60'))))

@asynccontextmanager
async def lifespan(app):
    Base.metadata.create_all(engine) # local prototype; migration before production upgrade
    task=asyncio.create_task(loop()) if os.getenv('AUTO_WORKER','1')=='1' else None
    yield
    if task:
        task.cancel()
        with suppress(asyncio.CancelledError): await task

app=FastAPI(title='EnglishLab',version='0.1.0',lifespan=lifespan)
app.include_router(progressme_router)
app.include_router(progressme_knowledge_router)
app.include_router(progressme_assessment_router)
app.include_router(attempt_quality_router)
from .progressme_ai import router as progressme_ai_router
app.include_router(progressme_ai_router)
from .progressme_dynamic import router as progressme_dynamic_router
app.include_router(progressme_dynamic_router)
app.include_router(agent_router)
from .progressme_activity import router as activity_router
app.include_router(activity_router)
app.add_middleware(CORSMiddleware,allow_origins=['http://localhost:5173','http://127.0.0.1:5173'],allow_methods=['*'],allow_headers=['*'])

def db_session():
    with Session() as db:
        try: yield db; db.commit()
        except: db.rollback(); raise

def fail(exc): raise HTTPException(400,str(exc))
def lesson_view(l): return {k:getattr(l,k) for k in ['id','source','external_id','textbook','module','title','completed','completed_on','topics']}
def knowledge_view(k): return {x:getattr(k,x) for x in ['topic','status','score','mastery_source']}
def assessment_view(a, completed=False):
    return {'id':a.id,'title':a.title,'scope':a.scope,'lesson_ids':a.lesson_ids,'generator':a.generator,'completed':completed,'questions':[ {k:v for k,v in q.items() if k not in ('correct_index','explanation')} for q in a.questions ]}

@app.get('/health')
def health(): return {'status':'ok'}
@app.get('/api/lessons')
def lessons(db=Depends(db_session)): return [lesson_view(l) for l in db.scalars(select(Lesson).order_by(Lesson.id))]
@app.post('/api/lessons')
def add_lesson(item:LessonInput,db=Depends(db_session)):
    l,changed=import_lesson(db,item); return {**lesson_view(l),'changed':changed}
@app.post('/api/lessons/{id}/complete')
def mark_complete(id:int,db=Depends(db_session)):
    l=db.get(Lesson,id)
    if not l: raise HTTPException(404,'Lesson not found')
    return lesson_view(complete_lesson(db,l))
@app.get('/api/knowledge')
def knowledge(db=Depends(db_session)): return [knowledge_view(k) for k in db.scalars(select(Knowledge).order_by(Knowledge.topic))]
@app.post('/api/knowledge/{topic}/manual')
def manual_topic(topic:str,item:Manual,db=Depends(db_session)):
    try: return knowledge_view(manual(db,topic,item.mastered))
    except ValueError as e: fail(e)
@app.post('/api/knowledge/{topic}/external-result')
def external(topic:str,item:ExternalResult,db=Depends(db_session)):
    try: return knowledge_view(update_knowledge(db,topic,item.correct,item.total,'external',{}))
    except ValueError as e: fail(e)
@app.get('/api/knowledge/{topic}/history')
def history(topic:str,db=Depends(db_session)):
    return [{k:getattr(e,k) for k in ['source','before','after','score','details','created_at']} for e in db.scalars(select(KnowledgeEvent).where(KnowledgeEvent.topic==topic).order_by(KnowledgeEvent.id))]
@app.get('/api/assessments')
def assessments(db=Depends(db_session)):
    done=set(db.scalars(select(Attempt.assessment_id))); return [assessment_view(a,a.id in done) for a in db.scalars(select(Assessment).order_by(Assessment.id.desc()))]
@app.post('/api/assessments')
def create(scope:Scope,db=Depends(db_session)):
    try: return assessment_view(make_assessment(db,scope))
    except ValueError as e: fail(e)
@app.post('/api/assessments/{id}/attempts')
def submit(id:int,submission:Submission,db=Depends(db_session)):
    a=db.get(Assessment,id)
    if not a: raise HTTPException(404,'Assessment not found')
    try:
        attempt=evaluate(db,a,submission.answers,technical=submission.technical); return {'id':attempt.id,**attempt.result}
    except ValueError as e: fail(e)
@app.get('/api/attempts')
def attempts(db=Depends(db_session)):
    return [{'id':a.id,'assessment_id':a.assessment_id,'result':a.result,'created_at':a.created_at} for a in db.scalars(select(Attempt).order_by(Attempt.id.desc()))]
