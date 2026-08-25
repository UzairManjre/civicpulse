"""What-if fix simulation.

Turns "which of these should we fix first?" from a gut call into arithmetic:
remove the candidate nodes from the graph, recompute the ward's total
bottleneck score, and report the delta.

Cheap only because the graph already exists - which is the argument for having
built it inside the MVP rather than deferring it. The whole simulation is two
traversals and a subtraction.

Deliberately *not* a prediction. It does not forecast what will break next; it
states what is currently downstream of a fault and what stops being downstream
once that fault is cleared. Everything it reports is derived from present state,
so there is no training data to defend.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.enums import OPEN_ISSUE_STATUSES, RootCauseVerdict
from app.db.models import Issue
from app.graph import blast_radius as br


@dataclass
class WhatIfResult:
    baseline_score: float
    projected_score: float
    reduction: float
    reduction_pct: float
    issues_cleared: int
    people_relieved: int
    explanation: str


def faulted_node_ids(db: Session, ward_id: uuid.UUID | None = None) -> set[uuid.UUID]:
    """The current fault set.

    Two sources, and the second one matters more than it looks:

    1. Nodes carrying an open issue - where the complaints landed.
    2. Nodes a *confirmed* root cause blames - where the fault actually is.

    Without (2) the model can only reason about symptoms. Complaints arrive on
    the road surface while the broken asset is the drain beneath it, so a
    simulation restricted to ticketed nodes would report that fixing the drain
    achieves nothing. An unconfirmed hypothesis is excluded on purpose: a 7B
    model's guess must not move the ward's priority order until a human agrees
    with it.
    """
    open_nodes = select(Issue.node_id).where(
        Issue.status.in_(OPEN_ISSUE_STATUSES), Issue.node_id.is_not(None)
    )
    cause_nodes = select(Issue.root_cause_node_id).where(
        Issue.status.in_(OPEN_ISSUE_STATUSES),
        Issue.root_cause_node_id.is_not(None),
        Issue.root_cause_verdict == RootCauseVerdict.CONFIRMED,
    )
    if ward_id:
        open_nodes = open_nodes.where(Issue.ward_id == ward_id)
        cause_nodes = cause_nodes.where(Issue.ward_id == ward_id)

    ids = {row[0] for row in db.execute(open_nodes).all()}
    ids |= {row[0] for row in db.execute(cause_nodes).all()}
    return ids


def ward_bottleneck_score(
    db: Session,
    *,
    ward_id: uuid.UUID | None = None,
    excluded_ids: list[uuid.UUID] | None = None,
) -> tuple[float, int]:
    """Total blast radius across every currently faulted node.

    Excluded nodes are dropped both as origins (they are fixed, so they radiate
    nothing) and as destinations (they no longer degrade), which is what makes
    the delta meaningful rather than cosmetic.
    """
    excluded = set(excluded_ids or [])
    total_score = 0.0
    total_people = 0
    for node_id in faulted_node_ids(db, ward_id):
        if node_id in excluded:
            continue
        result = br.compute(db, node_id, excluded_ids=list(excluded) or None)
        total_score += result.score
        total_people += result.people_affected
    return round(total_score, 4), total_people


def simulate(
    db: Session,
    node_ids: list[uuid.UUID],
    *,
    ward_id: uuid.UUID | None = None,
) -> WhatIfResult:
    baseline_score, baseline_people = ward_bottleneck_score(db, ward_id=ward_id)
    projected_score, projected_people = ward_bottleneck_score(
        db, ward_id=ward_id, excluded_ids=node_ids
    )

    reduction = round(baseline_score - projected_score, 4)
    pct = round((reduction / baseline_score * 100) if baseline_score else 0.0, 1)

    cleared = db.execute(
        select(Issue.id).where(Issue.status.in_(OPEN_ISSUE_STATUSES), Issue.node_id.in_(node_ids))
    ).all()

    faulted = faulted_node_ids(db, ward_id)
    not_faulted = [n for n in node_ids if n not in faulted]

    names = _node_names(db, node_ids)
    subject = names[0] if len(names) == 1 else f"{len(names)} assets"

    if not_faulted and reduction == 0:
        # Silence here would read as a broken feature. Say why it is zero.
        idle = _node_names(db, not_faulted)
        return WhatIfResult(
            baseline_score=baseline_score,
            projected_score=projected_score,
            reduction=0.0,
            reduction_pct=0.0,
            issues_cleared=len(cleared),
            people_relieved=0,
            explanation=(
                f"{_join_names(idle)} is not currently causing anything: no open issue "
                f"sits on it and no confirmed root cause blames it. Confirm a root cause "
                f"pointing at it and this simulation will have something to remove."
            ),
        )

    explanation = (
        f"Fixing {subject} removes {pct}% of the ward's current bottleneck score "
        f"({baseline_score:.2f} to {projected_score:.2f}) and closes "
        f"{len(cleared)} open issue(s)."
    )
    if baseline_people - projected_people >= 100:
        explanation += (
            f" Around {br._people(baseline_people - projected_people)} fewer people "
            f"downstream of an active fault."
        )

    return WhatIfResult(
        baseline_score=baseline_score,
        projected_score=projected_score,
        reduction=reduction,
        reduction_pct=pct,
        issues_cleared=len(cleared),
        people_relieved=max(0, baseline_people - projected_people),
        explanation=explanation,
    )


def _join_names(names: list[str]) -> str:
    if not names:
        return "That asset"
    if len(names) == 1:
        return names[0]
    return ", ".join(names[:-1]) + f" and {names[-1]}"


def _node_names(db: Session, node_ids: list[uuid.UUID]) -> list[str]:
    from app.db.models import InfraNode

    return [
        row[0] for row in db.execute(select(InfraNode.name).where(InfraNode.id.in_(node_ids))).all()
    ]
