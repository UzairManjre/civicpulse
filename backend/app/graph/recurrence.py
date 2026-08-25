"""Recurrence flagging: the same place fixed over and over.

This replaces the predictive spread modelling the source documents proposed.
That would have needed historical propagation data nobody has, so any forecast
would have been a curve fitted to our own seed data - and the first question a
reviewer asks is what it was trained on.

Recurrence delivers the same argument ("stop patching, fix the cause") from real
system history: if a node has been resolved N times in M months, the repairs are
not working and the asset needs redesign rather than another patch. Every number
is a count of rows that actually exist.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import settings
from app.db.enums import IssueStatus
from app.db.models import InfraNode, Issue


@dataclass
class Recurrence:
    node_id: uuid.UUID
    node_name: str
    resolved_count: int
    window_months: int
    first_resolved_at: datetime | None
    last_resolved_at: datetime | None
    is_recurring: bool
    explanation: str


def _window_start(months: int) -> datetime:
    return datetime.now(UTC) - timedelta(days=30 * months)


def for_node(
    db: Session,
    node_id: uuid.UUID,
    *,
    window_months: int | None = None,
    threshold: int | None = None,
) -> Recurrence:
    months = window_months or settings.recurrence_window_months
    limit = threshold or settings.recurrence_count_threshold

    row = db.execute(
        select(
            func.count(Issue.id),
            func.min(Issue.resolved_at),
            func.max(Issue.resolved_at),
            InfraNode.name,
        )
        .join(InfraNode, InfraNode.id == Issue.node_id)
        .where(
            Issue.node_id == node_id,
            Issue.status.in_([IssueStatus.RESOLVED, IssueStatus.VERIFIED]),
            Issue.resolved_at.is_not(None),
            Issue.resolved_at >= _window_start(months),
        )
        .group_by(InfraNode.name)
    ).first()

    if row is None:
        name = db.execute(select(InfraNode.name).where(InfraNode.id == node_id)).scalar()
        return Recurrence(
            node_id=node_id,
            node_name=name or "Unknown asset",
            resolved_count=0,
            window_months=months,
            first_resolved_at=None,
            last_resolved_at=None,
            is_recurring=False,
            explanation="No repair history at this location in the current window.",
        )

    count, first, last, name = row
    recurring = count >= limit

    if recurring:
        explanation = (
            f"{name} has been repaired {count} times in the last {months} months. "
            f"Repeated repairs at one location point to a systemic fault - this "
            f"needs redesign, not another patch."
        )
    elif count:
        explanation = f"{name} has been repaired {count} time(s) in the last {months} months."
    else:
        explanation = "No repair history at this location in the current window."

    return Recurrence(
        node_id=node_id,
        node_name=name,
        resolved_count=count,
        window_months=months,
        first_resolved_at=first,
        last_resolved_at=last,
        is_recurring=recurring,
        explanation=explanation,
    )


def recurring_nodes(
    db: Session,
    *,
    ward_id: uuid.UUID | None = None,
    window_months: int | None = None,
    threshold: int | None = None,
) -> list[Recurrence]:
    """Every node over the recurrence threshold, worst first."""
    months = window_months or settings.recurrence_window_months
    limit = threshold or settings.recurrence_count_threshold

    stmt = (
        select(Issue.node_id, func.count(Issue.id).label("n"))
        .where(
            Issue.node_id.is_not(None),
            Issue.status.in_([IssueStatus.RESOLVED, IssueStatus.VERIFIED]),
            Issue.resolved_at.is_not(None),
            Issue.resolved_at >= _window_start(months),
        )
        .group_by(Issue.node_id)
        .having(func.count(Issue.id) >= limit)
        .order_by(func.count(Issue.id).desc())
    )
    if ward_id:
        stmt = stmt.where(Issue.ward_id == ward_id)

    return [
        for_node(db, node_id, window_months=months, threshold=limit)
        for node_id, _ in db.execute(stmt).all()
    ]
