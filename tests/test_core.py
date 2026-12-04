import json
from pathlib import Path
import pytest
from sqlalchemy import create_engine,select
from sqlalchemy.orm import Session
from app.db import Base
from app.models import Knowledge, KnowledgeEvent, Assessment
from app.schemas import LessonInput, Scope
from app.services import import_lesson, make_assessment, evaluate, manual, update_knowledge

@pytest.fixture
def db(monkeypatch):
    monkeypatch.setenv('GENERATOR','demo'); engine=create_engine('sqlite://'); Base.metadata.create_all(engine)
    with Session(engine) as session:
        for raw in json.loads(Path('examples/lessons.json').read_text()): import_lesson(session,LessonInput.model_validate(raw))
        session.commit(); yield session

def test_import_idempotent(db):
    raw=json.loads(Path('examples/lessons.json').read_text())[0]; _,changed=import_lesson(db,LessonInput.model_validate(raw)); assert not changed

def test_multiple_sources(db):
    a=make_assessment(db,Scope(kind='all')); assert len(a.lesson_ids)==3 and len(a.questions)==15
    assert make_assessment(db,Scope(kind='all')).id==a.id

def test_module_scope(db):
    a=make_assessment(db,Scope(kind='module',textbook='Business English B1',module='Working life')); assert len(a.questions)==5 and all(q['topic']=='present continuous' for q in a.questions)

def test_period_scope(db):
    from datetime import date
    a=make_assessment(db,Scope(kind='period',start=date(2026,11,25),end=date(2026,11,26))); assert len(a.lesson_ids)==2

def test_manual_then_failed_recheck(db):
    k=manual(db,'articles',True); assert k.status=='mastered' and k.score is None
    k=update_knowledge(db,'articles',4,5,'assessment',{}); assert k.status=='needs_review' and k.score==80
    k=update_knowledge(db,'articles',5,5,'assessment',{}); assert k.status=='mastered'
    assert len(list(db.scalars(select(KnowledgeEvent).where(KnowledgeEvent.topic=='articles'))))==3

def test_insufficient_evidence(db):
    k=update_knowledge(db,'articles',1,1,'assessment',{}); assert k.status=='awaiting_assessment' and k.score==100

def test_grade_by_topic(db):
    a=make_assessment(db,Scope(kind='all')); answers={q['id']:q['correct_index'] for q in a.questions}; q=next(q for q in a.questions if q['topic']=='articles'); answers[q['id']]=(q['correct_index']+1)%4
    result=evaluate(db,a,answers).result; assert result['correct']==14; assert db.get(Knowledge,'articles').status=='needs_practice'; assert db.get(Knowledge,'present simple').status=='mastered'

def test_incomplete_submission(db):
    a=make_assessment(db,Scope(kind='all'))
    with pytest.raises(ValueError): evaluate(db,a,{})
