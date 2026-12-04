import json
from app import personal_agent as agent
from app.progressme_activity import ingest,activity_view,parse_report
from test_personal_agent import factory,DAY,CAT

def report(titles):
    return {'classroom_key':'b'*64,'coverage':'rendered_dom_only','row_label_count':len(titles),'rows':[{'path':[{'classes':['homework-lesson-item'],'text':'По уроку '+title,'icons':[{'classes':[icon]}]}]} for title,icon in titles]}

def write_report(root,items):
    p=root/'activity';p.mkdir(exist_ok=True); (p/('b'*64+'.json')).write_text(json.dumps(report(items)))

def test_activity_eligible_without_completion(factory,tmp_path):
    write_report(tmp_path,[('France','iconedv-Hourglass'),('Other business','iconedv-Done')])
    with factory.begin() as db:
        assert ingest(db,tmp_path)==1
        assert ingest(db,tmp_path)==0
        a=activity_view(db);assert a['counts']=={'submitted':1,'done_indicator':1} and a['unmatched']==1
        p=agent.plan(db,DAY);assert p['stats']['eligible_topics']==3 and p['stats']['confirmed_lessons']==0 and p['sources'][0]['homework_status']=='submitted'

def test_duplicate_title_no_eligibility(factory,tmp_path):
    write_report(tmp_path,[('France','iconedv-Hourglass'),('France','iconedv-Done')])
    with factory.begin() as db:
        ingest(db,tmp_path);assert activity_view(db)['eligible']=={} and agent.plan(db,DAY)['recommendation'] is None

def test_unknown_icon_no_eligibility(factory,tmp_path):
    write_report(tmp_path,[('France','iconedv-Pin')])
    with factory.begin() as db:
        ingest(db,tmp_path);assert agent.plan(db,DAY)['recommendation'] is None

def test_report_normalization():
    r=report([('France','iconedv-Done')]);r['rows'][0]['path'][0]['text']='По текущему уроку   France'
    assert parse_report(r)['items'][0]['title']=='France'
