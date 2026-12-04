from datetime import date, datetime, timezone, timedelta
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from app import main, personal_agent as agent, progressme_dynamic as dynamic
from app.db import Base
from app.models import Assessment, Attempt, Knowledge, KnowledgeEvent
from app.progressme import Capture, CatalogLesson, verify_link, digest
from app.progressme_ai import AIExtraction, VERSION, prepare
from app.progressme_knowledge import source_snapshot
from app.services import evaluate

DAY=date(2026,11,26)
KEY='2'*64
CAT='a'*64
TOPICS={'present perfect':'grammar','past simple':'grammar','go sightseeing':'vocabulary'}

@pytest.fixture
def factory(monkeypatch):
    engine=create_engine('sqlite://',connect_args={'check_same_thread':False},poolclass=StaticPool)
    Base.metadata.create_all(engine)
    f=sessionmaker(engine,expire_on_commit=False)
    monkeypatch.setattr(agent,'Session',f);monkeypatch.setattr(dynamic,'Session',f)
    monkeypatch.setattr(main,'Session',f);monkeypatch.setattr(main,'engine',engine)
    monkeypatch.setenv('AUTO_WORKER','0');monkeypatch.setattr(agent,'today',lambda:DAY)
    with f.begin() as db:
        db.add(CatalogLesson(key=CAT,classroom_key='b'*64,book_key='f'*64,textbook='Book',title='France'))
        db.add(CatalogLesson(key='c'*64,classroom_key='b'*64,book_key='f'*64,textbook='Book',title='Not captured'))
        db.add(Capture(key='section:'+'1'*64,kind='section',revision='0'*64,payload={'lesson_key':KEY,'classroom_key':'b'*64,'name':'Grammar Focus','text':'Present Perfect and Past Simple','fields':[]}))
        db.flush();verify_link(db,KEY,CAT)
        _,s,rev=source_snapshot(db,KEY)
        db.add(AIExtraction(lesson_key=KEY,revision=digest([VERSION,rev,prepare(s)]),payload={'topics':[{'topic':t,'category':c} for t,c in TOPICS.items()]}))
    yield f
    engine.dispose()

def complete(f):
    with f.begin() as db: db.get(CatalogLesson,CAT).completed_on=DAY.isoformat()

def fake_gateway(calls):
    def gateway(operation,topics,variant):
        calls.append((operation,variant));return {'model':'gpt-5-mini','usage':{'input_tokens':100,'output_tokens':200},'output':{'questions':[{'topic':t['topic'],'prompt':f'Variant {variant} question {i} for {t["topic"]}','options':['a','b','c','d'],'correct_index':0,'explanation':'Explanation'} for t in topics for i in range(5)]}}
    return gateway

def test_plan_unknown_and_stale(factory):
    with factory() as db:
        p=agent.plan(db,DAY);assert p['recommendation'] is None and p['stats']['catalog_lessons']==2 and p['stats']['extracted_topics']==3
    complete(factory)
    with factory.begin() as db:
        p=agent.plan(db,DAY);assert p['recommendation']['questions']==10 and p['stats']['eligible_topics']==3
        db.get(Capture,'section:'+'1'*64).revision='3'*64
    with factory() as db:
        p=agent.plan(db,DAY);assert p['recommendation'] is None and p['stats']['stale_extractions']==1

def test_daily_queue_and_real_result(factory,monkeypatch):
    complete(factory);calls=[];monkeypatch.setattr(dynamic,'gateway',fake_gateway(calls))
    with TestClient(main.app) as c:
        p=c.get('/api/agent/today').json();assert p['automatic'] is False and calls==[]
        assert c.post('/api/agent/prepare').json()['state']=='queued'
        assert c.post('/api/agent/prepare').json()['state']=='queued'
        agent.tick();agent.tick();assert len(calls)==1
        job=c.get('/api/agent/today').json()['job'];assert job['state']=='ready'
        a=next(w for w in c.get('/api/assessments').json() if w['id']==job['assessment_id'])
        assert all('correct_index' not in q for q in a['questions'])
        assert c.post(f'/api/assessments/{a["id"]}/attempts',json={'answers':{q['id']:0 for q in a['questions']}}).status_code==200
        assert c.get('/api/agent/today').json()['job']['state']=='completed'
        assert c.get('/api/agent/today').json()['stats']['mastered_topics']==2
        agent.tick();assert len(calls)==1

def test_automatic_and_no_retry(factory,monkeypatch):
    complete(factory);calls=[]
    def fail(*args,**kw):calls.append(1);raise RuntimeError('private upstream detail')
    monkeypatch.setattr(dynamic,'gateway',fail)
    agent.tick();assert calls==[]
    agent.set_automatic(agent.SettingsInput(enabled=True));agent.tick();agent.tick()
    assert len(calls)==1
    with factory() as db:
        j=db.get(agent.DailyJob,DAY.isoformat());assert j.state=='failed' and 'private' not in j.error

def test_technical_attempt_not_evidence(factory,monkeypatch):
    calls=[];monkeypatch.setattr(dynamic,'gateway',fake_gateway(calls))
    r=dynamic.generate_assessment(KEY,dynamic.GenerateRequest(topics=['present perfect'],variant=1))
    with factory.begin() as db:
        a=db.get(Assessment,r['assessment_id']);evaluate(db,a,{q['id']:0 for q in a.questions},technical=True)
    with factory() as db: assert agent.plan(db,DAY)['recommendation'] is None
    with factory.begin() as db:
        a=db.get(Assessment,r['assessment_id']);evaluate(db,a,{q['id']:1 for q in a.questions})
    with factory() as db:
        p=agent.plan(db,DAY);assert p['stats']['eligible_topics']==1 and p['recommendation']['topics'][0]['status']=='needs_practice' and p['recommendation']['variant']==2

def test_pending_work_reuse(factory,monkeypatch):
    complete(factory);calls=[];monkeypatch.setattr(dynamic,'gateway',fake_gateway(calls))
    with factory() as db: p=agent.plan(db,DAY)['recommendation']
    r=dynamic.generate_assessment(KEY,dynamic.GenerateRequest(topics=[t['topic'] for t in p['topics']],variant=1))
    j=agent.request_job(DAY);assert j['state']=='ready' and j['assessment_id']==r['assessment_id'];agent.tick();assert len(calls)==1

def test_stale_job_never_calls_gateway(factory,monkeypatch):
    complete(factory);calls=[];monkeypatch.setattr(dynamic,'gateway',fake_gateway(calls));agent.request_job(DAY)
    with factory.begin() as db: db.get(Capture,'section:'+'1'*64).revision='3'*64
    agent.tick();assert calls==[]
    with factory() as db: assert db.get(agent.DailyJob,DAY.isoformat()).state=='failed'
