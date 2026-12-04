"""Daily local planner and bounded cloud-assessment queue. No cloud calls on GET."""
import logging
import time
from datetime import date, datetime, timezone, timedelta
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, StrictBool
from sqlalchemy import JSON, String, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Mapped, mapped_column
from .db import Base, Session
from .models import Assessment, Attempt, KnowledgeEvent
from .progressme import CatalogLesson, digest
from .progressme_knowledge import source_snapshot
from .progressme_ai import AIExtraction, VERSION as EXTRACT_VERSION, prepare
from .progressme_dynamic import VERSION as BANK, GenerateRequest, generate_assessment
from .services import MIN_ITEMS
from .progressme_activity import activity_view, sync as sync_activity

log = logging.getLogger(__name__)
router = APIRouter(prefix='/api/agent', tags=['personal-agent'])

class AgentSettings(Base):
    __tablename__ = 'personal_agent_settings'
    id: Mapped[int] = mapped_column(primary_key=True)
    automatic: Mapped[bool] = mapped_column(default=False)

class DailyJob(Base):
    __tablename__ = 'personal_agent_daily_jobs'
    day: Mapped[str] = mapped_column(String(10), primary_key=True)
    state: Mapped[str] = mapped_column(String(20))
    plan: Mapped[dict] = mapped_column(JSON)
    assessment_id: Mapped[int | None] = mapped_column(nullable=True)
    started: Mapped[float | None] = mapped_column(nullable=True)
    error: Mapped[str | None] = mapped_column(String(300), nullable=True)

class SettingsInput(BaseModel):
    enabled: StrictBool


def today():
    return datetime.now(timezone.utc).date()


def source_list(db):
    valid=[]; stale=0
    homework = activity_view(db)['eligible']
    for row in db.scalars(select(AIExtraction).order_by(AIExtraction.lesson_key)):
        try:
            g, sections, rev = source_snapshot(db, row.lesson_key)
            if row.revision != digest([EXTRACT_VERSION, rev, prepare(sections)]):
                stale += 1; continue
        except HTTPException:
            stale += 1; continue
        cat = db.get(CatalogLesson, g['catalog_key'])
        if cat is None:
            stale += 1; continue
        names={t['topic']:t['category'] for t in row.payload['topics']}
        valid.append({'lesson_key':row.lesson_key,'catalog_key':cat.key,'title':cat.title,
                      'textbook':cat.textbook,'completed_on':cat.completed_on,'homework_status':homework.get(cat.key),'revision':row.revision,
                      'topics':names})
    return valid, stale


def utc_day(dt):
    return (dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)).date()


REVIEW_INTERVALS = (7, 14, 30, 60)


def learning_state(db, attempts, works):
    # Rebuild from the audit log; excluded and demo attempts do not affect scheduling.
    result={}
    for e in db.scalars(select(KnowledgeEvent).order_by(KnowledgeEvent.id)):
        if e.details.get('technical'): continue
        evidence_id=None
        if e.source=='assessment':
            a=attempts.get(e.details.get('attempt_id'))
            work=works.get(a.assessment_id) if a else None
            if not a or a.result.get('technical') or not work or work.generator=='demo-bank': continue
            evidence_id=('assessment',work.id)
        elif e.source=='external': evidence_id=('external',e.id)
        s=result.setdefault(e.topic,{'status':'awaiting_assessment','score':None,'last':None,
            'due':None,'streak':0,'last_success':None,'seen_successes':set(),'assessments':0,'errors':0,'items':0})
        event_day=utc_day(e.created_at)
        if e.source=='manual':
            if e.after not in ('mastered','needs_review'): continue
            s.update(status=e.after,last=event_day,streak=0,last_success=None,
                     due=event_day+timedelta(days=7 if e.after=='mastered' else 0))
        elif e.source in ('assessment','external'):
            c,n=e.details.get('correct'),e.details.get('total')
            if type(c) is not int or type(n) is not int or not 0<=c<=n or n==0: continue
            s['score']=100*c/n
            s['assessments']+=1; s['errors']+=n-c; s['items']+=n
            if n<MIN_ITEMS: continue  # Small samples cannot change mastery or its review date.
            s['last']=event_day
            if c*5>n*4:
                was_mastered=s['status']=='mastered'
                independent=evidence_id not in s['seen_successes'] and (s['last_success'] is None or event_day>s['last_success'])
                s['seen_successes'].add(evidence_id)
                s['status']='mastered'
                if independent:
                    s['streak']=min(s['streak']+1,len(REVIEW_INTERVALS))
                    s['last_success']=event_day
                    s['due']=event_day+timedelta(days=REVIEW_INTERVALS[s['streak']-1])
                elif not was_mastered or s['due'] is None:
                    # A repeated successful work can meet the existing mastery rule,
                    # but cannot lengthen a streak or postpone an existing review.
                    s['streak']=0
                    s['due']=event_day+timedelta(days=REVIEW_INTERVALS[0])
            else:
                s['status']='needs_review' if s['status'] in ('mastered','needs_review') else 'needs_practice'
                s.update(streak=0,last_success=None,due=event_day)
    return result


def adaptive_view(name,category,s,day):
    status=s.get('status','awaiting_assessment'); due=s.get('due')
    return {'topic':name,'category':category,'status':status,'score':s.get('score'),
            'last_assessed':s['last'].isoformat() if s.get('last') else None,
            'next_review':due.isoformat() if due else None,
            'due':due is None or due<=day,'successful_review_streak':s.get('streak',0),
            'assessments':s.get('assessments',0),'errors':s.get('errors',0),'items':s.get('items',0)}


def plan(db, day):
    sources,stale=source_list(db)
    works={w.id:w for w in db.scalars(select(Assessment))}
    attempts={a.id:a for a in db.scalars(select(Attempt))}
    exposed={a.assessment_id for a in attempts.values()}
    practiced=set()
    for a in attempts.values():
        w=works.get(a.assessment_id)
        if not w or w.generator!=BANK or a.result.get('technical'): continue
        for t,r in a.result.get('topics',{}).items():
            if r.get('total',0)>0: practiced.add((w.scope.get('lesson_key'),w.scope.get('catalog_key'),t))
    state=learning_state(db,attempts,works)
    candidates=[]; eligible=set(); all_topics=set(); mastered=set(); adaptive={}
    # One lesson per assessment (existing generator contract). Globally dedup exact topic names.
    for src in sources:
        ranked=[]
        for name,cat in src['topics'].items():
            all_topics.add(name)
            if not src['completed_on'] and not src['homework_status'] and (src['lesson_key'],src['catalog_key'],name) not in practiced: continue
            eligible.add(name)
            s=state.get(name,{'status':'awaiting_assessment','score':None,'last':None})
            status=s['status']; last=s['last']
            review=adaptive_view(name,cat,s,day); adaptive.setdefault(name,review)
            if status=='mastered':
                mastered.add(name)
                if not review['due']: continue
                rank=3; reason='Плановое повторение усвоенной темы'
            elif status in ('needs_review','needs_practice'):
                rank=0 if status=='needs_review' else 1; reason='Повторить после ошибок'
            else:
                rank=2; reason='Первичная проверка знаний'
            # Overdue scheduled reviews are prioritized over brand-new topics;
            # repeated errors break ties among equally weak topics.
            if status=='mastered': rank=2 if review['next_review'] and date.fromisoformat(review['next_review'])<day else 3
            error_rate=s.get('errors',0)/max(1,s.get('items',0))
            ranked.append(((rank,s['score'] if s['score'] is not None else 101, -error_rate, last or date.min,name),
                           {'topic':name,'category':cat,'status':status,'score':s['score'],'reason':reason,
                            'next_review':review['next_review']}))
        ranked.sort(key=lambda x:x[0])
        if not ranked: continue
        # Reuse an unattempted exact-scope work, otherwise use the first unused variant.
        chosen=[x[1] for x in ranked[:2]]
        names=sorted(t['topic'] for t in chosen)
        prior=[w for w in works.values() if w.generator==BANK and w.scope.get('lesson_key')==src['lesson_key']
               and w.scope.get('source_revision')==src['revision'] and sorted(w.scope.get('topics',[]))==names]
        pending=next((w for w in sorted(prior,key=lambda x:x.id) if w.id not in exposed),None)
        used={w.scope.get('variant') for w in prior}
        variant=pending.scope.get('variant') if pending else next((v for v in range(1,21) if v not in used),None)
        if variant is None: continue
        candidates.append((ranked[0][0],src['lesson_key'],{'lesson_key':src['lesson_key'],'catalog_key':src['catalog_key'],
            'title':src['title'],'revision':src['revision'],'topics':chosen,'variant':variant,
            'reuse_assessment_id':pending.id if pending else None,'questions':5*len(chosen),'estimated_minutes':5*len(chosen)}))
    candidates.sort(key=lambda x:(x[0],x[1]))
    return {'date':day.isoformat(),'timezone':'UTC','recommendation':candidates[0][2] if candidates else None,
            'stats':{'catalog_lessons':len(list(db.scalars(select(CatalogLesson.key)))),
                     'current_extractions':len(sources),'stale_extractions':stale,'extracted_topics':len(all_topics),
                     'eligible_topics':len(eligible),'mastered_topics':len(mastered),
                     'confirmed_lessons':sum(bool(s['completed_on']) for s in sources),
                     'homework_eligible_lessons':sum(bool(s['homework_status']) for s in sources)},
            'adaptive':{'due_count':sum(t['due'] for t in adaptive.values()),
                        'scheduled_count':sum(not t['due'] for t in adaptive.values()),
                        'topics':sorted(adaptive.values(),key=lambda t:(not t['due'],t['next_review'] or day.isoformat(),t['topic'])),
                        'interval_days':list(REVIEW_INTERVALS)},
            'sources':[{k:v for k,v in s.items() if k not in ('topics','revision')}|{'topic_count':len(s['topics'])} for s in sources]}


def automatic(db):
    s=db.get(AgentSettings,1)
    return bool(s and s.automatic)


def job_view(db, job):
    if not job: return None
    status=job.state
    if status=='ready':
        attempts=list(db.scalars(select(Attempt).where(Attempt.assessment_id==job.assessment_id)))
        if any(not a.result.get('technical') for a in attempts): status='completed'
        elif attempts: status='technical_only'
    return {'state':status,'assessment_id':job.assessment_id,'plan':job.plan,'error':job.error}


def enqueue(db,day):
    key=day.isoformat(); existing=db.get(DailyJob,key)
    if existing: return job_view(db,existing)
    r=plan(db,day)['recommendation']
    if not r: return None
    # Existing, unattempted assessment can be reused at zero cost.
    reuse=r['reuse_assessment_id']
    j=DailyJob(day=key,state='ready' if reuse else 'queued',plan=r,assessment_id=reuse)
    db.add(j); db.flush(); return job_view(db,j)


def request_job(day):
    try:
        with Session.begin() as db: return enqueue(db,day)
    except IntegrityError:
        with Session() as db: return job_view(db,db.get(DailyJob,day.isoformat()))


def tick():
    day=today(); key=day.isoformat()
    with Session.begin() as db:
        sync_activity(db)
        # A killed worker leaves an audit record. Never silently repeat a paid call.
        db.execute(update(DailyJob).where(DailyJob.state=='running',DailyJob.started<time.time()-600)
                   .values(state='failed',error='Генерация прервана; автоматический повтор отключён.'))
        auto=automatic(db)
    if auto: request_job(day)
    with Session.begin() as db:
        job=db.get(DailyJob,key)
        if not job or job.state!='queued': return
        p=job.plan
        result=db.execute(update(DailyJob).where(DailyJob.day==key,DailyJob.state=='queued')
                          .values(state='running',started=time.time()))
        if result.rowcount!=1: return
    try:
        # Recheck current eligibility and source revision before paid generation.
        with Session() as db:
            current=plan(db,day)['recommendation']
            if not current or any(current[k]!=p[k] for k in ('lesson_key','revision','topics','variant','reuse_assessment_id')):
                raise ValueError('План изменился до генерации; повтор сегодня отключён.')
        r=generate_assessment(p['lesson_key'],GenerateRequest(topics=[t['topic'] for t in p['topics']],variant=p['variant']))
        with Session.begin() as db:
            db.execute(update(DailyJob).where(DailyJob.day==key,DailyJob.state=='running')
                       .values(state='ready',assessment_id=r['assessment_id']))
    except Exception as exc:
        # No secrets or raw upstream data in the dashboard.
        log.warning('Daily agent generation failed (%s)',type(exc).__name__)
        msg='Не удалось подготовить работу. Автоматический повтор сегодня отключён.'
        if isinstance(exc,ValueError): msg='План изменился до генерации. Повтор сегодня отключён.'
        with Session.begin() as db:
            db.execute(update(DailyJob).where(DailyJob.day==key,DailyJob.state=='running').values(state='failed',error=msg))

@router.get('/today')
def get_today():
    day=today()
    with Session() as db:
        return {**plan(db,day),'automatic':automatic(db),'job':job_view(db,db.get(DailyJob,day.isoformat())),
                'policy':{'max_agent_generations_per_day':1,'automatic_retries':0,'semantic_validation':'not_implemented'}}

@router.post('/prepare')
def prepare_today():
    r=request_job(today())
    if not r: raise HTTPException(409,'Нет подтверждённых тем для проверки')
    return r

@router.post('/automatic')
def set_automatic(item:SettingsInput):
    try:
        with Session.begin() as db:
            s=db.get(AgentSettings,1)
            if not s: db.add(AgentSettings(id=1,automatic=item.enabled))
            else: s.automatic=item.enabled
    except IntegrityError:
        with Session.begin() as db: db.get(AgentSettings,1).automatic=item.enabled
    return {'automatic':item.enabled}
