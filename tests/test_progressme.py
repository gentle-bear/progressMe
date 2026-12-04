import json
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from app.progressme import Base, Capture, CatalogLesson, ingest

def test_ingest(tmp_path):
    book='a'*64; classroom='b'*64; section='c'*64
    for kind,key,item in [('book',book,{'book_key':book,'name':'Book','lessons':[{'title':'One'},{'title':'Two'}]}),('section',section,{'section_key':section,'lesson_key':'d'*64,'text':'Grammar'})]:
        p=tmp_path/kind; p.mkdir(); (p/f'{key}.json').write_text(json.dumps({'kind':kind,'classroom_key':classroom,**item}))
    engine=create_engine('sqlite://'); Base.metadata.create_all(engine)
    with Session(engine) as db:
        assert ingest(db,tmp_path)['new']==2
        assert ingest(db,tmp_path)['unchanged']==2
        rows=list(db.scalars(select(CatalogLesson)))
        assert len(rows)==2 and all(r.completed_on is None for r in rows)
        rows[0].completed_on='2026-11-25'; db.flush()
        assert ingest(db,tmp_path)['new_catalog_lessons']==0
        assert rows[0].completed_on=='2026-11-25'
        assert len(list(db.scalars(select(Capture))))==2
