"""ORM rows -> API shapes.

Kept separate from the routes so the mapping is in one place: several endpoints
return the same issue row, and a divergence between them would surface as a
field that mysteriously appears on one screen and not another.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.v1 import schemas as s
from app.db.enums import OPEN_ISSUE_STATUSES, IssueStatus, RootCauseVerdict
from app.db.models import (
    Department,
    InfraNode,
    Issue,
    Report,
    TimelineEvent,
    User,
    Ward,
    WorkOrder,
)

#: An issue this close to its deadline is flagged before it breaches, so the
#: warning is actionable rather than a postmortem.
DUE_SOON_HOURS = 24


def geojson(db: Session, geom) -> dict:
    if geom is None:
        return {}
    return json.loads(db.execute(select(func.ST_AsGeoJSON(geom))).scalar())


def point(db: Session, geom) -> s.Point | None:
    if geom is None:
        return None
    data = geojson(db, geom)
    if data.get("type") != "Point":
        # Issues centre on a point, but a node can be a line; fall back to its
        # centroid so the caller always gets something mappable.
        data = json.loads(db.execute(select(func.ST_AsGeoJSON(func.ST_Centroid(geom)))).scalar())
    lng, lat = data["coordinates"][0], data["coordinates"][1]
    return s.Point(lat=lat, lng=lng)


def sla_state(issue: Issue) -> s.SlaState:
    if issue.status not in OPEN_ISSUE_STATUSES:
        return "not_applicable"
    if issue.sla_deadline is None:
        return "ok"
    deadline = issue.sla_deadline
    if deadline.tzinfo is None:
        deadline = deadline.replace(tzinfo=UTC)
    remaining = (deadline - datetime.now(UTC)).total_seconds() / 3600
    if remaining < 0:
        return "breached"
    if remaining <= DUE_SOON_HOURS:
        return "due_soon"
    return "ok"


def issue_row(db: Session, issue: Issue) -> s.IssueRowOut:
    node_name = _name(db, InfraNode, issue.node_id)
    return s.IssueRowOut(
        id=issue.id,
        reference=issue.reference,
        title=issue.title,
        category=issue.category,
        status=issue.status,
        severity=issue.severity,
        report_count=issue.report_count,
        upvote_count=issue.upvote_count,
        priority_score=issue.priority_score,
        blast_radius=issue.blast_radius,
        people_affected=issue.people_affected,
        downstream_nodes=issue.downstream_nodes,
        priority_reason=issue.priority_reason,
        sla_deadline=issue.sla_deadline,
        sla_state=sla_state(issue),
        is_recurring=issue.is_recurring,
        accountability_flag=issue.accountability_flag,
        node_name=node_name,
        ward_name=_name(db, Ward, issue.ward_id),
        department_name=_name(db, Department, issue.department_id),
        location=point(db, issue.geom),
        first_seen_at=issue.first_seen_at,
    )


def report_out(db: Session, report: Report, *, public: bool = False) -> s.ReportOut:
    """`public` swaps in the fuzzed coordinate. The precise one never leaves
    the authenticated API."""
    geom = report.public_geom if public and report.public_geom is not None else report.geom
    return s.ReportOut(
        id=report.id,
        reference=report.reference,
        issue_id=report.issue_id,
        description=report.description,
        category=report.category,
        severity=report.severity,
        channel=report.channel,
        photo_url=report.photo_url,
        location=point(db, geom),
        location_label=report.location_label,
        upvote_count=report.upvote_count,
        classified_by=report.classified_by,
        ai_reasoning=report.ai_reasoning,
        photo_mismatch=report.photo_mismatch,
        created_at=report.created_at,
        issue_status=report.issue.status if report.issue else None,
        issue_reference=report.issue.reference if report.issue else None,
    )


def root_cause_out(db: Session, issue: Issue) -> s.RootCauseOut | None:
    if not issue.root_cause_summary:
        return None
    return s.RootCauseOut(
        summary=issue.root_cause_summary,
        explanation=issue.root_cause_explanation,
        confidence=issue.root_cause_confidence,
        verdict=issue.root_cause_verdict,
        is_uncertain=issue.root_cause_confidence is not None and issue.root_cause_confidence < 0.4,
        implicated_node_id=issue.root_cause_node_id,
        implicated_node_name=_name(db, InfraNode, issue.root_cause_node_id),
        reviewed_by=_name(db, User, issue.root_cause_reviewed_by_id),
    )


def timeline_out(db: Session, event: TimelineEvent) -> s.TimelineEventOut:
    return s.TimelineEventOut(
        id=event.id,
        verb=event.verb,
        summary=event.summary,
        actor_type=event.actor_type,
        actor_name=_name(db, User, event.actor_id),
        payload=event.payload or {},
        created_at=event.created_at,
    )


def work_order_out(db: Session, order: WorkOrder) -> s.WorkOrderOut:
    return s.WorkOrderOut(
        id=order.id,
        reference=order.reference,
        issue_id=order.issue_id,
        issue_title=order.issue.title if order.issue else None,
        status=order.status,
        instructions=order.instructions,
        drafted_by_ai=order.drafted_by_ai,
        assignee_name=_name(db, User, order.assignee_id),
        due_at=order.due_at,
        resolution_note=order.resolution_note,
        resolution_photo_url=order.resolution_photo_url,
        resolved_at=order.resolved_at,
        location=point(db, order.issue.geom) if order.issue else None,
    )


def issue_detail(db: Session, issue: Issue) -> s.IssueDetailOut:
    reports = (
        db.execute(select(Report).where(Report.issue_id == issue.id).order_by(Report.created_at))
        .scalars()
        .all()
    )
    events = (
        db.execute(
            select(TimelineEvent)
            .where(TimelineEvent.subject_type == "issue", TimelineEvent.subject_id == issue.id)
            .order_by(TimelineEvent.created_at.desc())
            .limit(60)
        )
        .scalars()
        .all()
    )
    orders = db.execute(select(WorkOrder).where(WorkOrder.issue_id == issue.id)).scalars().all()

    base = issue_row(db, issue)
    terms = (issue.priority_terms or {}).get("terms", [])

    return s.IssueDetailOut(
        **base.model_dump(),
        root_cause=root_cause_out(db, issue),
        priority_terms=[s.PriorityTermOut(**t) for t in terms],
        reports=[report_out(db, r) for r in reports],
        timeline=[timeline_out(db, e) for e in events],
        work_orders=[work_order_out(db, o) for o in orders],
        assignee_name=_name(db, User, issue.assignee_id),
        resolved_at=issue.resolved_at,
        verified_at=issue.verified_at,
    )


def node_out(db: Session, node: InfraNode, *, open_issue_count: int = 0) -> s.NodeOut:
    return s.NodeOut(
        id=node.id,
        name=node.name,
        type=node.type,
        criticality=node.criticality,
        population_served=node.population_served,
        ward_name=_name(db, Ward, node.ward_id),
        geometry=geojson(db, node.geom),
        open_issue_count=open_issue_count,
        health=_health(open_issue_count),
    )


def _health(open_issues: int) -> str:
    if open_issues == 0:
        return "ok"
    return "faulted" if open_issues > 1 else "degraded"


def open_issue_counts(db: Session) -> dict:
    """Open issues per node, counting both where complaints landed and where a
    confirmed root cause places the fault."""
    counts: dict = {}
    rows = db.execute(
        select(Issue.node_id, func.count(Issue.id))
        .where(Issue.status.in_(OPEN_ISSUE_STATUSES), Issue.node_id.is_not(None))
        .group_by(Issue.node_id)
    ).all()
    for node_id, n in rows:
        counts[node_id] = counts.get(node_id, 0) + n

    cause_rows = db.execute(
        select(Issue.root_cause_node_id, func.count(Issue.id))
        .where(
            Issue.status.in_(OPEN_ISSUE_STATUSES),
            Issue.root_cause_node_id.is_not(None),
            Issue.root_cause_verdict == RootCauseVerdict.CONFIRMED,
        )
        .group_by(Issue.root_cause_node_id)
    ).all()
    for node_id, n in cause_rows:
        counts[node_id] = counts.get(node_id, 0) + n
    return counts


def public_report(db: Session, report: Report, issue_status: IssueStatus) -> s.PublicReportOut:
    """Anonymous by default; the precise coordinate is never included."""
    reporter = None
    if not report.is_anonymous and report.reporter_id:
        reporter = _name(db, User, report.reporter_id)
    return s.PublicReportOut(
        id=report.id,
        reference=report.reference,
        description=report.description,
        category=report.category,
        severity=report.severity,
        status=issue_status,
        location=point(db, report.public_geom or report.geom),
        photo_url=report.photo_url,
        upvote_count=report.upvote_count,
        reporter_name=reporter,
        created_at=report.created_at,
    )


def _name(db: Session, model, record_id) -> str | None:
    if record_id is None:
        return None
    return db.execute(select(model.name).where(model.id == record_id)).scalar()
