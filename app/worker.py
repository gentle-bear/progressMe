"""Single-worker prototype. Local JSON inbox is a stand-in for a ProgressMe adapter."""
import json, logging, os
from pathlib import Path
from sqlalchemy import select, exists
from .db import Session
from .models import Lesson, Assessment, Attempt
from .schemas import LessonInput, Scope
from .services import import_lesson, make_assessment
from .progressme import sync as progressme_sync
log=logging.getLogger(__name__)

def tick():
    progressme_sync()
    inbox=Path(os.getenv('INBOX_DIR','inbox')); inbox.mkdir(parents=True,exist_ok=True)
    for path in sorted(inbox.glob('*.json')):
        try:
            items=json.loads(path.read_text()); items=items if isinstance(items,list) else [items]
            with Session.begin() as db:
                for item in items: import_lesson(db,LessonInput.model_validate(item))
            archive=inbox/'processed'; archive.mkdir(exist_ok=True); path.replace(archive/path.name)
        except Exception: log.exception('Import failed: %s',path.name)
    # Only one waiting assessment at a time. A lesson already covered is not requeued.
    with Session.begin() as db:
        if db.scalar(select(Assessment.id).where(~exists().where(Attempt.assessment_id==Assessment.id)).limit(1)): return
        covered={i for a in db.scalars(select(Assessment)) for i in a.lesson_ids}
        pending=[l for l in db.scalars(select(Lesson).where(Lesson.completed.is_(True)).order_by(Lesson.id)) if l.id not in covered]
        if pending: make_assessment(db,Scope(kind='lesson',lesson_id=pending[0].id),f'Review: {pending[0].title}')
