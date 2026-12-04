from datetime import timedelta, datetime, time, timezone
from app import personal_agent as agent
from app.models import KnowledgeEvent, Assessment, Attempt
from test_personal_agent import factory, complete, DAY

TOPIC='present perfect'

def event(db, day, correct=5, total=5, work=None, technical=False, source='external', after='mastered'):
    details={} if source=='manual' else {'correct':correct,'total':total}
    if work:
        a=Attempt(assessment_id=work.id,answers={},result={'technical':technical})
        db.add(a); db.flush(); details['attempt_id']=a.id;source='assessment'
    db.add(KnowledgeEvent(topic=TOPIC,source=source,before='awaiting_assessment',after=after,score=100*correct/total,details=details,created_at=datetime.combine(day,time(),timezone.utc)))
    db.flush()

def work(db, n, generator=agent.BANK):
    w=Assessment(key=str(n)*64,title='test',scope={},lesson_ids=[],questions=[],generator=generator);db.add(w);db.flush();return w

def topic(db, day):
    return next(t for t in agent.plan(db,day)['adaptive']['topics'] if t['topic']==TOPIC)

def test_intervals_and_due(factory):
    complete(factory)
    with factory.begin() as db:
        event(db,DAY,work=work(db,1));t=topic(db,DAY);assert t['next_review']==(DAY+timedelta(days=7)).isoformat() and not t['due']
        d=DAY+timedelta(days=7);assert topic(db,d)['due']
        event(db,d,work=work(db,2));assert topic(db,d)['next_review']==(d+timedelta(days=14)).isoformat()
        d+=timedelta(days=14);event(db,d,work=work(db,3));assert topic(db,d)['next_review']==(d+timedelta(days=30)).isoformat()
        d+=timedelta(days=30);event(db,d,work=work(db,4));assert topic(db,d)['next_review']==(d+timedelta(days=60)).isoformat()

def test_repeat_same_or_same_day_no_extension(factory):
    complete(factory)
    with factory.begin() as db:
        w=work(db,1);event(db,DAY,work=w);event(db,DAY,work=work(db,2));event(db,DAY+timedelta(days=6),work=w)
        t=topic(db,DAY+timedelta(days=6));assert t['successful_review_streak']==1 and t['next_review']==(DAY+timedelta(days=7)).isoformat()

def test_regression_exactly_80_and_short_samples(factory):
    complete(factory)
    with factory.begin() as db:
        event(db,DAY);d=DAY+timedelta(days=7);event(db,d,correct=0,total=2)
        assert topic(db,d)['status']=='mastered' and topic(db,d)['due']
        event(db,d,correct=4);t=topic(db,d);assert t['status']=='needs_review' and t['due'] and t['successful_review_streak']==0
        event(db,d+timedelta(days=1));assert topic(db,d+timedelta(days=1))['successful_review_streak']==1

def test_demo_and_technical_ignored(factory):
    complete(factory)
    with factory.begin() as db:
        event(db,DAY,work=work(db,1),technical=True);event(db,DAY,work=work(db,2,'demo-bank'))
        t=topic(db,DAY);assert t['status']=='awaiting_assessment' and t['assessments']==0

def test_manual_reset(factory):
    complete(factory)
    with factory.begin() as db:
        event(db,DAY);event(db,DAY+timedelta(days=7));d=DAY+timedelta(days=8);event(db,d,source='manual')
        t=topic(db,d);assert t['status']=='mastered' and t['successful_review_streak']==0 and t['next_review']==(d+timedelta(days=7)).isoformat()
