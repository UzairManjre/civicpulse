"""Recompute and persist issue priority.

Scores are cached on the issue row rather than computed per request: the
worklist is the staff home screen and has to sort in the database, and a
traversal per row per page load would be wasteful even at 0.8ms each.

Recomputation is triggered by the events that can actually change a score - a
new report, an upvote, a root-cause confirmation, a status change - plus a
sweep for the terms that drift on their own (age, SLA).
"""

from __future__ import annotations

import logging
import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.enums import OPEN_ISSUE_STATUSES, RootCauseVerdict, Severity
from app.db.models import Issue, Report, User
from app.domain import scoring
from app.domain import severity as severity_rules
from app.graph import blast_radius as br
from app.graph import recurrence

log = logging.getLogger(__name__)


def scoring_node_id(issue: Issue) -> uuid.UUID | None:
    """Which asset's blast radius represents this issue.

    A confirmed root cause wins over the node the complaints landed on: once
    staff agree the drain is what is broken, the drain's downstream reach is the
    honest measure of the issue's impact. An unconfirmed hypothesis is ignored
    so the model cannot silently reorder the ward.
    """
    if issue.root_cause_verdict == RootCauseVerdict.CONFIRMED and issue.root_cause_node_id:
        return issue.root_cause_node_id
    return issue.node_id


def verified_ratio(db: Session, issue_id: uuid.UUID) -> float:
    """Fraction of this issue's reports filed by verified accounts.

    Anti-gaming: a pile of anonymous reports still counts, just less than the
    same number from identified residents.
    """
    row = db.execute(
        select(
            func.count(Report.id),
            func.count(Report.id).filter(User.is_verified.is_(True)),
        )
        .select_from(Report)
        .outerjoin(User, User.id == Report.reporter_id)
        .where(Report.issue_id == issue_id)
    ).first()
    total, verified = (row[0] or 0), (row[1] or 0)
    return (verified / total) if total else 0.0


def refresh_issue(db: Session, issue: Issue, *, commit: bool = True) -> Issue:
    # Severity first: it is a hard tier in scoring, so a stale value does not
    # merely nudge the ranking, it puts the issue in the wrong band entirely.
    severity_rules.apply_to_issue(db, issue)

    node_id = scoring_node_id(issue)

    if node_id is not None:
        blast = br.compute(db, node_id)
    else:
        blast = br.from_reached(issue.id, [])

    rec = _worst_recurrence(db, issue, node_id)

    priority = scoring.compute(
        severity=Severity(issue.severity),
        blast_radius=blast.score,
        people_affected=blast.people_affected,
        downstream_nodes=blast.downstream_nodes,
        report_count=issue.report_count,
        upvote_count=issue.upvote_count,
        verified_ratio=verified_ratio(db, issue.id),
        first_seen_at=issue.first_seen_at or issue.created_at,
        is_recurring=bool(rec and rec.is_recurring),
        blast_explanation=blast.explanation if blast.downstream_nodes else "",
    )

    issue.blast_radius = blast.score
    issue.people_affected = blast.people_affected
    issue.downstream_nodes = blast.downstream_nodes
    issue.priority_score = priority.score
    issue.priority_terms = {"terms": priority.as_dicts()}
    issue.priority_reason = priority.reason
    if rec is not None:
        issue.is_recurring = rec.is_recurring
        issue.recurrence_count = rec.resolved_count

    if commit:
        db.commit()
    return issue


def _worst_recurrence(db: Session, issue: Issue, scoring_node: uuid.UUID | None):
    """Recurrence at either the symptom or the cause, whichever is worse.

    Repairs are recorded where the crew worked - the road surface - while
    scoring, once a root cause is confirmed, looks at the drain underneath.
    Checking only the scoring node loses the repeat-repair history entirely,
    which is the one signal that turns "another pothole" into "this asset needs
    redesigning". Both nodes describe the same failure, so take the worse.
    """
    candidates = {n for n in (issue.node_id, scoring_node) if n is not None}
    results = [recurrence.for_node(db, node_id) for node_id in candidates]
    if not results:
        return None
    return max(results, key=lambda r: r.resolved_count)


def refresh_open_issues(db: Session, *, ward_id: uuid.UUID | None = None) -> int:
    """Sweep every open issue. Cheap enough to run on demand at ward scale."""
    stmt = select(Issue).where(Issue.status.in_(OPEN_ISSUE_STATUSES))
    if ward_id:
        stmt = stmt.where(Issue.ward_id == ward_id)

    issues = db.execute(stmt).scalars().all()
    for issue in issues:
        refresh_issue(db, issue, commit=False)
    db.commit()
    log.info("Refreshed priority for %d open issues", len(issues))
    return len(issues)
