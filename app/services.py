import hashlib, json
from datetime import date
from sqlalchemy import select
from .models import Lesson, Assessment, Attempt, Knowledge, KnowledgeEvent
from .schemas import Scope
from .generation import generate, validate

MIN_ITEMS=5

def digest(x): return hashlib.sha256(json.dumps(x,sort_keys=True,ensure_ascii=False).encode()).hexdigest()

def import_lesson(db, item):
    data=item.model_dump(mode='json'); revision=digest(data)
    obj=db.scalar(select(Lesson).where(Lesson.source==item.source,Lesson.external_id==item.external_id))
    if obj and obj.revision==revision: return obj,False
    if not obj:
        obj=Lesson(**data,revision=revision); db.add(obj)
    else:
        for k,v in data.items(): setattr(obj,k,v)
        obj.revision=revision
    for t in item.topics:
        state=db.get(Knowledge,t)
        if not state: db.add(Knowledge(topic=t,status='awaiting_assessment' if item.completed else 'in_progress'))
        elif item.completed and state.status=='in_progress': state.status='awaiting_assessment'
    db.flush(); return obj,True

def select_lessons(db, scope):
    q=select(Lesson).where(Lesson.completed.is_(True)).order_by(Lesson.id)
    if scope.textbook: q=q.where(Lesson.textbook==scope.textbook)
    if scope.kind=='module': q=q.where(Lesson.module==scope.module)
    if scope.kind=='lesson': q=q.where(Lesson.id==scope.lesson_id)
    if scope.kind=='period': q=q.where(Lesson.completed_on>=scope.start.isoformat(),Lesson.completed_on<=scope.end.isoformat())
    lessons=list(db.scalars(q))
    if scope.kind=='topic': lessons=[l for l in lessons if scope.topic.lower().strip() in l.topics]
    return lessons

def make_assessment(db, scope, title=None):
    lessons=select_lessons(db,scope)
    if not lessons: raise ValueError('No completed lessons match the scope')
    topics=sorted({t for l in lessons for t in l.topics}) if scope.kind!='topic' else [scope.topic.lower().strip()]
    if len(topics)>12: raise ValueError('Prototype limit: 12 topics per assessment; split the scope')
    config=scope.model_dump(mode='json'); key=digest([config,[(l.id,l.revision) for l in lessons]])
    existing=db.scalar(select(Assessment).where(Assessment.key==key))
    if existing: return existing
    questions,model=generate(lessons,topics); validate(questions,topics)
    obj=Assessment(key=key,title=title or f'{scope.kind.title()} assessment',scope=config,lesson_ids=[l.id for l in lessons],questions=questions,generator=model)
    db.add(obj); db.flush(); return obj

def update_knowledge(db, topic, correct, total, source, details):
    k=db.get(Knowledge,topic)
    if not k: raise ValueError('Unknown topic')
    before=k.status; score=correct/total*100; k.score=score
    if total>=MIN_ITEMS:
        if correct*5>total*4: k.status='mastered'; k.mastery_source=source
        else:
            k.status='needs_review' if before in ('mastered','needs_review') else 'needs_practice'
            k.mastery_source=None
    db.add(KnowledgeEvent(topic=topic,source=source,before=before,after=k.status,score=score,details={**details,'correct':correct,'total':total}))
    return k

def manual(db,topic,mastered):
    k=db.get(Knowledge,topic)
    if not k: raise ValueError('Unknown topic')
    before=k.status; k.status='mastered' if mastered else 'needs_review'; k.mastery_source='manual' if mastered else None
    db.add(KnowledgeEvent(topic=topic,source='manual',before=before,after=k.status,score=k.score,details={}))
    return k

def evaluate(db,assessment,answers,technical=False):
    if set(answers)!={q['id'] for q in assessment.questions} or any(not 0<=x<=3 for x in answers.values()): raise ValueError('Submit exactly one valid answer per question')
    topics={}; feedback=[]
    for q in assessment.questions:
        ok=answers[q['id']]==q['correct_index']; t=topics.setdefault(q['topic'],{'correct':0,'total':0}); t['correct']+=int(ok); t['total']+=1
        feedback.append({'id':q['id'],'topic':q['topic'],'correct':ok,'correct_index':q['correct_index'],'explanation':q['explanation']})
    result={'correct':sum(t['correct'] for t in topics.values()),'total':len(assessment.questions),'topics':topics,'feedback':feedback}
    result['technical']=technical
    result['score']=100*result['correct']/result['total']; a=Attempt(assessment_id=assessment.id,answers=answers,result=result); db.add(a); db.flush()
    if not technical:
        for topic,t in topics.items(): update_knowledge(db,topic,t['correct'],t['total'],'assessment',{'attempt_id':a.id})
    return a

def complete_lesson(db, lesson):
    if not lesson.completed:
        lesson.completed=True; lesson.completed_on=date.today().isoformat(); lesson.revision=digest([lesson.revision,lesson.completed_on])
        for t in lesson.topics:
            k=db.get(Knowledge,t)
            if k and k.status=='in_progress': k.status='awaiting_assessment'
    return lesson
