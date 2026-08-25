"""Blast radius: how much damage one faulted node is actually causing.

The explanation here is generated from the same traversal that produced the
number - it is arithmetic rendered as a sentence, not prose written about a
result. That is deliberate. Asking a model to explain a score it did not compute
produces fluent, occasionally wrong text, and a wrong explanation of a correct
score is worse than no explanation at all when the entire pitch rests on
explainable prioritisation. It is also instant, free, and works offline.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field

from sqlalchemy.orm import Session

from app.graph.traversal import ReachedNode, downstream

#: Human labels for node types, singular and plural.
_TYPE_LABELS: dict[str, tuple[str, str]] = {
    "junction": ("junction", "junctions"),
    "road_segment": ("road", "roads"),
    "drain": ("storm drain", "storm drains"),
    "water_main": ("water main", "water mains"),
    "power_feeder": ("power feeder", "power feeders"),
    "transit_stop": ("transit stop", "transit stops"),
    "streetlight": ("streetlight run", "streetlight runs"),
    "facility": ("facility", "facilities"),
}

#: Order used when listing affected asset types, most consequential first, so
#: the sentence leads with what a reader cares about.
_TYPE_ORDER = [
    "transit_stop",
    "junction",
    "road_segment",
    "power_feeder",
    "water_main",
    "drain",
    "streetlight",
    "facility",
]


@dataclass
class BlastRadius:
    origin_id: uuid.UUID
    score: float
    people_affected: int
    downstream_nodes: int
    reached: list[ReachedNode] = field(default_factory=list)
    explanation: str = ""

    @property
    def is_empty(self) -> bool:
        return self.downstream_nodes == 0


def compute(
    db: Session,
    origin_id: uuid.UUID,
    *,
    excluded_ids: list[uuid.UUID] | None = None,
    max_hops: int | None = None,
) -> BlastRadius:
    reached = downstream(db, origin_id, max_hops=max_hops, excluded_ids=excluded_ids)
    return from_reached(origin_id, reached)


def from_reached(origin_id: uuid.UUID, reached: list[ReachedNode]) -> BlastRadius:
    """Score a traversal result. Split out so tests can supply a fixture set."""
    score = sum(n.weight * n.criticality for n in reached)
    people = sum(n.weight * n.population_served for n in reached)
    return BlastRadius(
        origin_id=origin_id,
        score=round(score, 4),
        people_affected=int(round(people)),
        downstream_nodes=len(reached),
        reached=reached,
        explanation=explain(reached, int(round(people))),
    )


def explain(reached: list[ReachedNode], people_affected: int) -> str:
    """One sentence naming what is actually downstream.

    Counts come straight from the traversal, so the sentence cannot drift from
    the score it accompanies.
    """
    if not reached:
        return "Nothing else on the network depends on this asset."

    counts: dict[str, int] = {}
    for node in reached:
        counts[node.type] = counts.get(node.type, 0) + 1

    parts: list[str] = []
    for node_type in _TYPE_ORDER:
        n = counts.get(node_type)
        if not n:
            continue
        singular, plural = _TYPE_LABELS.get(node_type, (node_type, node_type + "s"))
        parts.append(f"{n} {singular if n == 1 else plural}")
    for node_type, n in counts.items():
        if node_type not in _TYPE_ORDER:
            parts.append(f"{n} {node_type}")

    listed = _join(parts)
    sentence = f"Affects {listed} downstream"

    # Name the single most-affected asset - "a BRTS stop" is abstract, "the
    # BRTS stop on RC Dutt Road" is something an officer can picture.
    strongest = max(reached, key=lambda n: n.weight * n.criticality)
    if strongest.weight >= 0.25:
        sentence += f", worst hit being {strongest.name}"

    if people_affected >= 100:
        sentence += f"; roughly {_people(people_affected)} people affected"

    return sentence + "."


def _join(parts: list[str]) -> str:
    if len(parts) == 1:
        return parts[0]
    if len(parts) == 2:
        return f"{parts[0]} and {parts[1]}"
    return ", ".join(parts[:-1]) + f" and {parts[-1]}"


def _people(n: int) -> str:
    """Round hard. A precise-looking estimate invites a precision argument the
    underlying data cannot win."""
    if n >= 10_000:
        return f"{round(n / 1000):,}k"
    if n >= 1_000:
        return f"{n / 1000:.1f}k".replace(".0k", "k")
    return str(int(round(n, -1)))
