"""Guided account used by the Memory Lab.

Each step adds facts with anchor phrases that later steps never repeat.
Coverage is the share of earlier anchors present in the brief. A brief that
only sees the latest meeting should miss them. A brief that recalls the bank
should keep them.
"""

DEMO_CUSTOMER_ID = "cust_sable"
DEMO_DEAL_ID = "deal_sable"

DEMO_SCRIPT = [
    {
        "title": "Discovery with Elena Voss",
        "stage": "discovery",
        "channel": "meeting",
        "direction": "outbound",
        "outcome": "held",
        "occurred_at": "2026-11-04T15:00:00",
        "body": (
            "Discovery with Elena Voss, COO of Sable Robotics. The plant team is missing "
            "forecast accuracy on component deliveries, and that miss becomes expedite freight. "
            "She set the commercial envelope under $300k for this fiscal year. Elena asked for "
            "short emails and said slide decks slow her down. She is the champion and will bring "
            "finance in only after the workflow is credible."
        ),
        "stakeholders": [
            {
                "name": "Elena Voss",
                "title": "COO",
                "role": "champion",
                "influence": 5,
                "sentiment": "positive",
                "communication_style": "Short emails, no slide decks",
            }
        ],
        "commitments": [],
        "objections": [],
        "mentions": [],
        "anchors": ["under $300k", "forecast accuracy", "short emails", "slide decks"],
    },
    {
        "title": "Technical review with Omar Idris",
        "stage": "evaluation",
        "channel": "meeting",
        "direction": "outbound",
        "outcome": "held",
        "occurred_at": "2026-11-18T16:30:00",
        "body": (
            "Omar Idris, head of IT, walked through an 11-month onboarding with Lattice and "
            "will not sponsor a repeat. He will support a plant-level pilot and nothing wider. "
            "He was explicit that they will not rip out Salesforce this year. A security review "
            "has to pass before any plant goes live."
        ),
        "stakeholders": [
            {
                "name": "Omar Idris",
                "title": "Head of IT",
                "role": "blocker",
                "influence": 4,
                "sentiment": "negative",
                "communication_style": "Security first, allergic to long rollouts",
            }
        ],
        "commitments": [
            {
                "owner": "us",
                "text": "Send the plant-level pilot plan and security packet",
                "due": "2026-11-25T00:00:00",
            }
        ],
        "objections": [
            {
                "theme": "implementation_time",
                "statement": "We will not survive another 11-month onboarding.",
                "outcome": "pending",
                "response_used": "Offer a plant-level pilot with a fixed first go-live, not a full cutover.",
            }
        ],
        "mentions": [
            {
                "competitor": "Lattice",
                "outcome": "open",
                "context": "Omar cited an 11-month Lattice onboarding as the reason he will block a big-bang rollout.",
            }
        ],
        "anchors": ["11-month onboarding", "plant-level pilot", "rip out Salesforce"],
    },
    {
        "title": "Commercial session with finance",
        "stage": "proposal",
        "channel": "meeting",
        "direction": "outbound",
        "outcome": "held",
        "occurred_at": "2026-12-02T14:00:00",
        "body": (
            "Elena brought Ruth Adler, CFO, into a commercial working session. Ruth will look "
            "at the pilot only if payback lands inside two quarters. Lattice has put a 20% discount "
            "on the table. Elena committed to send security docs by Friday. Omar is still against "
            "a full cutover, and Ruth will not fund one."
        ),
        "stakeholders": [
            {
                "name": "Ruth Adler",
                "title": "CFO",
                "role": "economic_buyer",
                "influence": 5,
                "sentiment": "cautious",
                "communication_style": "Payback math before product features",
            }
        ],
        "commitments": [
            {
                "owner": "customer",
                "text": "Send security docs by Friday",
                "due": "2026-12-05T00:00:00",
            }
        ],
        "objections": [
            {
                "theme": "price",
                "statement": "Show payback inside two quarters or finance will not fund the pilot.",
                "outcome": "pending",
                "response_used": "Build the payback model on the pilot scope only, and do not chase the 20% discount.",
            }
        ],
        "mentions": [
            {
                "competitor": "Lattice",
                "outcome": "open",
                "context": "Lattice offered a 20% discount during the commercial session.",
            }
        ],
        "anchors": ["two quarters", "security docs by Friday", "20% discount"],
    },
    {
        "title": "Thursday session cancelled",
        "stage": "proposal",
        "channel": "meeting",
        "direction": "inbound",
        "outcome": "cancelled",
        "occurred_at": "2026-12-15T09:10:00",
        "body": (
            "Elena cancelled Thursday's working session. The board review moved into January, "
            "and she has not answered the last two notes. Omar sent a Lattice comparison sheet "
            "and asked for the SSO position in writing."
        ),
        "stakeholders": [],
        "commitments": [],
        "objections": [
            {
                "theme": "timing",
                "statement": "The board review moved, and the working session was cancelled.",
                "outcome": "pending",
                "response_used": "Shrink the next ask to a written SSO note plus one new date with Elena.",
            }
        ],
        "mentions": [
            {
                "competitor": "Lattice",
                "outcome": "open",
                "context": "After the cancellation Omar asked for a written SSO comparison against Lattice.",
            }
        ],
        "anchors": ["board review moved"],
    },
]
