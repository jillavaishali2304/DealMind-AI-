"""Deterministic revenue intelligence.

Every brief, score, follow-up, and coaching note is computed from retained
facts. An optional LLM can polish prose. It cannot invent the evidence list.
"""

from __future__ import annotations

import re
from datetime import datetime

from app.services.llm import complete_json

STAGE_PRIOR = {
    "discovery": 22,
    "evaluation": 38,
    "proposal": 52,
    "negotiation": 68,
    "closed_won": 96,
    "closed_lost": 6,
}

THEME_LABELS = {
    "implementation_time": "Implementation time",
    "price": "Price and payback",
    "incumbent": "Incumbent CRM",
    "security": "Security review",
    "timing": "Timing",
    "integration": "Integration",
    "discount": "Discounting",
}

TALKING_RULES = [
    (
        ["under $300k", "$400", "$500", "budget", "commercial envelope"],
        "Stay inside the budget they already named. Do not open a larger tier before they ask.",
    ),
    (
        ["short email", "slide deck", "one-page", "weekly"],
        "Match the communication style already on file. Send a short written recap, not a deck.",
    ),
    (
        ["11-month", "14 month", "onboarding", "plant-level pilot", "pilot"],
        "Lead with a bounded pilot and a date. Implementation time is the scar from the last vendor.",
    ),
    (
        ["two quarters", "nine-month", "payback"],
        "Open with the payback math the economic buyer asked for, before any feature tour.",
    ),
    (
        ["security docs", "soc2", "sso", "security packet"],
        "Put the security proof in writing. Name the control, the owner, and the date.",
    ),
    (
        ["20% discount", "discount", "nimbus", "lattice"],
        "Do not match a discount. Use the battle card and the specific failure they already lived through.",
    ),
    (
        ["rip out salesforce", "salesforce", "already have"],
        "Sit beside the incumbent. Replace one workflow, not the CRM.",
    ),
    (
        ["cancelled", "not answered", "went quiet", "no reply", "board review"],
        "The thread is cooling. Re-open through the champion with one smaller ask and a new date.",
    ),
    (
        ["roadmap"],
        "Do not answer an integration objection with 'roadmap'. Show the current path or narrow the deal.",
    ),
]


def theme_label(theme: str) -> str:
    return THEME_LABELS.get(theme, theme.replace("_", " ").title())


def band(score: int) -> str:
    if score >= 80:
        return "healthy"
    if score >= 60:
        return "watch"
    if score >= 40:
        return "at_risk"
    return "critical"


def _low(value: str) -> str:
    return (value or "").lower()


def coverage_against(blob: str, anchors: list[str]) -> tuple[float, list[str], list[str]]:
    if not anchors:
        return 1.0, [], []
    haystack = _low(blob)
    recovered = [anchor for anchor in anchors if _low(anchor) in haystack]
    forgotten = [anchor for anchor in anchors if _low(anchor) not in haystack]
    return len(recovered) / len(anchors), recovered, forgotten


def brief_blob(brief: dict) -> str:
    parts = [
        brief.get("narrative") or "",
        brief.get("summary") or "",
        " ".join(brief.get("talking_points") or []),
        " ".join(brief.get("next_actions") or []),
        " ".join(item.get("text", "") for item in brief.get("pending_commitments") or []),
        " ".join(item.get("statement", "") for item in brief.get("concerns") or []),
        " ".join(item.get("content", "") for item in brief.get("evidence") or []),
    ]
    return "\n".join(parts)


def _talking_points(blob: str) -> list[str]:
    points = []
    low = _low(blob)
    for keys, point in TALKING_RULES:
        if any(key in low for key in keys):
            points.append(point)
    if not points:
        points.append("Confirm the outcome of the latest conversation and agree a dated next step.")
    return points[:6]


def _quote_memories(memories: list[dict], limit: int = 2) -> list[str]:
    ranked = []
    for memory in memories:
        text = (memory.get("content") or "").strip()
        if not text:
            continue
        score = sum(key in text.lower() for key, _ in [(k, None) for keys, _ in TALKING_RULES for k in keys])
        ranked.append((score, memory.get("salience") or 1, text))
    ranked.sort(key=lambda item: (item[0], item[1]), reverse=True)
    quotes = []
    for _, _, text in ranked:
        sentence = re.split(r"(?<=[.!?])\s+", text)[0].strip()
        if sentence and sentence not in quotes:
            quotes.append(sentence[:280])
        if len(quotes) >= limit:
            break
    return quotes


def best_playbook(objections: list[dict]) -> list[dict]:
    grouped: dict[str, dict] = {}
    for item in objections:
        theme = item.get("theme") or "general"
        bucket = grouped.setdefault(
            theme,
            {"theme": theme, "label": theme_label(theme), "worked": [], "failed": [], "pending": []},
        )
        response = (item.get("response_used") or "").strip()
        outcome = item.get("outcome") or "pending"
        if response and outcome == "worked":
            bucket["worked"].append(response)
        elif response and outcome == "failed":
            bucket["failed"].append(response)
        elif response:
            bucket["pending"].append(response)
    playbook = []
    for bucket in grouped.values():
        if not (bucket["worked"] or bucket["failed"] or bucket["pending"]):
            continue
        playbook.append(
            {
                "theme": bucket["theme"],
                "label": bucket["label"],
                "use": bucket["worked"][-1] if bucket["worked"] else (bucket["pending"][-1] if bucket["pending"] else ""),
                "avoid": bucket["failed"][-1] if bucket["failed"] else "",
            }
        )
    return playbook


def compose_brief(
    *,
    customer: dict,
    deal: dict | None,
    memories: list[dict],
    interactions: list[dict],
    commitments: list[dict],
    objections: list[dict],
    stakeholders: list[dict],
    portfolio_objections: list[dict],
    use_memory: bool,
    hindsight_narrative: str = "",
) -> dict:
    latest = interactions[-1] if interactions else None
    if use_memory:
        ordered = sorted(memories, key=lambda item: 0 if item.get("memory_type") == "experience" else 1)
        evidence = [
            {
                "content": memory["content"],
                "memory_type": memory.get("memory_type") or "world",
                "context": memory.get("context") or "",
                "source": memory.get("source") or "local",
            }
            for memory in ordered[:8]
        ]
        blob = "\n".join(
            [*(memory["content"] for memory in memories), *(item["body"] for item in interactions)]
        )
        pending = [item for item in commitments if item.get("status") in ("open", "slipped")]
        concerns = [item for item in objections if item.get("status") != "resolved"]
        people = stakeholders
        playbook = best_playbook(portfolio_objections)
    else:
        evidence = []
        blob = latest["body"] if latest else ""
        pending = []
        concerns = []
        people = []
        playbook = []

    points = _talking_points(blob)
    actions = []
    slipped = [item for item in pending if item.get("status") == "slipped" or item.get("overdue")]
    if slipped:
        actions.append(f"Clear the overdue promise first: {slipped[0]['text']}.")
    if any(person.get("role") == "economic_buyer" for person in people):
        buyer = next(person for person in people if person.get("role") == "economic_buyer")
        actions.append(f"Give {buyer['name']} a decision memo, not a product tour.")
    elif use_memory:
        actions.append("The economic buyer is not established in memory. Ask the champion for that introduction.")
    if concerns:
        actions.append(f"Answer the open {theme_label(concerns[0]['theme']).lower()} concern before adding a new topic.")
    if not actions:
        actions.append("Agree one dated next step before ending the conversation.")

    champion = next((person for person in people if person.get("role") == "champion"), None)
    if use_memory and memories:
        summary = (
            f"{customer['name']} has {len(memories)} retained memories across {len(interactions)} interactions. "
            "The brief below is built from that bank, not from the latest meeting alone."
        )
    elif latest:
        summary = "This brief uses only the latest interaction. Earlier preferences, objections, and promises are invisible."
    else:
        summary = "No interactions have been retained yet."

    narrative = summary
    if hindsight_narrative:
        narrative = hindsight_narrative
    elif use_memory and memories:
        remembered = _quote_memories(memories, limit=3)
        if remembered:
            narrative = "Remember before you walk in. " + " ".join(remembered)

    brief = {
        "customer_id": customer["id"],
        "deal_id": deal["id"] if deal else None,
        "use_memory": use_memory,
        "provider": "hindsight+local" if hindsight_narrative else ("local-bank" if use_memory else "no-memory"),
        "summary": summary,
        "narrative": narrative,
        "pending_commitments": [
            {"text": item["text"], "owner": item["owner"], "status": item.get("status") or "open", "due_date": item.get("due_date")}
            for item in pending
        ],
        "concerns": [
            {
                "theme": item["theme"],
                "label": theme_label(item["theme"]),
                "statement": item["statement"],
                "outcome": item.get("outcome") or "pending",
                "response_used": item.get("response_used") or "",
            }
            for item in concerns[:6]
        ],
        "stakeholders": [
            {
                "name": person["name"],
                "title": person.get("title") or "",
                "role": person.get("role") or "influencer",
                "influence": person.get("influence") or 3,
                "sentiment": person.get("sentiment") or "neutral",
                "communication_style": person.get("communication_style") or "",
            }
            for person in people
        ],
        "talking_points": points,
        "next_actions": actions[:4],
        "playbook": playbook[:5],
        "evidence": evidence,
        "champion": champion["name"] if champion else "",
        "bank_text": blob,
    }

    polished = complete_json(
        "You are DealMind, a revenue memory system. Return JSON with keys narrative (string) and talking_points (array of strings). "
        "Use only the evidence. Do not invent meetings, numbers, or people.",
        brief_blob(brief),
    )
    if polished and use_memory:
        if isinstance(polished.get("narrative"), str) and polished["narrative"].strip():
            brief["narrative"] = polished["narrative"].strip()
            brief["provider"] = "hindsight+llm" if hindsight_narrative else "local+llm"
        if isinstance(polished.get("talking_points"), list) and polished["talking_points"]:
            brief["talking_points"] = [str(item) for item in polished["talking_points"][:6]]
    return brief


def _as_dt(value) -> datetime | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value
    try:
        return datetime.fromisoformat(str(value).replace("Z", ""))
    except ValueError:
        return None


def score_deal(
    *,
    deal: dict,
    interactions: list[dict],
    objections: list[dict],
    commitments: list[dict],
    stakeholders: list[dict],
    mentions: list[dict],
    memories: list[dict],
    now: datetime | None = None,
) -> dict:
    now = now or datetime.utcnow()
    stage = deal.get("stage") or "discovery"
    if stage == "closed_won":
        return _pack(deal, 97, ["Closed won. The pattern is now part of the coaching bank."], ["Have the winning rep review a live at-risk deal this week."])
    if stage == "closed_lost":
        return _pack(deal, 9, ["Closed lost. Keep the loss reason attached to the account memory."], ["Extract the failed response so the next deal does not repeat it."])

    score = 78
    reasons: list[str] = []
    recommendations: list[str] = []

    past = []
    for item in interactions:
        occurred = _as_dt(item.get("occurred_at"))
        if occurred and occurred <= now and item.get("outcome") != "scheduled":
            past.append((occurred, item))
    past.sort(key=lambda pair: pair[0])

    last_live = None
    cancels = 0
    trailing_unanswered = 0
    for occurred, item in past:
        if item.get("outcome") == "cancelled":
            cancels += 1
            last_live = occurred
        elif item.get("direction") == "inbound" or item.get("outcome") in ("held", "replied"):
            trailing_unanswered = 0
            last_live = occurred
        elif item.get("outcome") == "no_reply":
            trailing_unanswered += 1

    if last_live is not None:
        silent_days = max(0, (now - last_live).days)
        if silent_days >= 7:
            drop = min(18, 4 + (silent_days - 7))
            score -= drop
            reasons.append(f"No live customer conversation in {silent_days} days.")
            recommendations.append("Send a two-sentence note to the champion with one new date. Do not add an attachment.")
    elif past:
        reasons.append("Activity exists, but none of it is a live conversation.")

    if cancels:
        score -= cancels * 8
        reasons.append(f"{cancels} meeting cancellation{'s' if cancels != 1 else ''} on the record.")
        recommendations.append("Replace the meeting with a smaller working session and name the decision it unblocks.")

    if trailing_unanswered:
        score -= min(12, trailing_unanswered * 4)
        reasons.append(f"{trailing_unanswered} outbound note{'s' if trailing_unanswered != 1 else ''} with no reply at the end of the thread.")
        recommendations.append("Change channel to the style they already prefer, and ask one question only.")

    open_objections = [item for item in objections if item.get("status") != "resolved" and item.get("outcome") != "worked"]
    if open_objections:
        score -= min(18, len(open_objections) * 6)
        labels = ", ".join(theme_label(item["theme"]) for item in open_objections[:3])
        reasons.append(f"Open objections: {labels}.")
        failed = next((item for item in open_objections if item.get("outcome") == "failed"), None)
        if failed:
            score -= 4
            reasons.append(f"The last response on {theme_label(failed['theme']).lower()} did not land.")
        recommendations.append("Answer the open objection with a response that has worked before, or retire the one that failed.")

    overdue = []
    for item in commitments:
        if item.get("status") in ("done", "resolved"):
            continue
        due = _as_dt(item.get("due_date"))
        if due and due < now:
            overdue.append(item)
    our_overdue = [item for item in overdue if item.get("owner") == "us"]
    their_overdue = [item for item in overdue if item.get("owner") != "us"]
    if our_overdue:
        score -= min(16, len(our_overdue) * 8)
        reasons.append(f"We still owe: {our_overdue[0]['text']}.")
        recommendations.append("Clear our own overdue promise before asking the buyer for anything new.")
    if their_overdue:
        score -= min(8, len(their_overdue) * 4)
        reasons.append(f"Their dependency slipped: {their_overdue[0]['text']}.")

    open_mentions = [item for item in mentions if item.get("outcome") == "open"]
    if open_mentions:
        score -= 8
        reasons.append(f"{open_mentions[0].get('competitor_name') or 'A competitor'} is active in the account.")
        recommendations.append("Use the battle card. Do not lead with price.")

    if any(person.get("role") == "blocker" and person.get("sentiment") in ("negative", "cautious") for person in stakeholders):
        score -= 4
        blocker = next(person for person in stakeholders if person.get("role") == "blocker")
        reasons.append(f"{blocker['name']} is an unresolved blocker.")

    if any(person.get("role") == "champion" for person in stakeholders):
        score += 4
        champion = next(person for person in stakeholders if person.get("role") == "champion")
        reasons.append(f"{champion['name']} is still the champion in memory.")
    else:
        recommendations.append("Name a champion before the next meeting. A deal with no champion is a broadcast.")

    buyers = [person for person in stakeholders if person.get("role") == "economic_buyer"]
    if buyers and buyers[0].get("sentiment") != "negative":
        score += 6
        reasons.append(f"Economic buyer {buyers[0]['name']} is known.")
    else:
        score -= 6
        reasons.append("No engaged economic buyer is on the account.")
        recommendations.append("Book the economic buyer while the champion still has internal capital.")

    memory_blob = " ".join(memory.get("content") or "" for memory in memories).lower()
    if "pilot" in memory_blob:
        score += 3
        reasons.append("A pilot path is already in memory, which keeps the deal reversible.")

    score = max(8, min(92, score))
    if not reasons:
        reasons.append("Not enough history yet. The score will sharpen as interactions are retained.")
    if score < 45 and not any("Shrink" in item for item in recommendations):
        recommendations.append("Shrink the offer to a pilot so the risk is reversible.")
    return _pack(deal, score, reasons, recommendations[:4])


def _pack(deal: dict, score: int, reasons: list[str], recommendations: list[str]) -> dict:
    stage = deal.get("stage") or "discovery"
    probability = int(round(0.55 * STAGE_PRIOR.get(stage, 40) + 0.45 * score))
    if stage not in ("closed_won", "closed_lost") and not deal.get("has_economic_buyer", True):
        probability = max(5, probability - 8)
    probability = max(4, min(97, probability))
    return {
        "deal_id": deal["id"],
        "score": score,
        "risk_level": band(score),
        "probability": probability,
        "reasons": reasons,
        "recommendations": recommendations,
    }


def build_twin(
    *,
    customer: dict,
    deal: dict | None,
    score: dict,
    memories: list[dict],
    stakeholders: list[dict],
    objections: list[dict],
) -> dict:
    blob = " ".join(memory.get("content") or "" for memory in memories).lower()
    champion = next((person for person in stakeholders if person.get("role") == "champion"), None)
    if champion and champion.get("communication_style"):
        style = champion["communication_style"]
    elif "short email" in blob or "slide deck" in blob:
        style = "Concise and email-first. Long decks have already been rejected."
    elif "weekly" in blob:
        style = "Prefers a steady written cadence over live meetings."
    else:
        style = "Style not established yet. The next interaction should test for it."

    likely = []
    for item in objections:
        if item.get("outcome") != "worked":
            label = theme_label(item["theme"])
            if label not in likely:
                likely.append(label)
    if not likely and "discount" in blob:
        likely.append("Discounting")
    if not likely:
        likely.append("No repeated objection yet")

    probability = score["probability"] if score else STAGE_PRIOR.get((deal or {}).get("stage") or "discovery", 30)
    if probability >= 70:
        intent = "High"
        next_move = "Move to a dated commercial decision while the champion is still warm."
    elif probability >= 45:
        intent = "Conditional"
        next_move = "The deal closes if the open objection and the economic buyer are handled in the same week."
    else:
        intent = "Fragile"
        next_move = "Do not pitch wider. Re-open one thread with the champion."

    rewards = "A bounded pilot and a short written recap." if "pilot" in blob else "Specific next steps with an owner and a date."
    punishes = "Long decks, roadmap answers, and silence after a cancellation." if memories else "Generic follow-up that ignores the last conversation."

    return {
        "customer_id": customer["id"],
        "customer_name": customer["name"],
        "communication_style": style,
        "likely_objections": likely[:4],
        "purchase_intent": intent,
        "close_probability": probability,
        "decision_pattern": (
            f"Champion-led, with {next(person['name'] for person in stakeholders if person.get('role') == 'economic_buyer')} holding budget."
            if any(person.get("role") == "economic_buyer" for person in stakeholders)
            else "Champion-led so far. Budget ownership is not in memory."
        ),
        "what_they_reward": rewards,
        "what_they_punish": punishes,
        "predicted_next_move": next_move,
        "memory_count": len(memories),
        "confidence": "high" if len(memories) >= 4 else ("medium" if memories else "low"),
    }


def write_followup(
    *,
    channel: str,
    customer: dict,
    deal: dict,
    owner: str,
    memories: list[dict],
    stakeholders: list[dict],
    commitments: list[dict],
    score: dict,
) -> dict:
    champion = next((person for person in stakeholders if person.get("role") == "champion"), None)
    first = champion["name"].split()[0] if champion else customer["name"].split()[0]
    quotes = _quote_memories(memories, limit=2)
    quote = quotes[0] if quotes else "the last conversation is not in memory yet"
    overdue = next((item for item in commitments if item.get("status") in ("open", "slipped") and item.get("owner") == "us"), None)
    risk = score.get("risk_level") or "watch"
    style = (champion or {}).get("communication_style") or ""

    if channel == "linkedin":
        subject = ""
        body = (
            f"{first}, keeping this short. Still thinking about this from our thread: {quote} "
            f"The {deal['name']} is {risk.replace('_', ' ')}. Worth a 15-minute working session this week?"
        )
    elif channel == "whatsapp":
        subject = ""
        body = (
            f"{first}, quick note. I don't want this lost: {quote} "
            + (f"We still owe you {overdue['text']}. " if overdue else "")
            + "Can I send one date?"
        )
    else:
        subject = f"{first}, one next step on {deal['name']}"
        paragraphs = [f"{first},"]
        if "deck" in style.lower() or "short email" in style.lower() or "email" in style.lower():
            paragraphs.append("A short note, in the form you asked for.")
        paragraphs.append(f"The point I don't want lost: {quote}")
        if overdue:
            paragraphs.append(f"We still owe you this, and it should land before we ask for more time: {overdue['text']}.")
        if score.get("recommendations"):
            paragraphs.append(score["recommendations"][0])
        paragraphs.append(f"{owner}\nNorthstar")
        body = "\n\n".join(paragraphs)

    why = (
        f"Written for the {risk.replace('_', ' ')} state of {deal['name']}, "
        f"using {len(memories)} memories and the champion's recorded style."
    )
    polished = complete_json(
        "Return JSON with keys subject and body. Rewrite the follow-up. Keep every concrete fact. Do not add new facts.",
        f"Channel: {channel}\nSubject: {subject}\nBody:\n{body}\nFacts:\n" + "\n".join(quotes),
    )
    if polished:
        if isinstance(polished.get("body"), str) and polished["body"].strip():
            body = polished["body"].strip()
        if channel == "email" and isinstance(polished.get("subject"), str):
            subject = polished["subject"].strip() or subject

    return {
        "channel": channel,
        "subject": subject,
        "body": body,
        "grounded_in": quotes,
        "why": why,
    }


def battlecard(*, competitor: dict, mentions: list[dict], account_name: str | None) -> dict:
    wins = [item for item in mentions if item.get("outcome") == "win"]
    losses = [item for item in mentions if item.get("outcome") == "loss"]
    live = [item for item in mentions if item.get("outcome") == "open"]
    account_notes = [item for item in mentions if account_name and item.get("customer_name") == account_name]
    say_this = list(competitor.get("differentiators") or [])
    if losses:
        say_this.append("Where we have lost, the gap was specific. Name it before they do.")
    return {
        "competitor_id": competitor["id"],
        "name": competitor["name"],
        "summary": competitor.get("summary") or "",
        "record": {"wins": len(wins), "losses": len(losses), "open": len(live)},
        "where_we_lose": list(competitor.get("strengths") or []),
        "where_we_win": list(competitor.get("weaknesses") or []),
        "say_this": say_this,
        "do_not_say": list(competitor.get("do_not_say") or []),
        "account": [
            {"customer": item.get("customer_name"), "context": item.get("context"), "outcome": item.get("outcome")}
            for item in (account_notes or mentions)[:6]
        ],
    }


def summarize_objections(objections: list[dict]) -> list[dict]:
    grouped: dict[str, dict] = {}
    for item in objections:
        theme = item["theme"]
        bucket = grouped.setdefault(
            theme,
            {
                "theme": theme,
                "label": theme_label(theme),
                "count": 0,
                "worked": 0,
                "failed": 0,
                "pending": 0,
                "best_response": "",
                "failed_response": "",
                "examples": [],
            },
        )
        bucket["count"] += 1
        outcome = item.get("outcome") or "pending"
        if outcome in ("worked", "failed", "pending"):
            bucket[outcome] += 1
        if outcome == "worked" and item.get("response_used"):
            bucket["best_response"] = item["response_used"]
        if outcome == "failed" and item.get("response_used"):
            bucket["failed_response"] = item["response_used"]
        if len(bucket["examples"]) < 3:
            bucket["examples"].append(
                {
                    "customer": item.get("customer_name") or "",
                    "statement": item.get("statement") or "",
                    "outcome": outcome,
                    "response_used": item.get("response_used") or "",
                }
            )
    return sorted(grouped.values(), key=lambda item: item["count"], reverse=True)


def coach_review(deals: list[dict]) -> dict:
    wins = [deal for deal in deals if deal["stage"] == "closed_won"]
    losses = [deal for deal in deals if deal["stage"] == "closed_lost"]
    open_deals = [deal for deal in deals if deal["stage"] not in ("closed_won", "closed_lost")]

    def share(rows: list[dict], predicate) -> float:
        if not rows:
            return 0.0
        return sum(1 for row in rows if predicate(row)) / len(rows)

    win_reasons = []
    loss_reasons = []
    eb_wins = share(wins, lambda row: row.get("has_economic_buyer"))
    eb_losses = share(losses, lambda row: row.get("has_economic_buyer"))
    if wins:
        win_reasons.append(
            f"Economic buyer met on {round(eb_wins * 100)}% of wins, against {round(eb_losses * 100)}% of losses."
        )
    pilot_wins = share(wins, lambda row: "pilot" in row.get("memory_blob", ""))
    if pilot_wins >= 0.5:
        win_reasons.append(f"A bounded pilot shows up in {round(pilot_wins * 100)}% of won-deal memory.")
    cadence = share(wins, lambda row: "weekly" in row.get("memory_blob", "") or "one-page" in row.get("memory_blob", ""))
    if cadence >= 0.4:
        win_reasons.append("Won deals remember a short written cadence. The buyer could retell the story internally.")

    failed = []
    for deal in losses:
        failed.extend(deal.get("failed_themes") or [])
    if failed:
        top = max(set(failed), key=failed.count)
        loss_reasons.append(f"The response that keeps showing up on losses is {theme_label(top).lower()}. It did not land.")
    if losses and eb_losses < 0.5:
        loss_reasons.append("Lost deals rarely have an economic buyer in the room. The champion was left to argue alone.")
    quiet = share(losses, lambda row: "quiet" in row.get("memory_blob", "") or "no reply" in row.get("memory_blob", ""))
    if quiet >= 0.4:
        loss_reasons.append("Several losses went quiet after a price or timing objection, with no recovery step retained.")

    by_owner: dict[str, dict] = {}
    for deal in deals:
        bucket = by_owner.setdefault(
            deal["owner"],
            {"owner": deal["owner"], "won": 0, "lost": 0, "open": 0, "open_amount": 0, "risk": []},
        )
        if deal["stage"] == "closed_won":
            bucket["won"] += 1
        elif deal["stage"] == "closed_lost":
            bucket["lost"] += 1
        else:
            bucket["open"] += 1
            bucket["open_amount"] += deal.get("amount") or 0
            if deal.get("risk_level") in ("at_risk", "critical"):
                bucket["risk"].append(deal["customer_name"])

    coaching = []
    for owner, bucket in by_owner.items():
        if bucket["risk"]:
            coaching.append(
                {
                    "owner": owner,
                    "suggestion": (
                        f"{owner} has {len(bucket['risk'])} open deal{'s' if len(bucket['risk']) != 1 else ''} "
                        f"in trouble ({', '.join(bucket['risk'])}). Clear overdue promises and answer the open "
                        "objection before booking another broad meeting."
                    ),
                }
            )
        elif bucket["lost"] > bucket["won"]:
            coaching.append(
                {
                    "owner": owner,
                    "suggestion": (
                        f"{owner}'s closed record is heavier on losses. Review the failed responses on those "
                        "accounts before the next proposal goes out."
                    ),
                }
            )
        elif bucket["won"] and not bucket["lost"]:
            coaching.append(
                {
                    "owner": owner,
                    "suggestion": (
                        f"{owner}'s wins share an early economic buyer and a small pilot. Have them review one "
                        "live deal that is missing either."
                    ),
                }
            )

    return {
        "win_reasons": win_reasons or ["Not enough closed-won memory yet."],
        "loss_reasons": loss_reasons or ["Not enough closed-lost memory yet."],
        "coaching": coaching,
        "reps": list(by_owner.values()),
        "open_deals": len(open_deals),
        "sample": len(deals),
    }
