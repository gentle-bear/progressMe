from datetime import date
from typing import Literal
from pydantic import BaseModel, Field, field_validator, model_validator

class LessonInput(BaseModel):
    source: str = Field(min_length=1,max_length=80)
    external_id: str = Field(min_length=1,max_length=200)
    textbook: str = Field(min_length=1,max_length=200)
    module: str = Field(min_length=1,max_length=200)
    title: str = Field(min_length=1,max_length=200)
    completed: bool = False
    completed_on: date | None = None
    topics: list[str] = Field(min_length=1,max_length=20)
    material: str = Field(min_length=1,max_length=20000)
    @field_validator('topics')
    @classmethod
    def normalize(cls, v):
        vals = list(dict.fromkeys(' '.join(x.lower().split()) for x in v))
        if any(not x or len(x)>200 for x in vals): raise ValueError('Invalid topic')
        return vals
    @model_validator(mode='after')
    def dates(self):
        if self.completed != bool(self.completed_on): raise ValueError('Completed lessons require completed_on; incomplete lessons must not have it')
        return self

class Scope(BaseModel):
    kind: Literal['all','module','period','lesson','topic'] = 'all'
    textbook: str | None = None
    module: str | None = None
    start: date | None = None
    end: date | None = None
    lesson_id: int | None = None
    topic: str | None = None
    @model_validator(mode='after')
    def validate_scope(self):
        if self.kind=='module' and not (self.textbook and self.module): raise ValueError('textbook and module required')
        if self.kind=='period' and (not self.start or not self.end or self.start>self.end): raise ValueError('valid start and end required')
        if self.kind=='lesson' and not self.lesson_id: raise ValueError('lesson_id required')
        if self.kind=='topic' and not self.topic: raise ValueError('topic required')
        return self

class Question(BaseModel):
    id: str = Field(min_length=1,max_length=80)
    topic: str
    prompt: str = Field(min_length=5,max_length=500)
    options: list[str] = Field(min_length=4,max_length=4)
    correct_index: int = Field(ge=0,le=3)
    explanation: str = Field(min_length=1,max_length=1000)
    @model_validator(mode='after')
    def distinct(self):
        if any(not x.strip() for x in self.options) or len({x.strip().casefold() for x in self.options})!=4: raise ValueError('Options must be distinct')
        return self

class Submission(BaseModel):
    answers: dict[str,int]
    technical: bool = False

class Manual(BaseModel):
    mastered: bool = True

class ExternalResult(BaseModel):
    correct: int = Field(ge=0)
    total: int = Field(gt=0)
    @model_validator(mode='after')
    def bounds(self):
        if self.correct>self.total: raise ValueError('correct exceeds total')
        return self
