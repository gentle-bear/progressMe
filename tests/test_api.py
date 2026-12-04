import json
from pathlib import Path
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from app.db import Base
from app import main, worker


def test_full_api_flow(monkeypatch,tmp_path):
    engine=create_engine('sqlite://',connect_args={'check_same_thread':False},poolclass=StaticPool)
    factory=sessionmaker(engine,expire_on_commit=False)
    monkeypatch.setattr(main,'engine',engine); monkeypatch.setattr(main,'Session',factory); monkeypatch.setattr(worker,'Session',factory)
    monkeypatch.setenv('AUTO_WORKER','0'); monkeypatch.setenv('GENERATOR','demo'); monkeypatch.setenv('INBOX_DIR',str(tmp_path))
    (tmp_path/'lessons.json').write_text(Path('examples/lessons.json').read_text())
    with TestClient(main.app) as c:
        worker.tick(); worker.tick()
        assert len(c.get('/api/lessons').json())==3
        works=c.get('/api/assessments').json(); assert len(works)==1
        a=works[0]; assert all('correct_index' not in q for q in a['questions'])
        assert c.post('/api/assessments/'+str(a['id'])+'/attempts',json={'answers':{}}).status_code==400
        assert c.post('/api/assessments/'+str(a['id'])+'/attempts',json={'answers':{q['id']:0 for q in a['questions']}}).status_code==200
        worker.tick(); assert len(c.get('/api/assessments').json())==2
        assert c.post('/api/knowledge/articles/manual',json={'mastered':True}).json()['status']=='mastered'
        assert c.post('/api/knowledge/articles/external-result',json={'correct':4,'total':5}).json()['status']=='needs_review'
