"""Local staging for ProgressMe captures; never infer learning completion."""
import hashlib
import json
import os
from datetime import date
from pathlib import Path
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from sqlalchemy import JSON, String, select, func
from sqlalchemy.orm import Mapped, mapped_column
from .db import Base, Session

class Capture(Base):
    __tablename__ = 'progressme_captures'
    key: Mapped[str] = mapped_column(String(100), primary_key=True)
    kind: Mapped[str] = mapped_column(String(20))
    revision: Mapped[str] = mapped_column(String(64))
    payload: Mapped[dict] = mapped_column(JSON)

class CatalogLesson(Base):
    __tablename__ = 'progressme_catalog_lessons'
    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    classroom_key: Mapped[str] = mapped_column(String(64))
    book_key: Mapped[str] = mapped_column(String(64))
    textbook: Mapped[str] = mapped_column(String(300))
    title: Mapped[str] = mapped_column(String(500))
    completed_on: Mapped[str | None] = mapped_column(String(10), nullable=True)

KINDS = ('catalog', 'book', 'section', 'homework')

def digest(x):
    return hashlib.sha256(json.dumps(x, ensure_ascii=False, sort_keys=True).encode()).hexdigest()

def is_key(x):
    return isinstance(x,str) and len(x)==64 and all(c in '0123456789abcdef' for c in x)

def ingest(db, root):
    stats={'new':0,'updated':0,'unchanged':0,'skipped':0,'new_catalog_lessons':0}
    for kind in KINDS:
        for path in sorted((Path(root)/kind).glob('*.json')):
            try:
                item=json.loads(path.read_text(encoding='utf-8'))
                if not isinstance(item,dict) or item.get('kind')!=kind or not is_key(path.stem) or not is_key(item.get('classroom_key')):
                    raise ValueError('invalid capture')
                if kind=='book':
                    if item.get('book_key')!=path.stem or not isinstance(item.get('name'),str) or not 0<len(item['name'])<=300 or not isinstance(item.get('lessons'),list):
                        raise ValueError('invalid book')
                if kind=='section' and (item.get('section_key')!=path.stem or not is_key(item.get('lesson_key'))): raise ValueError('invalid section')
                if kind=='homework' and item.get('homework_key')!=path.stem: raise ValueError('invalid homework')
                if kind=='catalog' and item['classroom_key']!=path.stem: raise ValueError('invalid catalog')
            except (ValueError, OSError, TypeError):
                stats['skipped']+=1; continue
            key=f'{kind}:{path.stem}'
            rev=digest({k:v for k,v in item.items() if k not in ('captured_at','content_hash')})
            row=db.get(Capture,key)
            if row is None:
                db.add(Capture(key=key,kind=kind,revision=rev,payload=item)); stats['new']+=1
            elif row.revision!=rev:
                row.revision=rev; row.payload=item; stats['updated']+=1
            else: stats['unchanged']+=1
            if kind=='book':
                # Name-based keys are provisional: never link to a captured section by guess.
                titles=[x.get('title') for x in item['lessons'] if isinstance(x,dict)]
                titles=[t.strip() for t in titles if isinstance(t,str) and 0<len(t.strip())<=500]
                from collections import Counter
                for title,n in Counter(titles).items():
                    if n!=1: continue # ambiguous titles remain in raw capture
                    lid=digest([item['classroom_key'],item['book_key'],title])
                    if db.get(CatalogLesson,lid) is None:
                        db.add(CatalogLesson(key=lid,classroom_key=item['classroom_key'],book_key=item['book_key'],textbook=item['name'],title=title)); stats['new_catalog_lessons']+=1
    db.flush()
    return stats

def sync():
    root=Path(os.getenv('PROGRESSME_CAPTURE_DIR','/app/progressme-captures'))
    if root.is_dir():
        with Session.begin() as db: return ingest(db,root)

router=APIRouter(prefix='/api/progressme',tags=['progressme'])

@router.get('/summary')
def summary():
    with Session() as db:
        counts=dict(db.execute(select(Capture.kind,func.count()).group_by(Capture.kind)).all())
        total=db.scalar(select(func.count()).select_from(CatalogLesson))
        completed=db.scalar(select(func.count()).select_from(CatalogLesson).where(CatalogLesson.completed_on.is_not(None)))
        groups=captured_groups(db)
        linked=sum(g['link_status']=='verified_manual' for g in groups)
        return {'captures':{k:counts.get(k,0) for k in KINDS},'catalog_lessons':total,'manually_completed':completed,'unknown':total-completed,'section_links':'verified' if groups and linked==len(groups) else 'partial' if linked else 'not_verified','captured_lesson_groups':len(groups),'linked_groups':linked}

@router.get('/lessons')
def lessons():
    with Session() as db:
        rows=db.scalars(select(CatalogLesson).order_by(CatalogLesson.textbook,CatalogLesson.title))
        return [{'key':r.key,'textbook':r.textbook,'title':r.title,'completed_on':r.completed_on,'status':'completed' if r.completed_on else 'unknown'} for r in rows]

class Completion(BaseModel):
    completed_on: date | None

@router.put('/lessons/{key}/completion')
def complete(key:str, body:Completion):
    if body.completed_on and body.completed_on>date.today(): raise HTTPException(422,'Future completion date')
    with Session.begin() as db:
        row=db.get(CatalogLesson,key)
        if not row: raise HTTPException(404,'Unknown lesson')
        row.completed_on=body.completed_on.isoformat() if body.completed_on else None
        return {'key':key,'completed_on':row.completed_on,'status':'completed' if row.completed_on else 'unknown'}

# Separate association table: existing catalog and capture rows are unchanged.
from sqlalchemy import ForeignKey

class VerifiedLessonLink(Base):
    __tablename__ = 'progressme_verified_lesson_links'
    lesson_key: Mapped[str] = mapped_column(String(64), primary_key=True)
    classroom_key: Mapped[str] = mapped_column(String(64))
    catalog_key: Mapped[str] = mapped_column(ForeignKey('progressme_catalog_lessons.key'), unique=True)


def captured_groups(db):
    groups = {}
    for c in db.scalars(select(Capture).where(Capture.kind=='section').order_by(Capture.key)):
        p=c.payload
        key=p.get('lesson_key'); classroom=p.get('classroom_key')
        if not is_key(key) or not is_key(classroom): continue
        g=groups.setdefault(key,{'lesson_key':key,'classroom_key':classroom,'sections':[], 'identity_conflict':False})
        if classroom!=g['classroom_key']:
            g['identity_conflict']=True
        g['sections'].append({'name':p.get('name',''), 'fields':len(p.get('fields') or []), 'text_chars':len(p.get('text') or '')})
    links={r.lesson_key:r for r in db.scalars(select(VerifiedLessonLink))}
    for key,g in groups.items():
        link=links.get(key)
        cat=db.get(CatalogLesson,link.catalog_key) if link else None
        valid=bool(link and cat and not g['identity_conflict'] and link.classroom_key==g['classroom_key']==cat.classroom_key)
        g['catalog_key']=cat.key if valid else None
        g['title']=cat.title if valid else None
        g['textbook']=cat.textbook if valid else None
        g['link_status']='verified_manual' if valid else 'unlinked'
        g['section_count']=len(g['sections'])
    return list(groups.values())


@router.get('/identity-report')
def identity_report():
    with Session() as db:
        groups=captured_groups(db)
        hw=db.scalar(select(func.count()).select_from(Capture).where(Capture.kind=='homework'))
        return {'captured_lesson_groups':len(groups),'linked_groups':sum(g['link_status']=='verified_manual' for g in groups),'unlinked_groups':sum(g['link_status']=='unlinked' for g in groups),'unlinked_homework':hw,'groups':groups}

class LinkInput(BaseModel):
    catalog_key: str


def verify_link(db, lesson_key, catalog_key):
    g=next((x for x in captured_groups(db) if x['lesson_key']==lesson_key),None)
    cat=db.get(CatalogLesson,catalog_key)
    if not g or not cat: raise HTTPException(404,'Unknown captured lesson or catalog lesson')
    if g['identity_conflict'] or g['classroom_key']!=cat.classroom_key: raise HTTPException(409,'Classroom identity mismatch')
    existing=db.get(VerifiedLessonLink,lesson_key)
    other=db.scalar(select(VerifiedLessonLink).where(VerifiedLessonLink.catalog_key==catalog_key))
    if (existing and existing.catalog_key!=catalog_key) or (other and other.lesson_key!=lesson_key): raise HTTPException(409,'Conflicting verified link; remove existing link explicitly')
    if not existing: db.add(VerifiedLessonLink(lesson_key=lesson_key,classroom_key=g['classroom_key'],catalog_key=catalog_key))
    db.flush()
    return {'lesson_key':lesson_key,'catalog_key':catalog_key,'link_status':'verified_manual','completion_changed':False}

@router.put('/identity/{lesson_key}')
def link_identity(lesson_key:str, body:LinkInput):
    from sqlalchemy.exc import IntegrityError
    try:
        with Session.begin() as db: return verify_link(db,lesson_key,body.catalog_key)
    except IntegrityError: raise HTTPException(409,'Concurrent conflicting link')

@router.delete('/identity/{lesson_key}')
def unlink_identity(lesson_key:str):
    with Session.begin() as db:
        row=db.get(VerifiedLessonLink,lesson_key)
        if row: db.delete(row)
        return {'removed':bool(row),'completion_changed':False}
