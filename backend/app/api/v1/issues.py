"""Ward Pulse and issue detail.

The list endpoint is the staff home screen. Its default order is priority, and
priority is blast-radius led - opening the console should already show the
highest-impact problem at the top, with the reason on the row. A ranked list
whose ranking needs a click to explain is a ranked list nobody trusts.
"""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import Select, func, or_, select
from sqlalchemy.orm import Session

from app.api.v1 import schemas as s
from app.api.v1 import serializers as ser
from app.db.enums import OPEN_ISSUE_STATUSES, IssueStatus, Severity
from app.db.models import Issue
from app.db.session import get_db

router = APIRouter(prefix="/issues", tags=["issues"])


def _apply_filters(
    stmt: Select,
    *,
    status: list[IssueStatus] | None,
    category: list[str] | None,
    severity: list[Severity] | None,
    ward_id: uuid.UUID | None,
    department_id: uuid.UUID | None,
    is_recurring: bool | None,
    q: str | None,
    open_only: bool,
) -> Select:
    if open_only:
        stmt = stmt.where(Issue.status.in_(OPEN_ISSUE_STATUSES))
    if status:
        stmt = stmt.where(Issue.status.in_(status))
    if category:
        stmt = stmt.where(Issue.category.in_(category))
    if severity:
        stmt = stmt.where(Issue.severity.in_(severity))
    if ward_id:
        stmt = stmt.where(Issue.ward_id == ward_id)
    if department_id:
        stmt = stmt.where(Issue.department_id == department_id)
    if is_recurring is not None:
        stmt = stmt.where(Issue.is_recurring.is_(is_recurring))
    if q:
        # Location-first search: staff look for a street, not a reference number,
        # though the reference still resolves for anyone reading one off a phone.
        like = f"%{q.strip()}%"
        stmt = stmt.where(
            or_(Issue.title.ilike(like), Issue.reference.ilike(like), Issue.category.ilike(like))
        )
    return stmt


_SORTS = {
    "priority": Issue.priority_score.desc(),
    "newest": Issue.first_seen_at.desc(),
    "oldest": Issue.first_seen_at.asc(),
    "sla": Issue.sla_deadline.asc(),
}


@router.get("", response_model=s.Page[s.IssueRowOut])
def list_issues(
    db: Session = Depends(get_db),
    status: list[IssueStatus] | None = Query(None),
    category: list[str] | None = Query(None),
    severity: list[Severity] | None = Query(None),
    ward_id: uuid.UUID | None = None,
    department_id: uuid.UUID | None = None,
    is_recurring: bool | None = None,
    q: str | None = None,
    sort: str = Query("priority"),
    open_only: bool = Query(True, description="Hide verified/closed issues"),
    limit: int = Query(50, le=200),
    offset: int = Query(0, ge=0),
) -> s.Page[s.IssueRowOut]:
    filters = dict(
        status=status,
        category=category,
        severity=severity,
        ward_id=ward_id,
        department_id=department_id,
        is_recurring=is_recurring,
        q=q,
        open_only=open_only,
    )

    total = db.execute(_apply_filters(select(func.count(Issue.id)), **filters)).scalar_one()

    stmt = _apply_filters(select(Issue), **filters)
    stmt = stmt.order_by(_SORTS.get(sort, _SORTS["priority"])).limit(limit).offset(offset)
    issues = db.execute(stmt).scalars().all()

    return s.Page[s.IssueRowOut](
        items=[ser.issue_row(db, i) for i in issues],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get("/{issue_id}", response_model=s.IssueDetailOut)
def get_issue(issue_id: uuid.UUID, db: Session = Depends(get_db)) -> s.IssueDetailOut:
    issue = db.get(Issue, issue_id)
    if issue is None:
        raise HTTPException(404, "Issue not found")
    return ser.issue_detail(db, issue)


# --------------------------------------------------------------------------- #
# Mutations - declared now, implemented next. Keeping them in the contract means
# the frontend can wire the buttons before the handlers land.
# --------------------------------------------------------------------------- #


def _todo(what: str) -> HTTPException:
    return HTTPException(501, f"Not implemented yet (core track): {what}")


@router.post("/{issue_id}/root-cause", response_model=s.IssueDetailOut)
def root_cause_verdict(issue_id: uuid.UUID, payload: s.RootCauseVerdictIn) -> s.IssueDetailOut:
    """The one human-in-the-loop gate.

    Confirming marks the implicated asset as faulted, which changes the ward's
    priority order and what-if results. Rejecting must leave both untouched.
    """
    raise _todo("root cause confirm/reject")


@router.post("/{issue_id}/assign", response_model=s.IssueDetailOut)
def assign_issue(issue_id: uuid.UUID, payload: s.AssignIn) -> s.IssueDetailOut:
    raise _todo("assignment and co-ownership")


@router.post("/{issue_id}/status", response_model=s.IssueDetailOut)
def change_status(issue_id: uuid.UUID, payload: s.StatusChangeIn) -> s.IssueDetailOut:
    raise _todo("status transition")


@router.post("/{issue_id}/verify", response_model=s.IssueDetailOut)
def verify_issue(issue_id: uuid.UUID, payload: s.VerifyIn) -> s.IssueDetailOut:
    """Citizen-verified closure. Staff cannot call this - a department marking
    its own work complete is the loop this product exists to close."""
    raise _todo("citizen verification")
