"""Priority scoring, and the sentence that justifies it.

Two rules shape this, and the first is non-negotiable:

**Severity is a hard tier, not a weight.** Everything else - blast radius,
report count, upvotes, age - reorders issues *within* a severity band and can
never lift one band above another. A missing manhole cover with two reports must
outrank a garbage pile with two hundred, forever. The source architecture called
for this and it is the difference between prioritisation people trust and a
popularity contest with extra steps.

**Every term is retained.** The explanation is rendered from the same numbers
that produced the score, so it cannot drift from it and needs no model. See
app/graph/blast_radius.py for the same argument applied to the graph.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime

from app.db.enums import SEVERITY_RANK, Severity

#: Each severity tier occupies its own band. Nothing below can reach into it.
_TIER_WIDTH = 1000.0

#: Blast radius observed on a seeded ward tops out around 4. Used only to map
#: the raw score into 0-1; a larger city shifts this without changing ordering.
_BLAST_REFERENCE = 4.0

WEIGHTS = {
    "blast_radius": 0.42,
    "reports": 0.18,
    "upvotes": 0.12,
    "age": 0.18,
    "recurrence": 0.10,
}

#: An issue reaches full age pressure after this long. Time-decay urgency: a
#: ticket that sits untouched climbs rather than going stale in a queue.
_AGE_SATURATION_DAYS = 14.0


@dataclass
class Term:
    key: str
    label: str
    value: float
    weight: float
    contribution: float


@dataclass
class Priority:
    score: float
    severity: Severity
    terms: list[Term] = field(default_factory=list)
    reason: str = ""

    def as_dicts(self) -> list[dict]:
        return [
            {
                "key": t.key,
                "label": t.label,
                "value": round(t.value, 4),
                "weight": t.weight,
                "contribution": round(t.contribution, 4),
            }
            for t in self.terms
        ]


def _saturating(value: float, half: float) -> float:
    """Map an unbounded count into 0-1, with diminishing returns.

    The tenth report on one problem tells us far less than the second did, and a
    linear count would let a single loud street dominate the ward.
    """
    return value / (value + half) if value > 0 else 0.0


def compute(
    *,
    severity: Severity,
    blast_radius: float,
    people_affected: int,
    downstream_nodes: int,
    report_count: int,
    upvote_count: int,
    verified_ratio: float,
    first_seen_at: datetime | None,
    is_recurring: bool,
    blast_explanation: str = "",
    now: datetime | None = None,
) -> Priority:
    current = now or datetime.now(UTC)

    age_days = 0.0
    if first_seen_at is not None:
        reference = first_seen_at
        if reference.tzinfo is None:
            reference = reference.replace(tzinfo=UTC)
        age_days = max(0.0, (current - reference).total_seconds() / 86400)

    # Verified reporters weigh more; anonymous upvotes still count, just less.
    weighted_upvotes = upvote_count * (0.6 + 0.4 * max(0.0, min(1.0, verified_ratio)))

    terms = [
        Term(
            "blast_radius",
            "Downstream impact",
            min(1.0, blast_radius / _BLAST_REFERENCE),
            WEIGHTS["blast_radius"],
            0.0,
        ),
        Term(
            "reports", "People reporting", _saturating(report_count, 3.0), WEIGHTS["reports"], 0.0
        ),
        Term(
            "upvotes", "Confirmations", _saturating(weighted_upvotes, 8.0), WEIGHTS["upvotes"], 0.0
        ),
        Term("age", "Time open", min(1.0, age_days / _AGE_SATURATION_DAYS), WEIGHTS["age"], 0.0),
        Term(
            "recurrence", "Repeat failure", 1.0 if is_recurring else 0.0, WEIGHTS["recurrence"], 0.0
        ),
    ]
    for term in terms:
        term.contribution = term.value * term.weight

    within_tier = sum(t.contribution for t in terms)  # 0-1
    tier = SEVERITY_RANK[severity]
    score = round(tier * _TIER_WIDTH + within_tier * (_TIER_WIDTH - 1), 2)

    return Priority(
        score=score,
        severity=severity,
        terms=terms,
        reason=explain(
            severity=severity,
            terms=terms,
            age_days=age_days,
            report_count=report_count,
            people_affected=people_affected,
            downstream_nodes=downstream_nodes,
            is_recurring=is_recurring,
            blast_explanation=blast_explanation,
        ),
    )


def explain(
    *,
    severity: Severity,
    terms: list[Term],
    age_days: float,
    report_count: int,
    people_affected: int,
    downstream_nodes: int,
    is_recurring: bool,
    blast_explanation: str = "",
) -> str:
    """A sentence a ward officer could read aloud in a council meeting.

    Leads with severity because that is what actually decides the band, then
    names the one or two terms doing the most work. Listing all five would be
    honest and unreadable; naming the top contributors is both.
    """
    ranked = sorted(terms, key=lambda t: t.contribution, reverse=True)
    drivers = [t for t in ranked if t.contribution > 0.02][:2]

    parts: list[str] = [f"{severity.value.capitalize()} severity"]

    for term in drivers:
        if term.key == "blast_radius" and downstream_nodes:
            detail = f"{downstream_nodes} downstream asset{'s' if downstream_nodes != 1 else ''}"
            if people_affected >= 100:
                detail += f" and about {_short(people_affected)} people"
            parts.append(f"affects {detail}")
        elif term.key == "reports" and report_count > 1:
            parts.append(f"{report_count} separate reports")
        elif term.key == "upvotes":
            parts.append("confirmed by neighbours")
        elif term.key == "age" and age_days >= 1:
            parts.append(f"open {int(age_days)} day{'s' if int(age_days) != 1 else ''}")
        elif term.key == "recurrence" and is_recurring:
            parts.append("repeatedly repaired at the same spot")

    if is_recurring and not any("repeatedly" in p for p in parts):
        parts.append("a repeat failure")

    sentence = "; ".join(parts) + "."
    if blast_explanation and downstream_nodes:
        sentence += f" {blast_explanation}"
    return sentence


def _short(n: int) -> str:
    if n >= 10_000:
        return f"{round(n / 1000):,}k"
    if n >= 1_000:
        return f"{n / 1000:.1f}k".replace(".0k", "k")
    return str(int(round(n, -1)))
