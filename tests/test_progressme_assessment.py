import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from app.progressme import Base, Capture, CatalogLesson, verify_link
from app.progressme_knowledge import extract
from app.progressme_assessment import create_diagnostic, TOPIC
from app.models import Knowledge, Assessment, Attempt, KnowledgeEvent
from app.services import evaluate
from app.main import assessment_view

@pytest.fixture
def db():
    e=create_engine('sqlite://'); Base.metadata.create_all(e)
    with Session(e) as db:
        db.add(CatalogLesson(key='a'*64,classroom_key='b'*64,book_key='f'*64,textbook='Book',title='France'))
        db.add(Capture(key='section:'+'1'*64,kind='section',revision='0'*64,payload={'lesson_key':'2'*64,'classroom_key':'b'*64,'name':'Grammar Focus','text':'Grammar Focus\nPresent Perfect and Past Simple\nlife experiences\npresent results\nunfinished time periods\nfinished actions in the past.','fields':[]}))
        db.flush(); verify_link(db,'2'*64,'a'*64); extract(db,'2'*64); yield db

def test_create_and_repeat(db):
    a,created=create_diagnostic(db,'2'*64)
    assert created and len(a.questions)==10
    assert create_diagnostic(db,'2'*64)==(a,False)
    assert db.query(Assessment).count()==1
    assert db.get(CatalogLesson,'a'*64).completed_on is None
    assert db.get(Knowledge,TOPIC).status=='awaiting_assessment'
    assert all('correct_index' not in q and 'explanation' not in q for q in assessment_view(a)['questions'])

def test_mastery_threshold_and_history(db):
    a,_=create_diagnostic(db,'2'*64)
    correct={q['id']:q['correct_index'] for q in a.questions}
    for n,expected in [(8,'needs_practice'),(9,'mastered'),(8,'needs_review')]:
        answers={k:(v if i<n else (v+1)%4) for i,(k,v) in enumerate(correct.items())}
        attempt=evaluate(db,a,answers)
        assert attempt.result['correct']==n and attempt.result['total']==10
        assert db.get(Knowledge,TOPIC).status==expected
    assert db.query(Attempt).count()==3 and db.query(KnowledgeEvent).count()==3

def test_stale_extraction(db):
    c=db.get(Capture,'section:'+'1'*64); c.revision='3'*64; db.flush()
    with pytest.raises(HTTPException) as e: create_diagnostic(db,'2'*64)
    assert e.value.status_code==409

def test_preserve_mastery(db):
    db.add(Knowledge(topic=TOPIC,status='mastered',score=99,mastery_source='manual')); db.flush()
    create_diagnostic(db,'2'*64)
    assert db.get(Knowledge,TOPIC).status=='mastered'
