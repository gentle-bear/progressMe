from datetime import datetime, timezone
from sqlalchemy import ForeignKey, JSON, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column
from .db import Base

def now(): return datetime.now(timezone.utc)

class Lesson(Base):
    __tablename__ = 'lessons'
    __table_args__ = (UniqueConstraint('source', 'external_id'),)
    id: Mapped[int] = mapped_column(primary_key=True)
    source: Mapped[str] = mapped_column(String(80))
    external_id: Mapped[str] = mapped_column(String(200))
    textbook: Mapped[str] = mapped_column(String(200))
    module: Mapped[str] = mapped_column(String(200))
    title: Mapped[str] = mapped_column(String(200))
    completed: Mapped[bool] = mapped_column(default=False)
    completed_on: Mapped[str | None] = mapped_column(String(10), nullable=True)
    topics: Mapped[list] = mapped_column(JSON)
    material: Mapped[str] = mapped_column(Text)
    revision: Mapped[str] = mapped_column(String(64))

class Assessment(Base):
    __tablename__ = 'assessments'
    id: Mapped[int] = mapped_column(primary_key=True)
    key: Mapped[str] = mapped_column(String(64), unique=True)
    title: Mapped[str] = mapped_column(String(200))
    scope: Mapped[dict] = mapped_column(JSON)
    lesson_ids: Mapped[list] = mapped_column(JSON)
    questions: Mapped[list] = mapped_column(JSON)
    generator: Mapped[str] = mapped_column(String(200))
    created_at: Mapped[datetime] = mapped_column(default=now)

class Attempt(Base):
    __tablename__ = 'attempts'
    id: Mapped[int] = mapped_column(primary_key=True)
    assessment_id: Mapped[int] = mapped_column(ForeignKey('assessments.id'))
    answers: Mapped[dict] = mapped_column(JSON)
    result: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(default=now)

class Knowledge(Base):
    __tablename__ = 'knowledge'
    topic: Mapped[str] = mapped_column(String(200), primary_key=True)
    status: Mapped[str] = mapped_column(String(40), default='awaiting_assessment')
    score: Mapped[float | None] = mapped_column(nullable=True)
    mastery_source: Mapped[str | None] = mapped_column(String(30), nullable=True)

class KnowledgeEvent(Base):
    __tablename__ = 'knowledge_events'
    id: Mapped[int] = mapped_column(primary_key=True)
    topic: Mapped[str] = mapped_column(String(200))
    source: Mapped[str] = mapped_column(String(40))
    before: Mapped[str] = mapped_column(String(40))
    after: Mapped[str] = mapped_column(String(40))
    score: Mapped[float | None] = mapped_column(nullable=True)
    details: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(default=now)
