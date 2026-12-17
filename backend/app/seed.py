"""Northstar workspace, loaded once on an empty database."""

from datetime import datetime

from sqlalchemy.orm import Session

from app.agents.crew import crew
from app.models import Competitor, Customer, Deal, Interaction

COMPETITORS = [
    {
        "id": "comp_nimbus",
        "name": "Nimbus CRM",
        "summary": "Incumbent-friendly CRM that wins on year-one price and a native Slack app. It stores fields, not judgment.",
        "strengths": ["Lower year-one price", "Native Slack integration", "Familiar CRM shape for IT"],
        "weaknesses": ["No memory across meetings, email, and calls", "Rollouts still depend on a services team", "Weak coaching after the deal is live"],
        "differentiators": [
            "We remember the objection and the promise. Nimbus remembers the field.",
            "Pilot one workflow beside Salesforce. Do not ask them to rip out the CRM.",
            "Show a written security pack and a dated first go-live.",
        ],
        "do_not_say": ["We can match the discount.", "Slack is on the roadmap."],
    },
    {
        "id": "comp_lattice",
        "name": "Lattice",
        "summary": "Discount-led suite with long onboarding stories already sitting in live accounts.",
        "strengths": ["Aggressive discounting", "Existing executive relationships"],
        "weaknesses": ["Onboarding stories of 11 to 14 months", "Weak answer when a buyer asks for a plant-level start"],
        "differentiators": [
            "Offer a bounded pilot with a calendar, because their last rollout ran long.",
            "Put SSO and the security packet in the first reply.",
            "Keep the commercial conversation inside the payback window they named.",
        ],
        "do_not_say": ["Our implementation is standard.", "We will see on timing."],
    },
]


def _dt(value: str) -> datetime:
    return datetime.fromisoformat(value)


def seed(db: Session) -> None:
    if db.get(Customer, "cust_vela"):
        _seed_call_history(db)
        return
    for item in COMPETITORS:
        db.add(Competitor(**item))
    db.flush()
    for spec in ACCOUNTS:
        _account(db, spec)
    _seed_call_history(db)
    db.commit()


def _seed_call_history(db: Session) -> None:
    """Add call examples once so the call-history workflow is visible on existing demo DBs."""
    calls = [
        ("cust_vela", "Commercial check-in call with Priya Shah", "2026-11-27T16:10:00", "Maya called Priya to confirm the two-plant pilot. Priya reiterated the nine-month payback requirement, asked for phased pricing in a short email, and said Marcus would only join once the pilot economics were clear."),
        ("cust_lumen", "Intake workflow discovery call", "2026-11-18T15:30:00", "Andre spoke with Elliot about intake triage. Elliot said the team needs a measurable reduction in manual review before discussing rollout. He asked for a one-page workflow map and a short technical follow-up with operations."),
        ("cust_sable", "Technical review call with Anika Rao", "2026-12-02T17:00:00", "Maya and Anika reviewed the plant forecast pilot. Anika asked for a written data-retention answer and a six-week implementation plan. She prefers concise email recaps and wants the next call to include the security lead."),
        ("cust_orbit", "Pilot success call with Sasha Kim", "2026-11-16T14:00:00", "Jonah checked in after the 12-store pilot. Sasha confirmed the launch met the three-week target and the weekly one-page updates helped her secure the next expansion conversation."),
        ("cust_kite", "Win-loss debrief call with Imani Brooks", "2026-10-05T16:00:00", "Andre held a short loss debrief. Imani confirmed Nimbus CRM won because of native Slack and an 18% discount. She said the roadmap response did not give her a credible integration story for the economic buyer."),
    ]
    for customer_id, title, occurred_at, body in calls:
        customer = db.get(Customer, customer_id)
        if not customer or db.query(Interaction).filter(Interaction.customer_id == customer_id, Interaction.title == title).first():
            continue
        deal = db.query(Deal).filter(Deal.customer_id == customer_id).order_by(Deal.created_at.desc()).first()
        crew.ingest(db, customer, title=title, body=body, channel="call", direction="outbound", outcome="held", occurred_at=_dt(occurred_at), deal=deal)
    db.commit()


def _account(db: Session, spec: dict) -> None:
    customer = Customer(
        id=spec["id"],
        name=spec["name"],
        domain=spec["domain"],
        industry=spec["industry"],
        segment=spec["segment"],
        owner=spec["owner"],
        bank_id=f"dealmind-{spec['id']}",
        summary=spec["summary"],
    )
    db.add(customer)
    deal_spec = spec["deal"]
    deal = Deal(
        id=deal_spec["id"],
        customer_id=customer.id,
        name=deal_spec["name"],
        amount=deal_spec["amount"],
        stage=deal_spec["stage"],
        owner=spec["owner"],
        close_date=_dt(deal_spec["close_date"]) if deal_spec.get("close_date") else None,
        closed_at=_dt(deal_spec["closed_at"]) if deal_spec.get("closed_at") else None,
        created_at=_dt(deal_spec["created_at"]),
    )
    db.add(deal)
    db.flush()
    for item in spec["interactions"]:
        crew.ingest(
            db,
            customer,
            title=item["title"],
            body=item["body"],
            channel=item.get("channel", "meeting"),
            direction=item.get("direction", "outbound"),
            outcome=item.get("outcome", "held"),
            occurred_at=_dt(item["occurred_at"]),
            deal=deal,
            stakeholders=item.get("stakeholders"),
            commitments=item.get("commitments"),
            objections=item.get("objections"),
            mentions=item.get("mentions"),
        )
    crew.risk.score_context(db, deal)


ACCOUNTS = [
    {
        "id": "cust_vela",
        "name": "Vela Industrial",
        "domain": "velaindustrial.com",
        "industry": "Manufacturing",
        "segment": "Enterprise",
        "owner": "Maya Chen",
        "summary": "Two-plant forecast pilot. Champion is active, finance is cautious, and our commercial options are overdue.",
        "deal": {
            "id": "deal_vela",
            "name": "Two-plant forecast pilot",
            "amount": 480000,
            "stage": "negotiation",
            "close_date": "2027-01-31T00:00:00",
            "created_at": "2026-11-06T15:00:00",
        },
        "interactions": [
            {
                "title": "Discovery with Priya Shah",
                "occurred_at": "2026-11-06T15:00:00",
                "body": (
                    "Priya Shah, VP Operations, is the champion. Forecast misses are turning into expedite freight. "
                    "She put the budget band at $400k to $500k and needs a decision before the March fiscal close. "
                    "Priya asked for crisp recap emails and said a 40-page deck will stall her. Marcus Hale, CFO, "
                    "cares about a nine-month payback and has not sat in a meeting yet."
                ),
                "stakeholders": [
                    {"name": "Priya Shah", "title": "VP Operations", "role": "champion", "influence": 4, "sentiment": "positive", "communication_style": "Crisp recap emails, no 40-page decks"},
                    {"name": "Marcus Hale", "title": "CFO", "role": "economic_buyer", "influence": 5, "sentiment": "cautious", "communication_style": "Nine-month payback before scope"},
                ],
            },
            {
                "title": "IT review with Lena Cho",
                "occurred_at": "2026-11-18T16:00:00",
                "body": (
                    "Lena Cho, IT Director, said the last transformation ran 14 months and missed the quarter. "
                    "She named Nimbus CRM as the safer, incumbent-friendly option. She will support a plant-by-plant "
                    "pilot if SOC2 and a six-week first plant are in writing. She will block a full cutover."
                ),
                "stakeholders": [
                    {"name": "Lena Cho", "title": "IT Director", "role": "blocker", "influence": 4, "sentiment": "negative", "communication_style": "Security pack first, allergic to long programs"},
                ],
                "objections": [
                    {
                        "theme": "implementation_time",
                        "statement": "The last transformation ran 14 months and missed the quarter.",
                        "outcome": "pending",
                        "response_used": "Two-plant pilot, first plant live in six weeks, SOC2 attached.",
                    }
                ],
                "mentions": [{"competitor": "Nimbus CRM", "outcome": "open", "context": "Lena called Nimbus CRM the safer incumbent-friendly option."}],
            },
            {
                "title": "Priya narrows the ask",
                "occurred_at": "2026-12-04T11:20:00",
                "channel": "email",
                "direction": "inbound",
                "outcome": "replied",
                "body": (
                    "Priya wrote that Marcus will not join a full rollout conversation. He will consider a two-plant "
                    "pilot if payback is demonstrated inside nine months. She asked Maya for phased commercial options."
                ),
                "commitments": [
                    {"owner": "us", "text": "Send phased commercial options", "due": "2026-12-09T00:00:00"},
                    {"owner": "customer", "text": "Priya introduces Marcus to a 20-minute pilot review", "due": "2026-12-20T00:00:00"},
                ],
                "objections": [
                    {
                        "theme": "price",
                        "statement": "Marcus will only consider a pilot with payback inside nine months.",
                        "outcome": "pending",
                        "response_used": "Nine-month payback model on two plants, before any full-rollout price.",
                    }
                ],
            },
            {
                "title": "Marcus's office cancels",
                "occurred_at": "2026-12-11T09:00:00",
                "direction": "inbound",
                "outcome": "cancelled",
                "body": "Marcus Hale's office cancelled the pilot review. Priya said the board pack slipped and asked us not to send another deck.",
            },
            {
                "title": "Recap after the cancellation",
                "occurred_at": "2026-12-12T17:10:00",
                "channel": "email",
                "outcome": "no_reply",
                "body": "Maya sent the phased commercial options late and asked Priya for a new date. No reply.",
                "commitments": [],
            },
            {
                "title": "Pilot review hold",
                "occurred_at": "2026-12-18T15:00:00",
                "outcome": "scheduled",
                "body": "Hold for a 20-minute pilot review with Priya. Marcus is invited, not confirmed.",
            },
        ],
    },
    {
        "id": "cust_lumen",
        "name": "Lumen Health",
        "domain": "lumenhealth.com",
        "industry": "Healthcare",
        "segment": "Mid-market",
        "owner": "Andre Silva",
        "summary": "Proposal gone quiet. Two cancellations, an incumbent objection, and a failed ROI deck.",
        "deal": {
            "id": "deal_lumen",
            "name": "Intake workflow",
            "amount": 220000,
            "stage": "proposal",
            "close_date": "2026-12-30T00:00:00",
            "created_at": "2026-10-20T15:00:00",
        },
        "interactions": [
            {
                "title": "Intake discovery",
                "occurred_at": "2026-10-20T15:00:00",
                "body": (
                    "Dr. Helen Cho, CMIO, wants one patient-intake workflow improved. She is the champion and already "
                    "fatigued by vendor meetings. Gary Pitt, VP IT, said they already have Salesforce and does not want a second CRM."
                ),
                "stakeholders": [
                    {"name": "Helen Cho", "title": "CMIO", "role": "champion", "influence": 4, "sentiment": "cautious", "communication_style": "One workflow, no theater"},
                    {"name": "Gary Pitt", "title": "VP IT", "role": "blocker", "influence": 5, "sentiment": "negative", "communication_style": "Protect Salesforce"},
                ],
                "objections": [
                    {
                        "theme": "incumbent",
                        "statement": "We already have Salesforce. Do not bring us another CRM.",
                        "outcome": "failed",
                        "response_used": "Sent a generic ROI deck.",
                    }
                ],
            },
            {
                "title": "Working session cancelled",
                "occurred_at": "2026-11-12T14:00:00",
                "direction": "inbound",
                "outcome": "cancelled",
                "body": "Helen cancelled. She said the ROI deck did not answer the intake workflow and asked us not to expand the scope.",
            },
            {
                "title": "Second cancellation",
                "occurred_at": "2026-11-20T14:00:00",
                "direction": "inbound",
                "outcome": "cancelled",
                "body": "Gary cancelled the security follow-up. The thread has no economic buyer and no new date.",
            },
            {
                "title": "Workflow note, no reply",
                "occurred_at": "2026-11-28T10:00:00",
                "channel": "email",
                "outcome": "no_reply",
                "body": "Andre sent another note about intake. No reply.",
            },
            {
                "title": "Second unanswered note",
                "occurred_at": "2026-12-08T10:00:00",
                "channel": "email",
                "outcome": "no_reply",
                "body": "Andre followed up again. No reply. The champion has gone quiet.",
            },
        ],
    },
    {
        "id": "cust_orbit",
        "name": "Orbit Retail",
        "domain": "orbitretail.com",
        "industry": "Retail",
        "segment": "Mid-market",
        "owner": "Jonah Park",
        "summary": "Closed won on a 12-store pilot, a weekly one-page cadence, and an economic buyer in meeting two.",
        "deal": {
            "id": "deal_orbit",
            "name": "12-store pilot",
            "amount": 310000,
            "stage": "closed_won",
            "close_date": "2026-11-12T00:00:00",
            "closed_at": "2026-11-12T00:00:00",
            "created_at": "2026-09-02T15:00:00",
        },
        "interactions": [
            {
                "title": "Store pilot discovery",
                "occurred_at": "2026-09-02T15:00:00",
                "body": (
                    "Sasha Kim, VP Digital, wanted a 12-store pilot live in three weeks. She asked for a weekly one-page "
                    "note rather than a steering deck. The economic buyer joined the second meeting and approved the pilot."
                ),
                "stakeholders": [
                    {"name": "Sasha Kim", "title": "VP Digital", "role": "champion", "influence": 5, "sentiment": "positive", "communication_style": "Weekly one-page cadence"},
                    {"name": "Chris Adeyemi", "title": "CFO", "role": "economic_buyer", "influence": 5, "sentiment": "positive", "communication_style": "Pilot math, then expand"},
                ],
                "objections": [
                    {
                        "theme": "security",
                        "statement": "Security has to be boring and finished before store one.",
                        "outcome": "worked",
                        "response_used": "Security pack and a 12-store pilot in 3 weeks.",
                    }
                ],
                "mentions": [{"competitor": "Nimbus CRM", "outcome": "win", "context": "Nimbus was mentioned once, then dropped after the pilot calendar was credible."}],
            }
        ],
    },
    {
        "id": "cust_kite",
        "name": "Kite Analytics",
        "domain": "kiteanalytics.com",
        "industry": "Software",
        "segment": "Mid-market",
        "owner": "Andre Silva",
        "summary": "Closed lost to Nimbus on Slack and an 18% discount. The economic buyer never attended.",
        "deal": {
            "id": "deal_kite",
            "name": "RevOps workspace",
            "amount": 150000,
            "stage": "closed_lost",
            "close_date": "2026-10-03T00:00:00",
            "closed_at": "2026-10-03T00:00:00",
            "created_at": "2026-08-04T15:00:00",
        },
        "interactions": [
            {
                "title": "Loss review",
                "occurred_at": "2026-10-03T16:00:00",
                "outcome": "held",
                "body": (
                    "Kite chose Nimbus CRM. Nimbus discounted 18% and already had Slack. Our answer on integration was "
                    "that it was on the roadmap. The champion liked the product and could not defend the gap. "
                    "The economic buyer never met us."
                ),
                "stakeholders": [
                    {"name": "Imani Brooks", "title": "Head of RevOps", "role": "champion", "influence": 3, "sentiment": "neutral", "communication_style": "Needs a defendable integration answer"},
                ],
                "objections": [
                    {
                        "theme": "integration",
                        "statement": "Without Slack, I cannot defend this internally.",
                        "outcome": "failed",
                        "response_used": "Told them Slack was on the roadmap.",
                    }
                ],
                "mentions": [{"competitor": "Nimbus CRM", "outcome": "loss", "context": "Lost to an 18% Nimbus discount and native Slack."}],
            }
        ],
    },
    {
        "id": "cust_northwind",
        "name": "Northwind Logistics",
        "domain": "northwind.example",
        "industry": "Logistics",
        "segment": "Mid-market",
        "owner": "Jonah Park",
        "summary": "Won in June on a three-week pilot and an economic buyer in the first meeting.",
        "deal": {
            "id": "deal_northwind",
            "name": "Lane visibility",
            "amount": 180000,
            "stage": "closed_won",
            "closed_at": "2026-06-18T00:00:00",
            "close_date": "2026-06-18T00:00:00",
            "created_at": "2026-05-20T15:00:00",
        },
        "interactions": [
            {
                "title": "Close note",
                "occurred_at": "2026-06-18T15:00:00",
                "body": "Won after a three-week pilot. The economic buyer attended meeting one. Weekly notes kept the champion able to retell the story.",
                "stakeholders": [
                    {"name": "Owen Blake", "title": "COO", "role": "economic_buyer", "influence": 5, "sentiment": "positive", "communication_style": "Weekly notes"},
                ],
            }
        ],
    },
    {
        "id": "cust_brightline",
        "name": "Brightline Foods",
        "domain": "brightline.example",
        "industry": "CPG",
        "segment": "Enterprise",
        "owner": "Maya Chen",
        "summary": "Won in September. Pilot first, economic buyer early, one-page cadence.",
        "deal": {
            "id": "deal_brightline",
            "name": "Demand pilot",
            "amount": 260000,
            "stage": "closed_won",
            "closed_at": "2026-09-02T00:00:00",
            "close_date": "2026-09-02T00:00:00",
            "created_at": "2026-07-14T15:00:00",
        },
        "interactions": [
            {
                "title": "Close note",
                "occurred_at": "2026-09-02T15:00:00",
                "body": "Won on a plant pilot and a weekly one-page cadence. The economic buyer was in the room before pricing.",
                "stakeholders": [
                    {"name": "Nora Feldman", "title": "CFO", "role": "economic_buyer", "influence": 5, "sentiment": "positive", "communication_style": "One-page written updates"},
                ],
            }
        ],
    },
    {
        "id": "cust_harbor",
        "name": "Harbor & Co",
        "domain": "harborandco.example",
        "industry": "Wholesale",
        "segment": "SMB",
        "owner": "Andre Silva",
        "summary": "Lost in August. Price objection, then silence, and no economic buyer.",
        "deal": {
            "id": "deal_harbor",
            "name": "Wholesale workspace",
            "amount": 95000,
            "stage": "closed_lost",
            "closed_at": "2026-08-21T00:00:00",
            "close_date": "2026-08-21T00:00:00",
            "created_at": "2026-07-02T15:00:00",
        },
        "interactions": [
            {
                "title": "Went quiet",
                "occurred_at": "2026-08-21T15:00:00",
                "body": "They said the price was too high, then went quiet. No reply to the recovery note. No economic buyer was ever in the room.",
                "stakeholders": [
                    {"name": "Eli Grant", "title": "Owner", "role": "champion", "influence": 3, "sentiment": "negative", "communication_style": "Short calls"},
                ],
                "objections": [
                    {
                        "theme": "price",
                        "statement": "The price is too high for this year.",
                        "outcome": "failed",
                        "response_used": "Sent a longer proposal with a small discount.",
                    }
                ],
            }
        ],
    },
]
