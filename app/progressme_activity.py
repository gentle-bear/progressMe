"""Homework-list observations; never update lesson completion or mastery."""
import json
import os
import re
from collections import Counter
from pathlib import Path
from fastapi import APIRouter
from sqlalchemy import JSON, String, Float, select
from sqlalchemy.orm import Mapped, mapped_column
from .db import Base, Session
from .progressme import CatalogLesson, digest, is_key

class HomeworkSnapshot(Base):
    __tablename__ = 'progressme_homework_activity_snapshots'
    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    classroom_key: Mapped[str] = mapped_column(String(64), index=True)
    observed_at: Mapped[float] = mapped_column(Float)
    payload: Mapped[dict] = mapped_column(JSON)


def normalize(text):
    return ' '.join(text.split())


def parse_report(report):
    if not isinstance(report, dict) or not is_key(report.get('classroom_key')) or report.get('coverage') != 'rendered_dom_only':
        raise ValueError('Invalid homework report')
    rows=report.get('rows'); count=report.get('row_label_count')
    if not isinstance(rows,list) or type(count) is not int or count < 1 or len(rows)>count:
        raise ValueError('Invalid row count')
    items=[]
    for row in rows:
        nodes=[n for n in row.get('path',[]) if 'homework-lesson-item' in n.get('classes',[])]
        if len(nodes)!=1: continue
        n=nodes[0]
        title=re.sub(r'^По (?:текущему )?уроку\s+', '', normalize(n.get('text','')), flags=re.I)
        if not title or len(title)>500: continue
        icons={c for i in n.get('icons',[]) for c in i.get('classes',[]) if c.startswith('iconedv-')}
        status='submitted' if 'iconedv-Hourglass' in icons and 'iconedv-Done' not in icons else 'done_indicator' if 'iconedv-Done' in icons and 'iconedv-Hourglass' not in icons else 'unknown'
        items.append({'title':title,'status':status,'icons':sorted(icons)})
    if not items: raise ValueError('No identifiable homework rows')
    return {'items':items,'row_label_count':count,'coverage':'rendered_dom_only','parsed_rows':len(items)}


def ingest(db, root):
    added=0
    for path in sorted((Path(root)/'activity').glob('*.json')):
        try:
            with path.open(encoding='utf-8') as f:
                observed=os.fstat(f.fileno()).st_mtime
                report=json.load(f)
            data=parse_report(report); classroom=report['classroom_key']
            if path.stem!=classroom: continue
        except (OSError, ValueError, TypeError, AttributeError, KeyError):
            continue
        key=digest([classroom,observed,data])
        if db.get(HomeworkSnapshot,key) is None:
            db.add(HomeworkSnapshot(key=key,classroom_key=classroom,observed_at=observed,payload=data));added+=1
    db.flush()
    return added


def sync(db):
    return ingest(db,os.getenv('PROGRESSME_CAPTURE_DIR','/app/progressme-captures'))


def activity_view(db):
    latest={}
    for row in db.scalars(select(HomeworkSnapshot).order_by(HomeworkSnapshot.observed_at.desc(),HomeworkSnapshot.key)):
        latest.setdefault(row.classroom_key,row)
    cats={}
    for cat in db.scalars(select(CatalogLesson)):
        cats.setdefault((cat.classroom_key,normalize(cat.title)),[]).append(cat.key)
    items=[]; eligible={}
    for classroom,snap in latest.items():
        counts=Counter(r['title'] for r in snap.payload['items'])
        for row in snap.payload['items']:
            matches=cats.get((classroom,row['title']),[])
            # Exact unique title in the currently known classroom catalog is a provisional signal, not an identity proof.
            key=matches[0] if len(matches)==1 and counts[row['title']]==1 else None
            link='unique_title' if key else ('ambiguous' if len(matches)>1 or counts[row['title']]>1 else 'unmatched')
            items.append({**row,'catalog_key':key,'match':link,'observed_at':snap.observed_at})
            if key and row['status'] in ('submitted','done_indicator'):
                eligible[key]=row['status']
    return {'items':items,'snapshots':len(latest),'counts':dict(Counter(r['status'] for r in items)), 'eligible':eligible,
            'matched':sum(r['catalog_key'] is not None for r in items),'unmatched':sum(r['catalog_key'] is None for r in items),'coverage':'rendered_dom_only'}

router=APIRouter(prefix='/api/progressme',tags=['progressme-activity'])
@router.get('/activity')
def get_activity():
    with Session() as db: return activity_view(db)
