"""Six agents over one memory bank.

Memory, Meeting, Risk, Follow-up, Competitor, and Revenue Coach share the
same retained facts. Meeting prep can be run with the bank closed to show
what the team would have forgotten.
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy.orm import Session

from app.demo_script import DEMO_CUSTOMER_ID, DEMO_DEAL_ID, DEMO_SCRIPT
from app.models import (
    AgentRun,
    Commitment,
    Competitor,
    CompetitorMention,
    Customer,
    Deal,
    Followup,
    HealthSnapshot,
    Insight,
    Interaction,
    LabStep,
    Memory,
    Objection,
    Stakeholder,
)
from app.services import intelligence as intel
from app.services.memory_layer import (
    configure_bank,
    cosine,
    embed,
    entities_in,
    extract_facts,
    lexical,
    ping_dependencies,
    recall_remote,
    reflect_remote,
    retain_remote,
    sentiment_of,
    upsert_qdrant,
)

AGENTS = [
    {
        "id": "memory",
        "name": "Memory Agent",
        "mission": "Retains every interaction in a customer bank and recalls the facts later agents are allowed to use.",
        "operations": ["retain", "recall", "reflect"],
    },
    {
        "id": "meeting",
        "name": "Meeting Agent",
        "mission": "Builds the pre-meeting brief from memory: history, open promises, concerns, stakeholders, and the next ask.",
        "operations": ["recall", "reflect"],
    },
    {
        "id": "risk",
        "name": "Risk Agent",
        "mission": "Scores deal health from silence, cancellations, objections, slipped promises, and competitor pressure.",
        "operations": ["recall"],
    },
    {
        "id": "followup",
        "name": "Follow-up Agent",
        "mission": "Writes email, LinkedIn, and WhatsApp in the customer's recorded voice and deal state.",
        "operations": ["recall"],
    },
    {
        "id": "competitor",
        "name": "Competitor Agent",
        "mission": "Turns competitor mentions into a battle card grounded in wins, losses, and this account.",
        "operations": ["recall"],
    },
    {
        "id": "coach",
        "name": "Revenue Coach Agent",
        "mission": "Reads the closed-deal bank and tells each rep which pattern to repeat or retire.",
        "operations": ["recall", "reflect"],
    },
]


def new_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:10]}"


def iso(value: datetime | None) -> str | None:
    if value is None:
        return None
    return value.isoformat() + "Z"


def parse_dt(value: str | datetime | None) -> datetime:
    if value is None:
        return datetime.utcnow()
    if isinstance(value, datetime):
        return value.replace(tzinfo=None)
    return datetime.fromisoformat(str(value).replace("Z", "")).replace(tzinfo=None)


def _log(db, agent, summary, payload, output, *, customer_id=None, deal_id=None, memories_used=0, used_hindsight=False) -> str:
    run = AgentRun(
        id=new_id("run"),
        agent=agent,
        customer_id=customer_id,
        deal_id=deal_id,
        summary=summary,
        payload=payload,
        output=output,
        memories_used=memories_used,
        used_hindsight=1 if used_hindsight else 0,
    )
    db.add(run)
    return run.id


def _memory_dict(row: Memory, source: str = "local") -> dict:
    return {
        "id": row.id,
        "content": row.content,
        "memory_type": row.memory_type,
        "context": row.context,
        "source": "hindsight" if row.hindsight_id else source,
        "salience": row.salience,
        "created_at": iso(row.created_at),
    }


def _interaction_dict(row: Interaction) -> dict:
    return {
        "id": row.id,
        "channel": row.channel,
        "direction": row.direction,
        "title": row.title,
        "body": row.body,
        "occurred_at": iso(row.occurred_at),
        "sentiment": row.sentiment,
        "outcome": row.outcome,
        "participants": row.participants or [],
    }


def _stakeholder_dict(row: Stakeholder) -> dict:
    return {
        "id": row.id,
        "name": row.name,
        "title": row.title,
        "role": row.role,
        "influence": row.influence,
        "sentiment": row.sentiment,
        "communication_style": row.communication_style,
        "notes": row.notes,
    }


def _commitment_dict(row: Commitment, now: datetime) -> dict:
    status = row.status
    if status == "open" and row.due_date and row.due_date < now:
        status = "slipped"
        row.status = "slipped"
    return {"id": row.id, "owner": row.owner, "text": row.text, "due_date": iso(row.due_date), "status": status, "overdue": status == "slipped"}


def _objection_dict(row: Objection, customer_name: str = "") -> dict:
    return {
        "id": row.id,
        "customer_id": row.customer_id,
        "deal_id": row.deal_id,
        "customer_name": customer_name,
        "theme": row.theme,
        "statement": row.statement,
        "status": row.status,
        "outcome": row.outcome,
        "response_used": row.response_used,
        "occurred_at": iso(row.occurred_at),
    }


def public_brief(brief: dict) -> dict:
    data = dict(brief)
    data.pop("bank_text", None)
    return data


class MemoryAgent:
    name = "memory"

    def recall(self, db: Session, customer: Customer, query: str, limit: int = 8) -> tuple[list[dict], bool]:
        rows = db.query(Memory).filter(Memory.customer_id == customer.id).all()
        vector = embed(query)
        ranked = []
        for row in rows:
            vec = row.embedding or embed(row.content)
            score = 0.62 * cosine(vector, vec) + 0.38 * lexical(query, row.content)
            if row.memory_type == "observation":
                score += 0.05
            ranked.append((score, row.created_at, row))
        ranked.sort(key=lambda item: (item[0], item[1]), reverse=True)
        chosen = [row for score, _, row in ranked[:limit] if score > 0.02]
        recent = sorted(rows, key=lambda row: row.created_at, reverse=True)[:limit]
        seen = {row.id for row in chosen}
        for row in recent:
            if row.id not in seen:
                chosen.append(row)
        local = [_memory_dict(row) for row in chosen[:limit]]
        remote = recall_remote(customer.bank_id, query)
        seen_text = {item["content"].strip() for item in local}
        used_hindsight = False
        for item in remote:
            text = item["content"].strip()
            if text in seen_text:
                used_hindsight = True
                continue
            local.append(item)
            seen_text.add(text)
            used_hindsight = True
        return local, used_hindsight

    def retain_items(self, db: Session, customer: Customer, interaction: Interaction | None, items: list[dict]) -> list[Memory]:
        created = []
        remote_items = []
        for item in items:
            content = item["content"].strip()
            if not content:
                continue
            memory = Memory(
                id=new_id("mem"),
                customer_id=customer.id,
                bank_id=customer.bank_id,
                content=content,
                memory_type=item.get("memory_type") or "world",
                context=item.get("context") or "interaction",
                source_interaction_id=interaction.id if interaction else None,
                entities=entities_in(content),
                embedding=embed(content),
                salience=item.get("salience") or 1,
                created_at=interaction.occurred_at if interaction else datetime.utcnow(),
            )
            db.add(memory)
            created.append(memory)
            remote_items.append(
                {
                    "content": content,
                    "context": memory.context,
                    "timestamp": iso(memory.created_at),
                    "metadata": {"customer_id": customer.id, "memory_type": memory.memory_type},
                }
            )
        db.flush()
        for memory in created:
            upsert_qdrant(memory.id, memory.embedding or [], customer.id)
        if retain_remote(customer.bank_id, remote_items):
            for memory in created:
                memory.hindsight_id = customer.bank_id
        return created


class MeetingAgent:
    name = "meeting"

    def __init__(self, memory: MemoryAgent):
        self.memory = memory

    def prepare(self, db: Session, customer_id: str, use_memory: bool = True) -> dict:
        customer = db.get(Customer, customer_id)
        if customer is None:
            raise KeyError(customer_id)
        deal = db.query(Deal).filter(Deal.customer_id == customer.id).order_by(Deal.created_at.desc()).first()
        now = datetime.utcnow()
        interactions = [
            _interaction_dict(row)
            for row in db.query(Interaction).filter(Interaction.customer_id == customer.id).order_by(Interaction.occurred_at.asc())
        ]
        stakeholders = [_stakeholder_dict(row) for row in db.query(Stakeholder).filter(Stakeholder.customer_id == customer.id)]
        commitments = [_commitment_dict(row, now) for row in db.query(Commitment).filter(Commitment.customer_id == customer.id)]
        names = {row.id: row.name for row in db.query(Customer).all()}
        objections = [_objection_dict(row, names.get(row.customer_id, "")) for row in db.query(Objection).filter(Objection.customer_id == customer.id)]
        portfolio = [_objection_dict(row, names.get(row.customer_id, "")) for row in db.query(Objection).all()]
        query = f"{customer.name} preferences objections budget competitor commitments communication style"
        memories, used_hindsight = self.memory.recall(db, customer, query, limit=12) if use_memory else ([], False)
        if not use_memory:
            interactions = interactions[-1:]
            stakeholders, commitments, objections, portfolio = [], [], [], []
        narrative = ""
        if use_memory:
            narrative = reflect_remote(
                customer.bank_id,
                "What should the seller remember before the next meeting, and what should they avoid repeating?",
                "\n".join(item["content"] for item in memories[:8]),
            )
            used_hindsight = used_hindsight or bool(narrative)
        brief = intel.compose_brief(
            customer={"id": customer.id, "name": customer.name},
            deal={"id": deal.id, "name": deal.name, "stage": deal.stage, "amount": deal.amount} if deal else None,
            memories=memories if use_memory else [],
            interactions=interactions,
            commitments=commitments,
            objections=objections,
            stakeholders=stakeholders,
            portfolio_objections=portfolio,
            use_memory=use_memory,
            hindsight_narrative=narrative,
        )
        if use_memory:
            all_memories = [_memory_dict(row) for row in db.query(Memory).filter(Memory.customer_id == customer.id)]
            brief["bank_text"] = "\n".join(item["content"] for item in all_memories)
        _log(
            db,
            self.name,
            f"Prepared {'memory' if use_memory else 'no-memory'} brief for {customer.name}",
            {"use_memory": use_memory},
            {"summary": brief["summary"], "talking_points": brief["talking_points"]},
            customer_id=customer.id,
            deal_id=deal.id if deal else None,
            memories_used=len(memories),
            used_hindsight=used_hindsight,
        )
        return brief


class RiskAgent:
    name = "risk"

    def score_context(self, db: Session, deal: Deal) -> dict:
        now = datetime.utcnow()
        customer = db.get(Customer, deal.customer_id)
        interactions = [
            _interaction_dict(row)
            for row in db.query(Interaction).filter(Interaction.customer_id == deal.customer_id).order_by(Interaction.occurred_at.asc())
        ]
        objections = [_objection_dict(row) for row in db.query(Objection).filter(Objection.deal_id == deal.id)]
        commitments = [_commitment_dict(row, now) for row in db.query(Commitment).filter(Commitment.deal_id == deal.id)]
        stakeholders = [_stakeholder_dict(row) for row in db.query(Stakeholder).filter(Stakeholder.customer_id == deal.customer_id)]
        competitor_names = {row.id: row.name for row in db.query(Competitor).all()}
        mentions = [
            {
                "outcome": row.outcome,
                "context": row.context,
                "competitor_name": competitor_names.get(row.competitor_id, "Competitor"),
            }
            for row in db.query(CompetitorMention).filter(CompetitorMention.deal_id == deal.id)
        ]
        memories = [_memory_dict(row) for row in db.query(Memory).filter(Memory.customer_id == deal.customer_id)]
        result = intel.score_deal(
            deal={"id": deal.id, "stage": deal.stage, "has_economic_buyer": any(person["role"] == "economic_buyer" for person in stakeholders)},
            interactions=interactions,
            objections=objections,
            commitments=commitments,
            stakeholders=stakeholders,
            mentions=mentions,
            memories=memories,
            now=now,
        )
        deal.health_score = result["score"]
        deal.risk_level = result["risk_level"]
        deal.probability = result["probability"]
        deal.last_scored_at = now
        db.add(
            HealthSnapshot(
                id=new_id("snap"),
                deal_id=deal.id,
                score=result["score"],
                risk_level=result["risk_level"],
                probability=result["probability"],
                reasons=result["reasons"],
                recommendations=result["recommendations"],
            )
        )
        _log(
            db,
            self.name,
            f"{customer.name if customer else deal.name} health {result['score']} ({result['risk_level']})",
            {"deal_id": deal.id},
            result,
            customer_id=deal.customer_id,
            deal_id=deal.id,
            memories_used=len(memories),
        )
        return result


class FollowupAgent:
    name = "followup"

    def __init__(self, memory: MemoryAgent):
        self.memory = memory

    def write(self, db: Session, deal_id: str, channel: str) -> dict:
        deal = db.get(Deal, deal_id)
        if deal is None:
            raise KeyError(deal_id)
        customer = db.get(Customer, deal.customer_id)
        now = datetime.utcnow()
        memories, used_hindsight = self.memory.recall(db, customer, f"{customer.name} preferences objections commitments tone budget", limit=8)
        stakeholders = [_stakeholder_dict(row) for row in db.query(Stakeholder).filter(Stakeholder.customer_id == customer.id)]
        commitments = [_commitment_dict(row, now) for row in db.query(Commitment).filter(Commitment.deal_id == deal.id)]
        latest = db.query(HealthSnapshot).filter(HealthSnapshot.deal_id == deal.id).order_by(HealthSnapshot.created_at.desc()).first()
        score = {
            "risk_level": latest.risk_level if latest else deal.risk_level,
            "probability": deal.probability,
            "recommendations": (latest.recommendations if latest else []) or [],
        }
        draft = intel.write_followup(
            channel=channel,
            customer={"id": customer.id, "name": customer.name},
            deal={"id": deal.id, "name": deal.name, "stage": deal.stage, "amount": deal.amount},
            owner=deal.owner,
            memories=memories,
            stakeholders=stakeholders,
            commitments=commitments,
            score=score,
        )
        row = Followup(
            id=new_id("fu"),
            deal_id=deal.id,
            customer_id=customer.id,
            channel=channel,
            subject=draft["subject"],
            body=draft["body"],
            grounded_in=draft["grounded_in"],
            why=draft["why"],
        )
        db.add(row)
        _log(
            db,
            self.name,
            f"{channel} follow-up for {customer.name}",
            {"channel": channel},
            {"subject": draft["subject"], "why": draft["why"]},
            customer_id=customer.id,
            deal_id=deal.id,
            memories_used=len(memories),
            used_hindsight=used_hindsight,
        )
        db.flush()
        return {
            "id": row.id,
            "channel": row.channel,
            "subject": row.subject,
            "body": row.body,
            "grounded_in": row.grounded_in,
            "why": row.why,
            "created_at": iso(row.created_at),
        }


class CompetitorAgent:
    name = "competitor"

    def card(self, db: Session, competitor_id: str, customer_id: str | None = None) -> dict:
        competitor = db.get(Competitor, competitor_id)
        if competitor is None:
            raise KeyError(competitor_id)
        names = {row.id: row.name for row in db.query(Customer).all()}
        query = db.query(CompetitorMention).filter(CompetitorMention.competitor_id == competitor.id)
        if customer_id:
            query = query.filter(CompetitorMention.customer_id == customer_id)
        mentions = [
            {"customer_name": names.get(row.customer_id, ""), "context": row.context, "outcome": row.outcome}
            for row in query.order_by(CompetitorMention.occurred_at.desc())
        ]
        card = intel.battlecard(
            competitor={
                "id": competitor.id,
                "name": competitor.name,
                "summary": competitor.summary,
                "strengths": competitor.strengths,
                "weaknesses": competitor.weaknesses,
                "differentiators": competitor.differentiators,
                "do_not_say": competitor.do_not_say,
            },
            mentions=mentions,
            account_name=names.get(customer_id) if customer_id else None,
        )
        _log(db, self.name, f"Battle card for {competitor.name}", {"customer_id": customer_id}, {"record": card["record"]}, customer_id=customer_id, memories_used=len(mentions))
        return card


class CoachAgent:
    name = "coach"

    def review(self, db: Session) -> dict:
        payload = []
        for deal in db.query(Deal).all():
            customer = db.get(Customer, deal.customer_id)
            memories = db.query(Memory).filter(Memory.customer_id == deal.customer_id).all()
            objections = db.query(Objection).filter(Objection.deal_id == deal.id).all()
            stakeholders = db.query(Stakeholder).filter(Stakeholder.customer_id == deal.customer_id).all()
            payload.append(
                {
                    "stage": deal.stage,
                    "owner": deal.owner,
                    "amount": deal.amount,
                    "risk_level": deal.risk_level,
                    "customer_name": customer.name if customer else deal.name,
                    "has_economic_buyer": any(row.role == "economic_buyer" for row in stakeholders),
                    "memory_blob": " ".join(row.content.lower() for row in memories),
                    "failed_themes": [row.theme for row in objections if row.outcome == "failed"],
                }
            )
        review = intel.coach_review(payload)
        narrative = reflect_remote(
            "dealmind-portfolio",
            "Why are deals won and lost, and what should each seller change next?",
            "\n".join(review["win_reasons"] + review["loss_reasons"]),
        )
        review["narrative"] = narrative or " ".join(review["win_reasons"][:2] + review["loss_reasons"][:2])
        db.query(Insight).filter(Insight.scope == "portfolio").delete()
        for detail, kind in [(item, "win") for item in review["win_reasons"]] + [(item, "loss") for item in review["loss_reasons"]]:
            db.add(Insight(id=new_id("ins"), scope="portfolio", title=detail[:240], detail=detail, kind=kind))
        _log(db, self.name, "Portfolio coaching review", {}, {"wins": review["win_reasons"][:2]}, memories_used=len(payload), used_hindsight=bool(narrative))
        return review


class Crew:
    def __init__(self):
        self.memory = MemoryAgent()
        self.meeting = MeetingAgent(self.memory)
        self.risk = RiskAgent()
        self.followup = FollowupAgent(self.memory)
        self.competitor = CompetitorAgent()
        self.coach = CoachAgent()

    def ingest(
        self,
        db: Session,
        customer: Customer,
        *,
        title: str,
        body: str,
        channel: str = "meeting",
        direction: str = "outbound",
        outcome: str = "held",
        occurred_at: datetime | None = None,
        deal: Deal | None = None,
        stakeholders: list[dict] | None = None,
        commitments: list[dict] | None = None,
        objections: list[dict] | None = None,
        mentions: list[dict] | None = None,
        detect_objections: bool = False,
    ) -> Interaction:
        when = occurred_at or datetime.utcnow()
        interaction = Interaction(
            id=new_id("int"),
            customer_id=customer.id,
            deal_id=deal.id if deal else None,
            channel=channel,
            direction=direction,
            title=title,
            body=body,
            occurred_at=when,
            sentiment=sentiment_of(body, outcome),
            outcome=outcome,
            participants=[item["name"] for item in (stakeholders or [])],
        )
        db.add(interaction)
        db.flush()
        for item in stakeholders or []:
            self._upsert_stakeholder(db, customer.id, item)
        for item in commitments or []:
            db.add(
                Commitment(
                    id=new_id("cmt"),
                    customer_id=customer.id,
                    deal_id=deal.id if deal else None,
                    owner=item.get("owner") or "us",
                    text=item["text"],
                    due_date=parse_dt(item["due"]) if item.get("due") else None,
                    status=item.get("status") or "open",
                    created_at=when,
                )
            )
        objection_rows = list(objections or [])
        if detect_objections and not objection_rows:
            objection_rows = detect_objection_rows(body)
        for item in objection_rows:
            db.add(
                Objection(
                    id=new_id("obj"),
                    customer_id=customer.id,
                    deal_id=deal.id if deal else None,
                    theme=item["theme"],
                    statement=item["statement"],
                    status="resolved" if item.get("outcome") == "worked" else "open",
                    outcome=item.get("outcome") or "pending",
                    response_used=item.get("response_used") or "",
                    occurred_at=when,
                )
            )
        if mentions:
            for item in mentions:
                competitor = db.query(Competitor).filter(Competitor.name == item["competitor"]).first()
                if competitor is None:
                    continue
                db.add(
                    CompetitorMention(
                        id=new_id("men"),
                        competitor_id=competitor.id,
                        customer_id=customer.id,
                        deal_id=deal.id if deal else None,
                        context=item.get("context") or body[:280],
                        outcome=item.get("outcome") or "open",
                        occurred_at=when,
                    )
                )
        else:
            self._detect_mentions(db, customer, deal, body, when)
        items = [{"content": body, "memory_type": "experience", "context": channel, "salience": 3}]
        items.extend({"content": fact, "memory_type": "world", "context": "extracted_fact", "salience": 2} for fact in extract_facts(body))
        self.memory.retain_items(db, customer, interaction, items)
        self._observe(db, customer, interaction)
        _log(db, "memory", f"Retained {title}", {"channel": channel, "outcome": outcome}, {"facts": len(items)}, customer_id=customer.id, deal_id=deal.id if deal else None, memories_used=len(items))
        return interaction

    def _upsert_stakeholder(self, db: Session, customer_id: str, item: dict) -> None:
        row = db.query(Stakeholder).filter(Stakeholder.customer_id == customer_id, Stakeholder.name == item["name"]).first()
        if row is None:
            db.add(
                Stakeholder(
                    id=new_id("stk"),
                    customer_id=customer_id,
                    name=item["name"],
                    title=item.get("title") or "",
                    role=item.get("role") or "influencer",
                    influence=item.get("influence") or 3,
                    sentiment=item.get("sentiment") or "neutral",
                    communication_style=item.get("communication_style") or "",
                    notes=item.get("notes") or "",
                )
            )
            return
        for field in ("title", "role", "influence", "sentiment", "communication_style", "notes"):
            if item.get(field):
                setattr(row, field, item[field])

    def _detect_mentions(self, db, customer, deal, body, when) -> None:
        low = body.lower()
        for competitor in db.query(Competitor).all():
            if competitor.name.lower() in low:
                db.add(
                    CompetitorMention(
                        id=new_id("men"),
                        competitor_id=competitor.id,
                        customer_id=customer.id,
                        deal_id=deal.id if deal else None,
                        context=body[:280],
                        outcome="open",
                        occurred_at=when,
                    )
                )

    def _observe(self, db, customer: Customer, interaction: Interaction) -> None:
        memories = db.query(Memory).filter(Memory.customer_id == customer.id).all()
        blob = " ".join(row.content.lower() for row in memories)
        stakeholders = db.query(Stakeholder).filter(Stakeholder.customer_id == customer.id).all()
        champion = next((row.name for row in stakeholders if row.role == "champion"), "the champion")
        ideas = []
        if "short email" in blob or "slide deck" in blob:
            ideas.append(("Communication style is on file", f"{customer.name} wants a short written recap. Slide decks have already slowed the champion down."))
        if "pilot" in blob and ("cancel" in blob or interaction.outcome == "cancelled"):
            ideas.append(("Pilot path is alive, calendar is not", f"A pilot is in memory for {customer.name}, then the calendar broke. Re-open the pilot through {champion}."))
        if "discount" in blob or "nimbus" in blob or "lattice" in blob:
            ideas.append(("Competitor pressure is on the record", f"A competitor is active at {customer.name}. Lead with the gap they already lived, not a discount."))
        existing = {row.title for row in db.query(Insight).filter(Insight.customer_id == customer.id)}
        fresh = []
        for title, detail in ideas:
            if title in existing:
                continue
            db.add(Insight(id=new_id("ins"), scope="customer", customer_id=customer.id, title=title, detail=detail, kind="observation", created_at=interaction.occurred_at))
            fresh.append({"content": detail, "memory_type": "observation", "context": "learned", "salience": 4})
        if fresh:
            self.memory.retain_items(db, customer, interaction, fresh)

    def dossier(self, db: Session, customer_id: str) -> dict:
        customer = db.get(Customer, customer_id)
        if customer is None:
            raise KeyError(customer_id)
        deal = db.query(Deal).filter(Deal.customer_id == customer.id).order_by(Deal.created_at.desc()).first()
        now = datetime.utcnow()
        stakeholders = [_stakeholder_dict(row) for row in db.query(Stakeholder).filter(Stakeholder.customer_id == customer.id)]
        interactions = [_interaction_dict(row) for row in db.query(Interaction).filter(Interaction.customer_id == customer.id).order_by(Interaction.occurred_at.asc())]
        memories = [_memory_dict(row) for row in db.query(Memory).filter(Memory.customer_id == customer.id).order_by(Memory.created_at.asc())]
        commitments = [_commitment_dict(row, now) for row in db.query(Commitment).filter(Commitment.customer_id == customer.id)]
        objections = [_objection_dict(row, customer.name) for row in db.query(Objection).filter(Objection.customer_id == customer.id)]
        insights = [
            {"id": row.id, "title": row.title, "detail": row.detail, "kind": row.kind, "created_at": iso(row.created_at)}
            for row in db.query(Insight).filter(Insight.customer_id == customer.id).order_by(Insight.created_at.asc())
        ]
        comp_names = {row.id: row.name for row in db.query(Competitor).all()}
        mentions = [
            {"competitor": comp_names.get(row.competitor_id, ""), "context": row.context, "outcome": row.outcome, "occurred_at": iso(row.occurred_at)}
            for row in db.query(CompetitorMention).filter(CompetitorMention.customer_id == customer.id)
        ]
        score = None
        if deal:
            latest = db.query(HealthSnapshot).filter(HealthSnapshot.deal_id == deal.id).order_by(HealthSnapshot.created_at.desc()).first()
            score = {
                "score": deal.health_score,
                "risk_level": deal.risk_level,
                "probability": deal.probability,
                "reasons": latest.reasons if latest else [],
                "recommendations": latest.recommendations if latest else [],
            }
        twin = intel.build_twin(
            customer={"id": customer.id, "name": customer.name},
            deal={"id": deal.id, "stage": deal.stage, "amount": deal.amount} if deal else None,
            score=score or {"probability": 30, "recommendations": []},
            memories=memories,
            stakeholders=stakeholders,
            objections=objections,
        )
        return {
            "customer": customer_public(customer, deal, len(memories)),
            "deal": deal_public(deal, customer.name) if deal else None,
            "stakeholders": stakeholders,
            "interactions": interactions,
            "memories": memories,
            "commitments": commitments,
            "objections": objections,
            "insights": insights,
            "mentions": mentions,
            "twin": twin,
            "score": score,
        }

    def create_customer(self, db: Session, payload: dict) -> dict:
        customer = Customer(
            id=new_id("cust"),
            name=payload["name"].strip(),
            domain=payload.get("domain") or "",
            industry=payload.get("industry") or "",
            segment=payload.get("segment") or "Mid-market",
            owner=payload.get("owner") or "Maya Chen",
            bank_id="",
            summary=payload.get("summary") or "",
        )
        customer.bank_id = f"dealmind-{customer.id}"
        db.add(customer)
        deal = Deal(
            id=new_id("deal"),
            customer_id=customer.id,
            name=payload.get("deal_name") or f"{customer.name} evaluation",
            amount=int(payload.get("amount") or 100000),
            stage=payload.get("stage") or "discovery",
            owner=customer.owner,
            close_date=parse_dt(payload["close_date"]) if payload.get("close_date") else None,
        )
        db.add(deal)
        db.flush()
        configure_bank(customer.bank_id, f"DealMind · {customer.name}")
        opening = payload.get("summary") or f"{customer.name} entered the pipeline in {deal.stage}. No interaction memory yet."
        self.ingest(db, customer, title="Account opened", body=opening, channel="crm", outcome="held", deal=deal)
        self.risk.score_context(db, deal)
        db.commit()
        return self.dossier(db, customer.id)

    def add_interaction(self, db: Session, customer_id: str, payload: dict) -> dict:
        customer = db.get(Customer, customer_id)
        if customer is None:
            raise KeyError(customer_id)
        deal = db.get(Deal, payload["deal_id"]) if payload.get("deal_id") else None
        if deal is None:
            deal = db.query(Deal).filter(Deal.customer_id == customer.id).order_by(Deal.created_at.desc()).first()
        self.ingest(
            db,
            customer,
            title=payload["title"],
            body=payload["body"],
            channel=payload.get("channel") or "meeting",
            direction=payload.get("direction") or "outbound",
            outcome=payload.get("outcome") or "held",
            occurred_at=parse_dt(payload.get("occurred_at")),
            deal=deal,
            detect_objections=True,
        )
        if deal:
            self.risk.score_context(db, deal)
        db.commit()
        return self.dossier(db, customer.id)

    def lab_snapshot(self, db: Session) -> dict:
        steps = db.query(LabStep).order_by(LabStep.step_index.asc()).all()
        return {
            "customer_id": DEMO_CUSTOMER_ID,
            "deal_id": DEMO_DEAL_ID,
            "script": [{"index": index + 1, "title": step["title"], "stage": step["stage"]} for index, step in enumerate(DEMO_SCRIPT)],
            "completed": len(steps),
            "total": len(DEMO_SCRIPT),
            "steps": [lab_public(row) for row in steps],
        }

    def lab_reset(self, db: Session) -> dict:
        for model, column in (
            (Memory, Memory.customer_id),
            (Insight, Insight.customer_id),
            (Interaction, Interaction.customer_id),
            (Commitment, Commitment.customer_id),
            (Objection, Objection.customer_id),
            (CompetitorMention, CompetitorMention.customer_id),
            (Stakeholder, Stakeholder.customer_id),
            (Followup, Followup.customer_id),
            (AgentRun, AgentRun.customer_id),
        ):
            db.query(model).filter(column == DEMO_CUSTOMER_ID).delete(synchronize_session=False)
        for deal in db.query(Deal).filter(Deal.customer_id == DEMO_CUSTOMER_ID):
            db.query(HealthSnapshot).filter(HealthSnapshot.deal_id == deal.id).delete(synchronize_session=False)
        db.query(Deal).filter(Deal.customer_id == DEMO_CUSTOMER_ID).delete(synchronize_session=False)
        customer = db.get(Customer, DEMO_CUSTOMER_ID)
        if customer:
            db.delete(customer)
        db.query(LabStep).delete(synchronize_session=False)
        db.commit()
        return self.lab_snapshot(db)

    def lab_step(self, db: Session) -> dict:
        done = db.query(LabStep).count()
        if done >= len(DEMO_SCRIPT):
            snapshot = self.lab_snapshot(db)
            snapshot["complete"] = True
            return snapshot
        step = DEMO_SCRIPT[done]
        customer = db.get(Customer, DEMO_CUSTOMER_ID)
        if customer is None:
            customer = Customer(
                id=DEMO_CUSTOMER_ID,
                name="Sable Robotics",
                domain="sablerobotics.com",
                industry="Robotics",
                segment="Mid-market",
                owner="Maya Chen",
                bank_id=f"dealmind-{DEMO_CUSTOMER_ID}",
                summary="Guided memory lab. Each meeting is retained before the next brief is written.",
            )
            db.add(customer)
            db.add(Deal(id=DEMO_DEAL_ID, customer_id=customer.id, name="Plant forecast pilot", amount=280000, stage=step["stage"], owner="Maya Chen", close_date=datetime(2027, 2, 28)))
            db.flush()
            configure_bank(customer.bank_id, "DealMind · Sable Robotics")
        deal = db.get(Deal, DEMO_DEAL_ID)
        deal.stage = step["stage"]
        self.ingest(
            db,
            customer,
            title=step["title"],
            body=step["body"],
            channel=step["channel"],
            direction=step["direction"],
            outcome=step["outcome"],
            occurred_at=parse_dt(step["occurred_at"]),
            deal=deal,
            stakeholders=step["stakeholders"],
            commitments=step["commitments"],
            objections=step["objections"],
            mentions=step["mentions"],
        )
        with_brief = self.meeting.prepare(db, customer.id, use_memory=True)
        without_brief = self.meeting.prepare(db, customer.id, use_memory=False)
        prior = [anchor for earlier in DEMO_SCRIPT[:done] for anchor in earlier["anchors"]]
        cover_with, recovered, _ = intel.coverage_against(intel.brief_blob(with_brief) + "\n" + with_brief.get("bank_text", ""), prior)
        cover_without, _, forgotten = intel.coverage_against(intel.brief_blob(without_brief) + "\n" + without_brief.get("bank_text", ""), prior)
        health_with = counterfactual_health(db, deal, True)
        health_without = counterfactual_health(db, deal, False)
        self.risk.score_context(db, deal)
        row = LabStep(
            id=new_id("lab"),
            step_index=done + 1,
            title=step["title"],
            coverage_with=round(cover_with, 3),
            coverage_without=round(cover_without, 3),
            health_with=health_with["score"],
            health_without=health_without["score"],
            forgotten=forgotten,
            recovered=recovered,
            brief_with=public_brief(with_brief),
            brief_without=public_brief(without_brief),
        )
        db.add(row)
        db.commit()
        snapshot = self.lab_snapshot(db)
        snapshot["complete"] = False
        snapshot["latest"] = lab_public(row)
        return snapshot


def counterfactual_health(db: Session, deal: Deal, use_memory: bool) -> dict:
    now = datetime.utcnow()
    interactions = [_interaction_dict(row) for row in db.query(Interaction).filter(Interaction.deal_id == deal.id).order_by(Interaction.occurred_at.asc())]
    if use_memory:
        objections = [_objection_dict(row) for row in db.query(Objection).filter(Objection.deal_id == deal.id)]
        commitments = [_commitment_dict(row, now) for row in db.query(Commitment).filter(Commitment.deal_id == deal.id)]
        stakeholders = [_stakeholder_dict(row) for row in db.query(Stakeholder).filter(Stakeholder.customer_id == deal.customer_id)]
        names = {row.id: row.name for row in db.query(Competitor).all()}
        mentions = [{"outcome": row.outcome, "competitor_name": names.get(row.competitor_id, "Competitor"), "context": row.context} for row in db.query(CompetitorMention).filter(CompetitorMention.deal_id == deal.id)]
        memories = [_memory_dict(row) for row in db.query(Memory).filter(Memory.customer_id == deal.customer_id)]
    else:
        interactions = interactions[-1:]
        objections, commitments, stakeholders, mentions, memories = [], [], [], [], []
    return intel.score_deal(
        deal={"id": deal.id, "stage": deal.stage, "has_economic_buyer": any(person["role"] == "economic_buyer" for person in stakeholders)},
        interactions=interactions,
        objections=objections,
        commitments=commitments,
        stakeholders=stakeholders,
        mentions=mentions,
        memories=memories,
        now=now,
    )


def detect_objection_rows(text: str) -> list[dict]:
    low = text.lower()
    if not any(token in low for token in ("concern", "will not", "won't", "worried", "objection", "blocker", "already have", "too expensive")):
        return []
    themes = [
        ("implementation_time", ("onboarding", "implementation", "rollout")),
        ("price", ("price", "expensive", "payback", "discount", "budget")),
        ("incumbent", ("salesforce", "already have", "incumbent")),
        ("security", ("security", "soc2", "sso")),
        ("integration", ("integration", "slack", "roadmap")),
        ("timing", ("cancel", "next quarter", "slipped", "board")),
    ]
    found = []
    for theme, keys in themes:
        if any(key in low for key in keys):
            found.append({"theme": theme, "statement": text.strip()[:240], "outcome": "pending", "response_used": ""})
    return found[:3]


def customer_public(customer: Customer, deal: Deal | None, memory_count: int) -> dict:
    return {
        "id": customer.id,
        "name": customer.name,
        "domain": customer.domain,
        "industry": customer.industry,
        "segment": customer.segment,
        "owner": customer.owner,
        "bank_id": customer.bank_id,
        "summary": customer.summary,
        "memory_count": memory_count,
        "created_at": iso(customer.created_at),
        "deal_id": deal.id if deal else None,
        "stage": deal.stage if deal else None,
        "amount": deal.amount if deal else 0,
        "health_score": deal.health_score if deal else None,
        "risk_level": deal.risk_level if deal else None,
        "probability": deal.probability if deal else None,
    }


def deal_public(deal: Deal, customer_name: str) -> dict:
    return {
        "id": deal.id,
        "customer_id": deal.customer_id,
        "customer_name": customer_name,
        "name": deal.name,
        "amount": deal.amount,
        "stage": deal.stage,
        "owner": deal.owner,
        "close_date": iso(deal.close_date),
        "closed_at": iso(deal.closed_at),
        "health_score": deal.health_score,
        "risk_level": deal.risk_level,
        "probability": deal.probability,
        "created_at": iso(deal.created_at),
    }


def lab_public(row: LabStep) -> dict:
    return {
        "step_index": row.step_index,
        "title": row.title,
        "coverage_with": row.coverage_with,
        "coverage_without": row.coverage_without,
        "health_with": row.health_with,
        "health_without": row.health_without,
        "forgotten": row.forgotten or [],
        "recovered": row.recovered or [],
        "brief_with": row.brief_with or {},
        "brief_without": row.brief_without or {},
        "advantage": round((row.coverage_with or 0) - (row.coverage_without or 0), 3),
    }


def system_status(db: Session) -> dict:
    runtime = ping_dependencies()
    return {
        "product": "DealMind AI",
        "workspace": "Northstar",
        "memory": runtime,
        "counts": {
            "customers": db.query(Customer).count(),
            "deals": db.query(Deal).count(),
            "memories": db.query(Memory).count(),
            "interactions": db.query(Interaction).count(),
        },
    }


def analytics(db: Session) -> dict:
    deals = db.query(Deal).all()
    customers = {row.id: row.name for row in db.query(Customer).all()}
    open_deals = [deal for deal in deals if deal.stage not in ("closed_won", "closed_lost")]
    won = [deal for deal in deals if deal.stage == "closed_won"]
    lost = [deal for deal in deals if deal.stage == "closed_lost"]
    closed = len(won) + len(lost)
    stages = ["discovery", "evaluation", "proposal", "negotiation", "closed_won", "closed_lost"]
    funnel = []
    for stage in stages:
        rows = [deal for deal in deals if deal.stage == stage]
        funnel.append({"stage": stage, "count": len(rows), "amount": sum(deal.amount for deal in rows)})
    risk = []
    for level in ("healthy", "watch", "at_risk", "critical"):
        rows = [deal for deal in open_deals if deal.risk_level == level]
        risk.append({"level": level, "count": len(rows), "amount": sum(deal.amount for deal in rows)})
    objection_rows = [_objection_dict(row, customers.get(row.customer_id, "")) for row in db.query(Objection).all()]
    months: dict[str, dict] = {}
    for deal in deals:
        if deal.closed_at and deal.stage in ("closed_won", "closed_lost"):
            key = deal.closed_at.strftime("%Y-%m")
            bucket = months.setdefault(key, {"month": key, "won": 0, "lost": 0})
            bucket["won" if deal.stage == "closed_won" else "lost"] += deal.amount
    feed = [
        {"id": row.id, "customer_id": row.customer_id, "customer": customers.get(row.customer_id, ""), "content": row.content, "memory_type": row.memory_type, "created_at": iso(row.created_at)}
        for row in db.query(Memory).order_by(Memory.created_at.desc()).limit(8)
    ]
    attention = []
    for deal in sorted(open_deals, key=lambda item: item.health_score)[:5]:
        latest = db.query(HealthSnapshot).filter(HealthSnapshot.deal_id == deal.id).order_by(HealthSnapshot.created_at.desc()).first()
        attention.append(
            {
                "deal_id": deal.id,
                "customer_id": deal.customer_id,
                "customer": customers.get(deal.customer_id, ""),
                "name": deal.name,
                "amount": deal.amount,
                "score": deal.health_score,
                "risk_level": deal.risk_level,
                "reason": latest.reasons[0] if latest and latest.reasons else "Needs a fresh score.",
            }
        )
    return {
        "kpis": {
            "pipeline": sum(deal.amount for deal in open_deals),
            "win_rate": (len(won) / closed) if closed else 0,
            "conversion_rate": (len(won) / len(deals)) if deals else 0,
            "at_risk_revenue": sum(deal.amount for deal in open_deals if deal.risk_level in ("at_risk", "critical")),
            "memories": db.query(Memory).count(),
            "avg_health": round(sum(deal.health_score for deal in open_deals) / len(open_deals)) if open_deals else 0,
        },
        "funnel": funnel,
        "risk_distribution": risk,
        "objections": intel.summarize_objections(objection_rows),
        "trend": [months[key] for key in sorted(months)],
        "memory_feed": feed,
        "attention": attention,
    }


crew = Crew()
