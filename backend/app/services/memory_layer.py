"""Memory substrate.

Local banks always retain, embed, and recall. When Hindsight is configured,
the same facts are retained there and recall/reflect results are merged in.
Qdrant, when configured, stores the same vectors for production search.
"""

from __future__ import annotations

import hashlib
import math
import re
from datetime import datetime

import httpx

from app.config import get_settings

TOKEN = re.compile(r"[a-z0-9$%']+")
TRIGGERS = (
    "prefer",
    "budget",
    "object",
    "concern",
    "competitor",
    "decision",
    "timeline",
    "champion",
    "cfo",
    "cancel",
    "commit",
    "pilot",
    "price",
    "security",
    "integration",
    "payback",
    "soc2",
    "sso",
    "discount",
    "deck",
    "email",
    "roadmap",
    "salesforce",
    "quiet",
    "slipped",
    "blocker",
)

RUNTIME = {
    "hindsight": "disabled",
    "hindsight_detail": "Set HINDSIGHT_BASE_URL to connect a memory bank.",
    "qdrant": "disabled",
    "qdrant_detail": "Set QDRANT_URL to mirror vectors into Qdrant.",
    "llm": "deterministic",
    "llm_detail": "Agents use grounded templates until an OpenAI-compatible key is set.",
}


def embed(text: str, dim: int | None = None) -> list[float]:
    settings = get_settings()
    size = dim or settings.vector_size
    vec = [0.0] * size
    tokens = TOKEN.findall((text or "").lower())
    if not tokens:
        return vec
    for token in tokens:
        digest = int(hashlib.sha256(token.encode()).hexdigest(), 16)
        vec[digest % size] += 1.0 if (digest // size) % 2 == 0 else -1.0
    for left, right in zip(tokens, tokens[1:]):
        digest = int(hashlib.sha256(f"{left}_{right}".encode()).hexdigest(), 16)
        vec[digest % size] += 0.55 if (digest // size) % 2 == 0 else -0.55
    norm = math.sqrt(sum(value * value for value in vec)) or 1.0
    return [value / norm for value in vec]


def cosine(left: list[float], right: list[float]) -> float:
    if not left or not right:
        return 0.0
    return float(sum(a * b for a, b in zip(left, right)))


def lexical(query: str, text: str) -> float:
    q_tokens = set(TOKEN.findall((query or "").lower()))
    if not q_tokens:
        return 0.0
    t_tokens = set(TOKEN.findall((text or "").lower()))
    return len(q_tokens & t_tokens) / len(q_tokens)


def sentiment_of(text: str, outcome: str) -> str:
    if outcome == "cancelled":
        return "negative"
    low = (text or "").lower()
    positive = ("agreed", "love", "excited", "champion", "approved", "win", "pilot")
    negative = ("cancel", "concern", "delay", "quiet", "blocker", "expensive", "slipped", "lost", "no reply", "not answered")
    pos = sum(word in low for word in positive)
    neg = sum(word in low for word in negative)
    if outcome == "no_reply":
        neg += 1
    if pos > neg:
        return "positive"
    if neg > pos:
        return "negative"
    if pos and neg:
        return "mixed"
    return "neutral"


def extract_facts(text: str) -> list[str]:
    sentences = [part.strip() for part in re.split(r"(?<=[.!?])\s+", (text or "").strip()) if part.strip()]
    facts = []
    for sentence in sentences:
        low = sentence.lower()
        has_number = bool(re.search(r"\$\d|\d+\s*(k|month|months|day|days|%)", low))
        if any(trigger in low for trigger in TRIGGERS) or has_number:
            facts.append(sentence)
    if not facts and text.strip():
        facts.append(text.strip()[:480])
    return facts[:8]


def entities_in(text: str) -> list[str]:
    found = []
    for name in ("Nimbus CRM", "Nimbus", "Lattice", "Salesforce"):
        if name.lower() in (text or "").lower() and name not in found:
            found.append(name)
    return found


def _hindsight_headers() -> dict[str, str]:
    settings = get_settings()
    headers = {"Content-Type": "application/json"}
    if settings.hindsight_api_key.strip():
        headers["Authorization"] = f"Bearer {settings.hindsight_api_key.strip()}"
    return headers


def _client() -> httpx.Client:
    return httpx.Client(timeout=httpx.Timeout(12.0, connect=1.5))


def ping_dependencies() -> dict:
    settings = get_settings()
    RUNTIME["llm"] = "connected" if settings.llm_enabled else "deterministic"
    RUNTIME["llm_detail"] = (
        f"{settings.resolved_llm_model} via {settings.resolved_llm_base_url}"
        if settings.llm_enabled
        else "Agents use grounded templates until an OpenAI-compatible key is set."
    )
    if not settings.hindsight_enabled:
        RUNTIME["hindsight"] = "local-bank"
        RUNTIME["hindsight_detail"] = "Local memory bank is active. Set HINDSIGHT_BASE_URL to use Hindsight retain, recall, and reflect."
    else:
        base = settings.hindsight_base_url.rstrip("/")
        try:
            with _client() as client:
                response = client.get(f"{base}/health", headers=_hindsight_headers())
            if response.status_code < 500:
                RUNTIME["hindsight"] = "connected"
                RUNTIME["hindsight_detail"] = base
            else:
                RUNTIME["hindsight"] = "unreachable"
                RUNTIME["hindsight_detail"] = f"Health returned {response.status_code}. Local bank is still recording."
        except httpx.HTTPError as exc:
            RUNTIME["hindsight"] = "unreachable"
            RUNTIME["hindsight_detail"] = f"{exc}. Local bank is still recording."

    if not settings.qdrant_enabled:
        RUNTIME["qdrant"] = "in-process"
        RUNTIME["qdrant_detail"] = "Vectors live on each memory row. Set QDRANT_URL to mirror them."
    else:
        try:
            ensure_qdrant_collection()
            RUNTIME["qdrant"] = "connected"
            RUNTIME["qdrant_detail"] = settings.qdrant_url.rstrip("/")
        except httpx.HTTPError as exc:
            RUNTIME["qdrant"] = "unreachable"
            RUNTIME["qdrant_detail"] = str(exc)
    return dict(RUNTIME)


def ensure_qdrant_collection() -> None:
    settings = get_settings()
    if not settings.qdrant_enabled:
        return
    base = settings.qdrant_url.rstrip("/")
    with _client() as client:
        existing = client.get(f"{base}/collections/dealmind_memories")
        if existing.status_code == 200:
            return
        created = client.put(
            f"{base}/collections/dealmind_memories",
            json={"vectors": {"size": settings.vector_size, "distance": "Cosine"}},
        )
        created.raise_for_status()


def upsert_qdrant(memory_id: str, vector: list[float], customer_id: str) -> None:
    settings = get_settings()
    if not settings.qdrant_enabled:
        return
    base = settings.qdrant_url.rstrip("/")
    try:
        with _client() as client:
            response = client.put(
                f"{base}/collections/dealmind_memories/points",
                json={
                    "points": [
                        {
                            "id": memory_id,
                            "vector": vector,
                            "payload": {"customer_id": customer_id, "memory_id": memory_id},
                        }
                    ]
                },
            )
            if response.status_code >= 400:
                RUNTIME["qdrant_detail"] = response.text[:240]
    except httpx.HTTPError as exc:
        RUNTIME["qdrant"] = "unreachable"
        RUNTIME["qdrant_detail"] = str(exc)


def configure_bank(bank_id: str, name: str) -> None:
    settings = get_settings()
    if not settings.hindsight_enabled:
        return
    base = settings.hindsight_base_url.rstrip("/")
    prefix = settings.hindsight_api_prefix.rstrip("/")
    body = {
        "name": name,
        "background": (
            "This bank belongs to a live revenue account. Retain customer preferences, "
            "objections, budgets, stakeholders, competitor mentions, commitments, "
            "decision timelines, and communication style. Ignore small talk."
        ),
        "disposition": {"skepticism": 2, "literalism": 4, "empathy": 4},
    }
    url = f"{base}{prefix}/banks/{bank_id}"
    try:
        with _client() as client:
            response = client.put(url, headers=_hindsight_headers(), json=body)
            if response.status_code in (404, 405):
                client.post(f"{base}{prefix}/banks", headers=_hindsight_headers(), json={"bank_id": bank_id, **body})
    except httpx.HTTPError:
        return


def retain_remote(bank_id: str, items: list[dict]) -> bool:
    settings = get_settings()
    if not settings.hindsight_enabled or not items:
        return False
    base = settings.hindsight_base_url.rstrip("/")
    prefix = settings.hindsight_api_prefix.rstrip("/")
    payload_items = []
    for item in items:
        payload_items.append(
            {
                "content": item["content"],
                "context": item.get("context") or "sales_interaction",
                "timestamp": item.get("timestamp") or datetime.utcnow().isoformat() + "Z",
                "metadata": {key: str(value) for key, value in (item.get("metadata") or {}).items()},
            }
        )
    try:
        with _client() as client:
            response = client.post(
                f"{base}{prefix}/banks/{bank_id}/memories",
                headers=_hindsight_headers(),
                json={"items": payload_items, "async": False},
            )
        if response.status_code < 300:
            RUNTIME["hindsight"] = "connected"
            return True
        RUNTIME["hindsight_detail"] = response.text[:240]
        return False
    except httpx.HTTPError as exc:
        RUNTIME["hindsight"] = "unreachable"
        RUNTIME["hindsight_detail"] = str(exc)
        return False


def recall_remote(bank_id: str, query: str) -> list[dict]:
    settings = get_settings()
    if not settings.hindsight_enabled:
        return []
    base = settings.hindsight_base_url.rstrip("/")
    prefix = settings.hindsight_api_prefix.rstrip("/")
    try:
        with _client() as client:
            response = client.post(
                f"{base}{prefix}/banks/{bank_id}/memories/recall",
                headers=_hindsight_headers(),
                json={"query": query, "budget": "mid", "max_tokens": 1800},
            )
        if response.status_code >= 300:
            return []
        data = response.json()
        results = []
        for item in data.get("results") or []:
            text = item.get("text") or item.get("content") or ""
            if text:
                results.append(
                    {
                        "id": item.get("id") or "",
                        "content": text,
                        "memory_type": item.get("type") or "world",
                        "context": item.get("context") or "hindsight",
                        "source": "hindsight",
                    }
                )
        RUNTIME["hindsight"] = "connected"
        return results
    except (httpx.HTTPError, ValueError):
        return []


def reflect_remote(bank_id: str, query: str, context: str) -> str:
    settings = get_settings()
    if not settings.hindsight_enabled:
        return ""
    base = settings.hindsight_base_url.rstrip("/")
    prefix = settings.hindsight_api_prefix.rstrip("/")
    try:
        with _client() as client:
            response = client.post(
                f"{base}{prefix}/banks/{bank_id}/reflect",
                headers=_hindsight_headers(),
                json={"query": query, "context": context, "budget": "mid"},
            )
        if response.status_code >= 300:
            return ""
        RUNTIME["hindsight"] = "connected"
        return (response.json().get("text") or "").strip()
    except (httpx.HTTPError, ValueError):
        return ""
