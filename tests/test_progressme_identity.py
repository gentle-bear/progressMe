import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from fastapi import HTTPException
from app.progressme import Base, Capture, CatalogLesson, captured_groups, verify_link, VerifiedLessonLink

@pytest.fixture
def db():
    e=create_engine('sqlite://'); Base.metadata.create_all(e)
    with Session(e) as db:
        for key,cl in [('a','b'),('c','b'),('d','e')]:
            db.add(CatalogLesson(key=key*64,classroom_key=cl*64,book_key='f'*64,textbook='Book',title='Same title'))
        for key,lesson in [('1','2'),('3','2'),('4','5')]:
            db.add(Capture(key='section:'+key*64,kind='section',revision='0'*64,payload={'lesson_key':lesson*64,'classroom_key':'b'*64,'name':'Grammar','text':'Example','fields':[]}))
        db.flush(); yield db

def test_groups(db):
    g=captured_groups(db)
    assert len(g)==2 and g[0]['section_count']==2
    assert all(x['link_status']=='unlinked' for x in g)

def test_manual_link_idempotent(db):
    for _ in range(2): assert verify_link(db,'2'*64,'a'*64)['completion_changed'] is False
    assert captured_groups(db)[0]['link_status']=='verified_manual'
    assert db.get(CatalogLesson,'a'*64).completed_on is None

def test_cross_classroom(db):
    with pytest.raises(HTTPException) as exc: verify_link(db,'2'*64,'d'*64)
    assert exc.value.status_code==409

def test_conflicts(db):
    verify_link(db,'2'*64,'a'*64)
    for route,cat in [('2','c'),('5','a')]:
        with pytest.raises(HTTPException) as exc: verify_link(db,route*64,cat*64)
        assert exc.value.status_code==409
    db.delete(db.get(VerifiedLessonLink,'2'*64)); db.flush()
    assert captured_groups(db)[0]['link_status']=='unlinked'
