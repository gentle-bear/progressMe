import pytest
from fastapi import HTTPException
from app.progressme_dynamic import validate_questions,GenerateRequest
from pydantic import ValidationError
TOPICS=[{'topic':'present perfect','category':'grammar'},{'topic':'past simple','category':'grammar'}]
def fixture():
    return {'questions':[{'topic':t['topic'],'prompt':f'Original question {j} for {t["topic"]}','options':['a','b','c','d'],'correct_index':j%4,'explanation':'Explanation'} for t in TOPICS for j in range(5)]}
def test_valid():assert len(validate_questions(fixture(),TOPICS))==10
@pytest.mark.parametrize('change',[lambda q:q.pop(),lambda q:q[0].update(topic='unknown'),lambda q:q[0].update(correct_index=True),lambda q:q[0].update(options=['a','a','c','d']),lambda q:q[0].update(prompt=q[1]['prompt']),lambda q:q[0].update(topic='past simple')])
def test_invalid(change):
    f=fixture();change(f['questions'])
    with pytest.raises(HTTPException):validate_questions(f,TOPICS)
def test_bounds():
    with pytest.raises(ValidationError):GenerateRequest(topics=['a','b','c'])
