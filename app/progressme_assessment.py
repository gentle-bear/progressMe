"""First source-linked diagnostic; original local question bank, not copied exercises."""
from fastapi import APIRouter, HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from .db import Session
from .models import Assessment, Knowledge
from .schemas import Question
from .progressme_knowledge import TopicExtraction, source_snapshot
from .services import digest

TOPIC = 'present perfect vs past simple'
VERSION = 'progressme-local-bank-v1'
BANK = [
 ('life experiences', '___ you ever visited a castle?', ['Did', 'Have', 'Has', 'Are'], 1, 'Have + subject + past participle asks about experience up to now.'),
 ('finished past actions', 'We ___ the cathedral last Monday.', ['have visited', 'visit', 'visited', 'has visited'], 2, 'Last Monday is a finished past time.'),
 ('present results', 'Use the Present Perfect: I ___ my wallet, so I cannot pay now.', ['have lost', 'lost', 'has lost', 'have lose'], 0, 'Have lost expresses a past event with a result now.'),
 ('unfinished time periods', 'It is still morning. Use the Present Perfect: We ___ two galleries this morning.', ['visited', 'has visited', 'have visit', 'have visited'], 3, 'This morning is not over; have visited uses the present perfect.'),
 ('finished past actions', 'When ___ you arrive in Lyon yesterday?', ['have', 'did', 'has', 'were'], 1, 'Did + base verb asks about a finished past time.'),
 ('life experiences', 'Use the Present Perfect: My sister ___ never travelled abroad.', ['did', 'have', 'has', 'is'], 2, 'Has + past participle is used with she for experience up to now.'),
 ('present results', 'Use the Present Perfect: The guide ___ the tickets, so we can enter now.', ['has bought', 'have bought', 'bought', 'has buy'], 0, 'Has bought links the earlier purchase to the current result.'),
 ('finished past actions', 'The museum closed at five yesterday. We ___ there at six.', ['have arrived', 'has arrived', 'arrive', 'arrived'], 3, 'Yesterday at six is a definite finished past time.'),
 ('unfinished time periods', 'The week is not over. Use the Present Perfect: I ___ three new places this week.', ['saw', 'have seen', 'has seen', 'have saw'], 1, 'Have seen describes an unfinished time period; seen is the past participle.'),
 ('life experiences', 'Choose the correct pair: ___ you ever been to Rome? Yes, I ___ there in 2023.', ['Did / have been', 'Has / went', 'Have / went', 'Have / have been'], 2, 'Present perfect asks about experience; past simple gives the specific past year.'),
]
REQUIRED = {q[0] for q in BANK}

def create_diagnostic(db, lesson_key):
    group, _, rev = source_snapshot(db, lesson_key)
    extraction = db.get(TopicExtraction, lesson_key)
    if not extraction or extraction.revision != rev:
        raise HTTPException(409, 'Extract current knowledge first')
    topic = next((t for t in extraction.payload['topics'] if t['topic']==TOPIC), None)
    if not topic or not REQUIRED.issubset({s['name'] for s in topic['subtopics']}):
        raise HTTPException(422, 'Local bank does not cover this extraction')
    key=digest([VERSION, lesson_key, rev])
    existing=db.scalar(select(Assessment).where(Assessment.key==key))
    if existing: return existing, False
    if not db.get(Knowledge, TOPIC): db.add(Knowledge(topic=TOPIC,status='awaiting_assessment'))
    questions=[]
    for i,(sub,p,o,c,e) in enumerate(BANK,1):
        q=Question(id=f'q{i}',topic=TOPIC,prompt=p,options=o,correct_index=c,explanation=e).model_dump()
        q['subtopic']=sub
        questions.append(q)
    assert len({q['prompt'] for q in questions})==len(questions)==10
    a=Assessment(key=key,title='Diagnostic: Present Perfect vs Past Simple',scope={'kind':'progressme_diagnostic','lesson_key':lesson_key,'catalog_key':group['catalog_key'],'source_revision':rev,'source_title':group['title'],'source_textbook':group['textbook'],'coverage':sorted(REQUIRED)},lesson_ids=[],questions=questions,generator=VERSION)
    db.add(a); db.flush(); return a, True

router=APIRouter(prefix='/api/progressme/assessment',tags=['progressme-assessment'])
@router.post('/{lesson_key}')
def diagnostic(lesson_key:str):
    try:
        with Session.begin() as db:
            a,created=create_diagnostic(db,lesson_key)
            return {'assessment_id':a.id,'title':a.title,'questions':len(a.questions),'generator':a.generator,'created':created,'source_title':a.scope['source_title'],'completion_changed':False}
    except IntegrityError:
        raise HTTPException(409,'Concurrent creation; retry the request')
