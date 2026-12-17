from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.agents.crew import AGENTS, analytics, crew, deal_public, new_id, public_brief, system_status
from app.database import get_db
from app.models import AgentRun, ChatMessage, Competitor, Customer, Deal, Followup, HealthSnapshot, Interaction, Memory
from app.services.llm import complete_json
from app.services.intelligence import summarize_objections
from app.agents.crew import _objection_dict

router = APIRouter()


class CustomerIn(BaseModel):
    name: str
    domain: str = ""
    industry: str = ""
    segment: str = "Mid-market"
    owner: str = "Maya Chen"
    summary: str = ""
    deal_name: str = ""
    amount: int = 100000
    stage: str = "discovery"
    close_date: str | None = None


class InteractionIn(BaseModel):
    title: str
    body: str
    channel: str = "meeting"
    direction: str = "outbound"
    outcome: str = "held"
    occurred_at: str | None = None
    deal_id: str | None = None


class PrepareIn(BaseModel):
    use_memory: bool = True


class FollowupIn(BaseModel):
    channel: str = Field(default="email", pattern="^(email|linkedin|whatsapp)$")


class ChatIn(BaseModel):
    conversation_id: str | None = Field(default=None, max_length=80)
    customer_id: str | None = None
    message: str = Field(min_length=1, max_length=6000)


def _missing(exc: KeyError) -> HTTPException:
    return HTTPException(status_code=404, detail="Record not found")


@router.get("/health")
def health():
    return {"ok": True, "product": "DealMind AI"}


@router.get("/system")
def system(db: Session = Depends(get_db)):
    return system_status(db)


@router.get("/analytics")
def analytics_view(db: Session = Depends(get_db)):
    return analytics(db)


@router.get("/customers")
def list_customers(db: Session = Depends(get_db)):
    rows = []
    for customer in db.query(Customer).order_by(Customer.name.asc()):
        deal = db.query(Deal).filter(Deal.customer_id == customer.id).order_by(Deal.created_at.desc()).first()
        memory_count = customer and __import__("app.models", fromlist=["Memory"]).Memory
        from app.models import Memory

        count = db.query(Memory).filter(Memory.customer_id == customer.id).count()
        rows.append(
            {
                "id": customer.id,
                "name": customer.name,
                "domain": customer.domain,
                "industry": customer.industry,
                "segment": customer.segment,
                "owner": customer.owner,
                "summary": customer.summary,
                "memory_count": count,
                "deal": deal_public(deal, customer.name) if deal else None,
            }
        )
    return rows


@router.post("/customers")
def create_customer(payload: CustomerIn, db: Session = Depends(get_db)):
    return crew.create_customer(db, payload.model_dump())


@router.get("/customers/{customer_id}")
def get_customer(customer_id: str, db: Session = Depends(get_db)):
    try:
        dossier = crew.dossier(db, customer_id)
    except KeyError as exc:
        raise _missing(exc) from exc
    db.commit()
    return dossier


@router.post("/customers/{customer_id}/interactions")
def add_interaction(customer_id: str, payload: InteractionIn, db: Session = Depends(get_db)):
    try:
        return crew.add_interaction(db, customer_id, payload.model_dump())
    except KeyError as exc:
        raise _missing(exc) from exc


@router.post("/customers/{customer_id}/prepare")
def prepare(customer_id: str, payload: PrepareIn, db: Session = Depends(get_db)):
    try:
        brief = crew.meeting.prepare(db, customer_id, use_memory=payload.use_memory)
    except KeyError as exc:
        raise _missing(exc) from exc
    db.commit()
    return public_brief(brief)


@router.get("/deals")
def list_deals(db: Session = Depends(get_db)):
    names = {row.id: row.name for row in db.query(Customer).all()}
    return [deal_public(deal, names.get(deal.customer_id, "")) for deal in db.query(Deal).order_by(Deal.amount.desc())]


@router.get("/deals/{deal_id}")
def get_deal(deal_id: str, db: Session = Depends(get_db)):
    deal = db.get(Deal, deal_id)
    if deal is None:
        raise HTTPException(status_code=404, detail="Record not found")
    customer = db.get(Customer, deal.customer_id)
    snapshots = [
        {
            "score": row.score,
            "risk_level": row.risk_level,
            "probability": row.probability,
            "reasons": row.reasons,
            "recommendations": row.recommendations,
            "created_at": row.created_at.isoformat() + "Z",
        }
        for row in db.query(HealthSnapshot).filter(HealthSnapshot.deal_id == deal.id).order_by(HealthSnapshot.created_at.desc()).limit(8)
    ]
    followups = [
        {"id": row.id, "channel": row.channel, "subject": row.subject, "body": row.body, "grounded_in": row.grounded_in, "why": row.why, "created_at": row.created_at.isoformat() + "Z"}
        for row in db.query(Followup).filter(Followup.deal_id == deal.id).order_by(Followup.created_at.desc())
    ]
    return {"deal": deal_public(deal, customer.name if customer else ""), "snapshots": snapshots, "followups": followups}


@router.post("/deals/{deal_id}/score")
def score_deal(deal_id: str, db: Session = Depends(get_db)):
    deal = db.get(Deal, deal_id)
    if deal is None:
        raise HTTPException(status_code=404, detail="Record not found")
    result = crew.risk.score_context(db, deal)
    db.commit()
    return result


@router.post("/deals/{deal_id}/followup")
def followup(deal_id: str, payload: FollowupIn, db: Session = Depends(get_db)):
    try:
        draft = crew.followup.write(db, deal_id, payload.channel)
    except KeyError as exc:
        raise _missing(exc) from exc
    db.commit()
    return draft


@router.get("/objections")
def objections(db: Session = Depends(get_db)):
    from app.models import Objection

    names = {row.id: row.name for row in db.query(Customer).all()}
    rows = [_objection_dict(row, names.get(row.customer_id, "")) for row in db.query(Objection).order_by(Objection.occurred_at.desc())]
    return {"themes": summarize_objections(rows), "recent": rows[:12]}


@router.get("/competitors")
def competitors(db: Session = Depends(get_db)):
    from app.models import CompetitorMention

    payload = []
    for row in db.query(Competitor).order_by(Competitor.name.asc()):
        mentions = db.query(CompetitorMention).filter(CompetitorMention.competitor_id == row.id).all()
        payload.append(
            {
                "id": row.id,
                "name": row.name,
                "summary": row.summary,
                "strengths": row.strengths,
                "weaknesses": row.weaknesses,
                "open": sum(1 for item in mentions if item.outcome == "open"),
                "wins": sum(1 for item in mentions if item.outcome == "win"),
                "losses": sum(1 for item in mentions if item.outcome == "loss"),
            }
        )
    return payload


@router.post("/competitors/{competitor_id}/battlecard")
def battlecard(competitor_id: str, customer_id: str | None = None, db: Session = Depends(get_db)):
    try:
        card = crew.competitor.card(db, competitor_id, customer_id)
    except KeyError as exc:
        raise _missing(exc) from exc
    db.commit()
    return card


@router.get("/coach")
def coach(db: Session = Depends(get_db)):
    review = crew.coach.review(db)
    db.commit()
    return review


@router.get("/meetings")
def meetings(db: Session = Depends(get_db)):
    from app.models import Interaction

    names = {row.id: row.name for row in db.query(Customer).all()}
    rows = db.query(Interaction).order_by(Interaction.occurred_at.desc()).all()
    def pack(row):
        return {
            "id": row.id,
            "customer_id": row.customer_id,
            "customer": names.get(row.customer_id, ""),
            "deal_id": row.deal_id,
            "title": row.title,
            "channel": row.channel,
            "outcome": row.outcome,
            "sentiment": row.sentiment,
            "occurred_at": row.occurred_at.isoformat() + "Z",
            "body": row.body,
        }
    return {
        "scheduled": [pack(row) for row in rows if row.outcome == "scheduled"],
        "recent": [pack(row) for row in rows if row.outcome != "scheduled"][:50],
        "calls": [pack(row) for row in rows if row.channel == "call"],
    }


@router.get("/chat/{conversation_id}")
def chat_history(conversation_id: str, db: Session = Depends(get_db)):
    rows = db.query(ChatMessage).filter(ChatMessage.conversation_id == conversation_id).order_by(ChatMessage.created_at.asc()).all()
    return {"conversation_id": conversation_id, "messages": [_chat_public(row) for row in rows]}


@router.get("/chat")
def chat_conversations(db: Session = Depends(get_db)):
    rows = db.query(ChatMessage).order_by(ChatMessage.created_at.desc()).all()
    conversations = {}
    for row in rows:
        item = conversations.setdefault(row.conversation_id, {"id": row.conversation_id, "customer_id": row.customer_id, "updated_at": row.created_at.isoformat() + "Z", "title": "New revenue conversation"})
        if row.role == "user":
            item["title"] = row.content[:70]
    return {"conversations": list(conversations.values())[:30]}


@router.post("/chat")
def chat(payload: ChatIn, db: Session = Depends(get_db)):
    conversation_id = payload.conversation_id or new_id("chat")
    customer = db.get(Customer, payload.customer_id) if payload.customer_id else None
    if payload.customer_id and customer is None:
        raise HTTPException(status_code=404, detail="Customer not found")

    user_row = ChatMessage(id=new_id("msg"), conversation_id=conversation_id, customer_id=customer.id if customer else None, role="user", content=payload.message.strip())
    db.add(user_row)
    db.flush()

    evidence: list[dict] = []
    if customer:
        memories, _ = crew.memory.recall(db, customer, payload.message, limit=6)
        evidence = [{"customer": customer.name, "content": item["content"], "source": item.get("context", "customer memory")} for item in memories]
        recent_calls = db.query(Interaction).filter(Interaction.customer_id == customer.id, Interaction.channel == "call").order_by(Interaction.occurred_at.desc()).limit(3).all()
        evidence.extend({"customer": customer.name, "content": f"Call: {call.title}. {call.body}", "source": "call history"} for call in recent_calls)
    else:
        for account in db.query(Customer).order_by(Customer.name.asc()).all():
            memories, _ = crew.memory.recall(db, account, payload.message, limit=2)
            evidence.extend({"customer": account.name, "content": item["content"], "source": item.get("context", "customer memory")} for item in memories[:2])
        evidence = evidence[:8]

    citations = evidence[:6]
    context = "\n".join(f"- {item['customer']} ({item['source']}): {item['content']}" for item in evidence[:8]) or "No matching customer memories or call notes are stored yet."
    answer_data = complete_json(
        "You are DealMind's revenue assistant. Answer using only the supplied account memories and call notes. Be concise and useful. If the evidence is missing, say that clearly. Return JSON with an 'answer' string.",
        f"Question: {payload.message}\nAccount context: {customer.name if customer else 'All accounts'}\nStored evidence:\n{context}",
    )
    if answer_data and isinstance(answer_data.get("answer"), str) and answer_data["answer"].strip():
        answer = answer_data["answer"].strip()
    elif evidence:
        facts = "\n".join(f"• {item['customer']}: {item['content']}" for item in citations[:4])
        answer = f"Here’s what I found in the saved customer history:\n{facts}\n\nThis response is grounded in {len(citations)} stored memory or call-history items."
    else:
        answer = "I couldn't find matching saved context yet. Choose a customer or log a meeting, email, or call to build its memory, then ask again."

    assistant_row = ChatMessage(id=new_id("msg"), conversation_id=conversation_id, customer_id=customer.id if customer else None, role="assistant", content=answer, citations=citations)
    db.add(assistant_row)
    db.commit()
    return {"conversation_id": conversation_id, "messages": [_chat_public(user_row), _chat_public(assistant_row)], "memories_used": len(citations), "customer_id": customer.id if customer else None}


def _chat_public(row: ChatMessage) -> dict:
    return {"id": row.id, "role": row.role, "content": row.content, "citations": row.citations or [], "customer_id": row.customer_id, "created_at": row.created_at.isoformat() + "Z"}


@router.get("/agents")
def agents(db: Session = Depends(get_db)):
    runs = [
        {
            "id": row.id,
            "agent": row.agent,
            "summary": row.summary,
            "customer_id": row.customer_id,
            "deal_id": row.deal_id,
            "memories_used": row.memories_used,
            "used_hindsight": bool(row.used_hindsight),
            "created_at": row.created_at.isoformat() + "Z",
        }
        for row in db.query(AgentRun).order_by(AgentRun.created_at.desc()).limit(40)
    ]
    return {"agents": AGENTS, "runs": runs}


@router.get("/lab")
def lab(db: Session = Depends(get_db)):
    return crew.lab_snapshot(db)


@router.post("/lab/step")
def lab_step(db: Session = Depends(get_db)):
    return crew.lab_step(db)


@router.post("/lab/reset")
def lab_reset(db: Session = Depends(get_db)):
    return crew.lab_reset(db)
