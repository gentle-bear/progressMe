import pytest
from sqlalchemy import create_engine,select
from sqlalchemy.orm import Session
from app.db import Base
from app.models import Assessment, Knowledge, KnowledgeEvent, Attempt
from app.services import evaluate,manual,update_knowledge
from app.attempt_quality import exclude,inventory

@pytest.fixture
def setup():
    engine=create_engine('sqlite://'); Base.metadata.create_all(engine)
    with Session(engine) as db:
        db.add(Knowledge(topic='grammar',status='awaiting_assessment'))
        a=Assessment(key='test',title='Test',scope={},lesson_ids=[],generator='test',questions=[{'id':str(i),'topic':'grammar','correct_index':1,'explanation':'x'} for i in range(5)])
        db.add(a); db.flush(); yield db,a

def submit(db,a,n,**kw): return evaluate(db,a,{str(i):int(i<n) for i in range(5)},**kw)

def test_exclude_only_attempt(setup):
    db,a=setup; x=submit(db,a,1); r=exclude(db,x.id)
    assert r['knowledge'][0]['status']=='awaiting_assessment'
    assert r['knowledge'][0]['score'] is None
    assert db.get(Attempt,x.id).result['score']==20
    assert inventory(db)[0]['technical']
    assert not exclude(db,x.id)['changed']

def test_replay_other_attempts_and_manual(setup):
    db,a=setup; first=submit(db,a,5); bad=submit(db,a,1); manual(db,'grammar',True); last=submit(db,a,4)
    exclude(db,bad.id)
    k=db.get(Knowledge,'grammar'); assert k.status=='needs_review' and k.score==80
    exclude(db,last.id); assert k.status=='mastered' and k.mastery_source=='manual' and k.score==100
    assert len(list(db.scalars(select(KnowledgeEvent))))==4

def test_technical_submission(setup):
    db,a=setup; x=submit(db,a,0,technical=True)
    assert x.result['technical'] and db.get(Knowledge,'grammar').score is None
    assert not list(db.scalars(select(KnowledgeEvent)))

def test_external_preserved(setup):
    db,a=setup; x=submit(db,a,5); update_knowledge(db,'grammar',3,5,'external',{})
    exclude(db,x.id); k=db.get(Knowledge,'grammar'); assert k.status=='needs_practice' and k.score==60
