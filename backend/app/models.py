from datetime import datetime

from sqlalchemy import JSON, DateTime, Float, ForeignKey, Index, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


def utcnow() -> datetime:
    return datetime.utcnow()


class Customer(Base):
    __tablename__ = "customers"

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    domain: Mapped[str] = mapped_column(String(200), default="")
    industry: Mapped[str] = mapped_column(String(120), default="")
    segment: Mapped[str] = mapped_column(String(80), default="Mid-market")
    owner: Mapped[str] = mapped_column(String(120), default="Maya Chen")
    bank_id: Mapped[str] = mapped_column(String(80), unique=True)
    summary: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class Stakeholder(Base):
    __tablename__ = "stakeholders"

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    customer_id: Mapped[str] = mapped_column(ForeignKey("customers.id"))
    name: Mapped[str] = mapped_column(String(160))
    title: Mapped[str] = mapped_column(String(160), default="")
    role: Mapped[str] = mapped_column(String(40), default="influencer")
    influence: Mapped[int] = mapped_column(Integer, default=3)
    sentiment: Mapped[str] = mapped_column(String(40), default="neutral")
    communication_style: Mapped[str] = mapped_column(Text, default="")
    notes: Mapped[str] = mapped_column(Text, default="")


class Deal(Base):
    __tablename__ = "deals"

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    customer_id: Mapped[str] = mapped_column(ForeignKey("customers.id"))
    name: Mapped[str] = mapped_column(String(200))
    amount: Mapped[int] = mapped_column(Integer, default=0)
    stage: Mapped[str] = mapped_column(String(40), default="discovery")
    owner: Mapped[str] = mapped_column(String(120), default="Maya Chen")
    close_date: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    closed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    health_score: Mapped[int] = mapped_column(Integer, default=70)
    risk_level: Mapped[str] = mapped_column(String(20), default="watch")
    probability: Mapped[int] = mapped_column(Integer, default=40)
    last_scored_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class Interaction(Base):
    __tablename__ = "interactions"

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    customer_id: Mapped[str] = mapped_column(ForeignKey("customers.id"))
    deal_id: Mapped[str | None] = mapped_column(ForeignKey("deals.id"), nullable=True)
    channel: Mapped[str] = mapped_column(String(40), default="meeting")
    direction: Mapped[str] = mapped_column(String(20), default="outbound")
    title: Mapped[str] = mapped_column(String(240))
    body: Mapped[str] = mapped_column(Text, default="")
    occurred_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    sentiment: Mapped[str] = mapped_column(String(20), default="neutral")
    outcome: Mapped[str] = mapped_column(String(40), default="held")
    participants: Mapped[list] = mapped_column(JSON, default=lambda: [])

    __table_args__ = (Index("ix_interactions_customer", "customer_id", "occurred_at"),)


class Commitment(Base):
    __tablename__ = "commitments"

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    customer_id: Mapped[str] = mapped_column(ForeignKey("customers.id"))
    deal_id: Mapped[str | None] = mapped_column(ForeignKey("deals.id"), nullable=True)
    owner: Mapped[str] = mapped_column(String(20), default="us")
    text: Mapped[str] = mapped_column(Text)
    due_date: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    status: Mapped[str] = mapped_column(String(20), default="open")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class Objection(Base):
    __tablename__ = "objections"

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    customer_id: Mapped[str] = mapped_column(ForeignKey("customers.id"))
    deal_id: Mapped[str | None] = mapped_column(ForeignKey("deals.id"), nullable=True)
    theme: Mapped[str] = mapped_column(String(60))
    statement: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(20), default="open")
    outcome: Mapped[str] = mapped_column(String(20), default="pending")
    response_used: Mapped[str] = mapped_column(Text, default="")
    occurred_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class Competitor(Base):
    __tablename__ = "competitors"

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    name: Mapped[str] = mapped_column(String(160), unique=True)
    summary: Mapped[str] = mapped_column(Text, default="")
    strengths: Mapped[list] = mapped_column(JSON, default=lambda: [])
    weaknesses: Mapped[list] = mapped_column(JSON, default=lambda: [])
    differentiators: Mapped[list] = mapped_column(JSON, default=lambda: [])
    do_not_say: Mapped[list] = mapped_column(JSON, default=lambda: [])


class CompetitorMention(Base):
    __tablename__ = "competitor_mentions"

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    competitor_id: Mapped[str] = mapped_column(ForeignKey("competitors.id"))
    customer_id: Mapped[str] = mapped_column(ForeignKey("customers.id"))
    deal_id: Mapped[str | None] = mapped_column(ForeignKey("deals.id"), nullable=True)
    context: Mapped[str] = mapped_column(Text, default="")
    outcome: Mapped[str] = mapped_column(String(20), default="open")
    occurred_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class Memory(Base):
    __tablename__ = "memories"

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    customer_id: Mapped[str] = mapped_column(ForeignKey("customers.id"))
    bank_id: Mapped[str] = mapped_column(String(80))
    content: Mapped[str] = mapped_column(Text)
    memory_type: Mapped[str] = mapped_column(String(40), default="world")
    context: Mapped[str] = mapped_column(String(80), default="interaction")
    source_interaction_id: Mapped[str | None] = mapped_column(String(40), nullable=True)
    entities: Mapped[list] = mapped_column(JSON, default=lambda: [])
    embedding: Mapped[list] = mapped_column(JSON, default=lambda: [])
    hindsight_id: Mapped[str] = mapped_column(String(80), default="")
    salience: Mapped[int] = mapped_column(Integer, default=1)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

    __table_args__ = (Index("ix_memories_customer", "customer_id", "created_at"),)


class Insight(Base):
    __tablename__ = "insights"

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    scope: Mapped[str] = mapped_column(String(20), default="customer")
    customer_id: Mapped[str | None] = mapped_column(ForeignKey("customers.id"), nullable=True)
    title: Mapped[str] = mapped_column(String(240))
    detail: Mapped[str] = mapped_column(Text)
    kind: Mapped[str] = mapped_column(String(40), default="observation")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class HealthSnapshot(Base):
    __tablename__ = "health_snapshots"

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    deal_id: Mapped[str] = mapped_column(ForeignKey("deals.id"))
    score: Mapped[int] = mapped_column(Integer)
    risk_level: Mapped[str] = mapped_column(String(20))
    probability: Mapped[int] = mapped_column(Integer, default=0)
    reasons: Mapped[list] = mapped_column(JSON, default=lambda: [])
    recommendations: Mapped[list] = mapped_column(JSON, default=lambda: [])
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class Followup(Base):
    __tablename__ = "followups"

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    deal_id: Mapped[str] = mapped_column(ForeignKey("deals.id"))
    customer_id: Mapped[str] = mapped_column(ForeignKey("customers.id"))
    channel: Mapped[str] = mapped_column(String(40))
    subject: Mapped[str] = mapped_column(String(240), default="")
    body: Mapped[str] = mapped_column(Text)
    grounded_in: Mapped[list] = mapped_column(JSON, default=lambda: [])
    why: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class AgentRun(Base):
    __tablename__ = "agent_runs"

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    agent: Mapped[str] = mapped_column(String(40))
    customer_id: Mapped[str | None] = mapped_column(String(40), nullable=True)
    deal_id: Mapped[str | None] = mapped_column(String(40), nullable=True)
    summary: Mapped[str] = mapped_column(Text, default="")
    payload: Mapped[dict] = mapped_column(JSON, default=lambda: {})
    output: Mapped[dict] = mapped_column(JSON, default=lambda: {})
    memories_used: Mapped[int] = mapped_column(Integer, default=0)
    used_hindsight: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class LabStep(Base):
    __tablename__ = "lab_steps"

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    step_index: Mapped[int] = mapped_column(Integer)
    title: Mapped[str] = mapped_column(String(200))
    coverage_with: Mapped[float] = mapped_column(Float, default=0)
    coverage_without: Mapped[float] = mapped_column(Float, default=0)
    health_with: Mapped[int] = mapped_column(Integer)
    health_without: Mapped[int] = mapped_column(Integer)
    forgotten: Mapped[list] = mapped_column(JSON, default=lambda: [])
    recovered: Mapped[list] = mapped_column(JSON, default=lambda: [])
    brief_with: Mapped[dict] = mapped_column(JSON, default=lambda: {})
    brief_without: Mapped[dict] = mapped_column(JSON, default=lambda: {})
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class ChatMessage(Base):
    __tablename__ = "chat_messages"

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    conversation_id: Mapped[str] = mapped_column(String(80), index=True)
    customer_id: Mapped[str | None] = mapped_column(ForeignKey("customers.id"), nullable=True)
    role: Mapped[str] = mapped_column(String(20))
    content: Mapped[str] = mapped_column(Text)
    citations: Mapped[list] = mapped_column(JSON, default=lambda: [])
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)
