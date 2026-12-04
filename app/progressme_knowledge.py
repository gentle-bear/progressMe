"""Local, evidence-based grammar extraction. Does not infer completion or mastery."""
import re
from fastapi import APIRouter, HTTPException
from sqlalchemy import JSON, String, select
from sqlalchemy.orm import Mapped, mapped_column
from .db import Base, Session
from .progressme import Capture, captured_groups, digest

RULE_VERSION = 'grammar-rules-v1'
# Deliberately narrow: explicit grammar headings, not mentions inside exercises.
RULES = [
    ('present perfect vs past simple', r'present perfect\s+(?:and|vs\.?|versus|/)\s+past simple|past simple\s+(?:and|vs\.?|versus|/)\s+present perfect'),
    ('present perfect', r'present perfect'),
    ('past simple', r'past simple'),
    ('present simple', r'present simple'),
    ('present continuous', r'present continuous'),
    ('past continuous', r'past continuous'),
    ('present perfect continuous', r'present perfect continuous'),
    ('articles', r'(?:articles(?:\s*\(a/an/the\))?|a/an/the)'),
]
SUBTOPICS = {
    'life experiences': r'life experiences[^\n]*',
    'present results': r'present results[^\n]*',
    'unfinished time periods': r'unfinished time periods[^\n]*',
    'finished past actions': r'finished actions in the past[^\n]*|finished past actions[^\n]*',
}

class TopicExtraction(Base):
    __tablename__ = 'progressme_topic_extractions'
    lesson_key: Mapped[str] = mapped_column(String(64), primary_key=True)
    revision: Mapped[str] = mapped_column(String(64))
    payload: Mapped[dict] = mapped_column(JSON)


def source_snapshot(db, lesson_key):
    g=next((g for g in captured_groups(db) if g['lesson_key']==lesson_key),None)
    if not g: raise HTTPException(404,'Captured lesson not found')
    if g['link_status']!='verified_manual': raise HTTPException(409,'Verified lesson link required')
    sections=[]
    for c in db.scalars(select(Capture).where(Capture.kind=='section').order_by(Capture.key)):
        p=c.payload
        if p.get('lesson_key')==lesson_key and p.get('classroom_key')==g['classroom_key']:
            if isinstance(p.get('text'),str):
                sections.append((c.key,c.revision,str(p.get('name','')),p['text']))
    rev=digest([RULE_VERSION,g['catalog_key'],[(s[0],s[1]) for s in sections]])
    return g,sections,rev


def extract_topics(sections):
    topics={}
    for key,rev,name,raw in sections:
        if name.strip().casefold() not in ('grammar focus','grammar'): continue
        # Headings only; exact matched text is retained as evidence.
        lines=[x.strip() for x in raw.splitlines()]
        found={}
        for topic,pattern in RULES:
            match=next((line for line in lines if re.fullmatch(pattern,line,re.I)),None)
            if match: found[topic]=match
        # A contrast is one independently assessed skill; component headings
        # are not duplicate assessment topics in this MVP.
        if 'present perfect vs past simple' in found:
            found.pop('present perfect',None); found.pop('past simple',None)
        for topic,match in found.items():
            t=topics.setdefault(topic,{'topic':topic,'category':'grammar','evidence':[],'subtopics':[],'mastery':'not_assessed'})
            t['evidence'].append({'capture_key':key,'section':name,'quote':match})
            if topic=='present perfect vs past simple':
                for label,pat in SUBTOPICS.items():
                    m=re.search(pat,raw,re.I)
                    if m and not any(x['name']==label for x in t['subtopics']):
                        t['subtopics'].append({'name':label,'capture_key':key,'quote':m.group(0)[:300]})
    return sorted(topics.values(),key=lambda x:x['topic'])


def extract(db,lesson_key):
    g,sections,rev=source_snapshot(db,lesson_key)
    existing=db.get(TopicExtraction,lesson_key)
    if existing and existing.revision==rev:
        return {**existing.payload,'changed':False}
    topics=extract_topics(sections)
    payload={'lesson_key':lesson_key,'catalog_key':g['catalog_key'],'title':g['title'],'textbook':g['textbook'],
             'extractor':RULE_VERSION,'revision':rev,'section_count':len(sections),'topics':topics,
             'coverage':{'grammar':'explicit_headings_only','vocabulary':'not_implemented','homework':'excluded'},
             'completion_changed':False,'mastery_changed':False}
    if existing: existing.revision=rev; existing.payload=payload
    else: db.add(TopicExtraction(lesson_key=lesson_key,revision=rev,payload=payload))
    db.flush()
    return {**payload,'changed':True}

router=APIRouter(prefix='/api/progressme/knowledge',tags=['progressme-knowledge'])

@router.post('/extract')
def extract_all():
    with Session.begin() as db:
        groups=captured_groups(db)
        results=[extract(db,g['lesson_key']) for g in groups if g['link_status']=='verified_manual']
        return {'lessons':len(results),'skipped_unlinked':sum(g['link_status']!='verified_manual' for g in groups),'topics':sum(len(x['topics']) for x in results),'results':results}

@router.get('')
def list_extractions():
    with Session() as db:
        results=[]
        for row in db.scalars(select(TopicExtraction).order_by(TopicExtraction.lesson_key)):
            try: _,_,rev=source_snapshot(db,row.lesson_key); stale=rev!=row.revision
            except HTTPException: stale=True
            results.append({**row.payload,'stale':stale})
        return {'results':results}
