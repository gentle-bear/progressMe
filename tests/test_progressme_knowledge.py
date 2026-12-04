import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from fastapi import HTTPException
from app.progressme import Base, Capture, CatalogLesson, verify_link
from app.progressme_knowledge import extract_topics, extract, TopicExtraction, source_snapshot
from app.models import Knowledge, Lesson

TEXT='Grammar Focus\n1.1\nLet\'s learn the rule!\n Present Perfect and Past Simple \n Present Perfect \n🔹 life experiences (we don’t say when)\n🔹 present results (important now)\n🔹 unfinished time periods\n Past Simple \nA tense that describes finished actions in the past.'

@pytest.fixture
def db():
    e=create_engine('sqlite://'); Base.metadata.create_all(e)
    with Session(e) as db:
        db.add(CatalogLesson(key='a'*64,classroom_key='b'*64,book_key='f'*64,textbook='Book',title='France'))
        db.add(Capture(key='section:'+'1'*64,kind='section',revision='0'*64,payload={'lesson_key':'2'*64,'classroom_key':'b'*64,'name':'Grammar Focus','text':TEXT,'fields':[]}))
        db.flush(); yield db

def test_exact_evidence():
    t=extract_topics([('key','rev','Grammar Focus',TEXT)])
    assert [x['topic'] for x in t]==['present perfect vs past simple']
    assert t[0]['evidence'][0]['quote'] in TEXT
    assert len(t[0]['subtopics'])==4
    assert all(s['quote'] in TEXT for s in t[0]['subtopics'])

def test_no_guess_from_other_section_or_prose():
    assert extract_topics([('k','r','Lead-in',TEXT),('k','r','Grammar Focus','Use present perfect in this sentence.')])==[]

def test_requires_verified_link(db):
    with pytest.raises(HTTPException) as exc: extract(db,'2'*64)
    assert exc.value.status_code==409

def test_idempotent_no_mastery(db):
    verify_link(db,'2'*64,'a'*64)
    assert extract(db,'2'*64)['changed'] is True
    assert extract(db,'2'*64)['changed'] is False
    assert db.get(CatalogLesson,'a'*64).completed_on is None
    assert db.query(Knowledge).count()==db.query(Lesson).count()==0
    assert db.query(TopicExtraction).count()==1

def test_changed_capture(db):
    verify_link(db,'2'*64,'a'*64)
    old=extract(db,'2'*64)
    c=db.get(Capture,'section:'+'1'*64); c.revision='3'*64; c.payload={**c.payload,'text':'Grammar Focus\nPresent Simple'}; db.flush()
    assert source_snapshot(db,'2'*64)[2]!=old['revision']
    new=extract(db,'2'*64)
    assert new['changed'] and new['topics'][0]['topic']=='present simple'
