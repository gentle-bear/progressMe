import pytest
from fastapi import HTTPException
from app.progressme_ai import prepare,validate

def test_only_grammar_and_vocab():
    assert prepare([('a','rev','Grammar Focus','Present Perfect'),('b','rev','Speaking Lab','private')])==[{'source':'a','name':'Grammar Focus','text':'Present Perfect'}]

def test_exact_evidence():
    source=[{'source':'a','name':'Grammar Focus','text':'Present Perfect'}]
    out={'topics':[{'topic':'Present Perfect','category':'grammar','evidence':[{'source':'a','quote':'Present Perfect'}]}]}
    assert validate(out,source)[0]['topic']=='present perfect'
    out['topics'][0]['evidence'][0]['quote']='Past Simple'
    with pytest.raises(HTTPException): validate(out,source)

def test_bounds():
    with pytest.raises(HTTPException): prepare([('a','r','Grammar Focus','x'*12001)])
