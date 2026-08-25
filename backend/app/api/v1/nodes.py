"""Infrastructure: the map layer, Node 360, the subgraph overlay, and what-if.

Node 360 is the most important adaptation in the whole product. A CRM's richest
record is a person; a civic system's is a *place*. Staff need everything that
ever happened at this junction, not everything one citizen ever filed.
"""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.v1 import schemas as s
from app.api.v1 import serializers as ser
from app.db.enums import OPEN_ISSUE_STATUSES, IssueStatus
from app.db.models import InfraNode, Issue, TimelineEvent
from app.db.session import get_db
from app.graph import blast_radius as br
from app.graph import recurrence, whatif
from app.graph.traversal import downstream, subgraph_edges, upstream

router = APIRouter(prefix="/nodes", tags=["infrastructure"])


def _bbox_filter(stmt, bbox: str | None):
    """bbox is 'south,west,north,east'. Keeps map queries viewport-bounded."""
    if not bbox:
        return stmt
    try:
        south, west, north, east = (float(v) for v in bbox.split(","))
    except ValueError as exc:
        raise HTTPException(400, "bbox must be 'south,west,north,east'") from exc
    envelope = func.ST_MakeEnvelope(west, south, east, north, 4326)
    return stmt.where(func.ST_Intersects(InfraNode.geom, envelope))


@router.get("", response_model=list[s.NodeOut])
def list_nodes(
    db: Session = Depends(get_db),
    bbox: str | None = Query(None, description="south,west,north,east"),
    type: str | None = None,
    ward_id: uuid.UUID | None = None,
    limit: int = Query(500, le=2000),
) -> list[s.NodeOut]:
    stmt = select(InfraNode)
    stmt = _bbox_filter(stmt, bbox)
    if type:
        stmt = stmt.where(InfraNode.type == type)
    if ward_id:
        stmt = stmt.where(InfraNode.ward_id == ward_id)

    nodes = db.execute(stmt.limit(limit)).scalars().all()
    counts = ser.open_issue_counts(db)
    return [ser.node_out(db, n, open_issue_count=counts.get(n.id, 0)) for n in nodes]


@router.post("/what-if", response_model=s.WhatIfOut)
def what_if(payload: s.WhatIfIn, db: Session = Depends(get_db)) -> s.WhatIfOut:
    """Fix these assets; what happens to the ward's bottleneck score?

    Not a forecast - it reports what is downstream of a fault now and what stops
    being downstream once that fault is cleared. Everything is derived from
    present state, so there is no training data to defend.
    """
    if not payload.node_ids:
        raise HTTPException(400, "Provide at least one node_id")
    result = whatif.simulate(db, payload.node_ids)
    return s.WhatIfOut(
        baseline_score=result.baseline_score,
        projected_score=result.projected_score,
        reduction=result.reduction,
        reduction_pct=result.reduction_pct,
        issues_cleared=result.issues_cleared,
        people_relieved=result.people_relieved,
        explanation=result.explanation,
    )


@router.get("/{node_id}", response_model=s.Node360Out)
def node_360(node_id: uuid.UUID, db: Session = Depends(get_db)) -> s.Node360Out:
    node = db.get(InfraNode, node_id)
    if node is None:
        raise HTTPException(404, "Infrastructure node not found")

    counts = ser.open_issue_counts(db)
    base = ser.node_out(db, node, open_issue_count=counts.get(node.id, 0))

    open_issues = (
        db.execute(
            select(Issue)
            .where(Issue.node_id == node.id, Issue.status.in_(OPEN_ISSUE_STATUSES))
            .order_by(Issue.priority_score.desc())
        )
        .scalars()
        .all()
    )
    resolved_count = db.execute(
        select(func.count(Issue.id)).where(
            Issue.node_id == node.id,
            Issue.status.in_([IssueStatus.RESOLVED, IssueStatus.VERIFIED]),
        )
    ).scalar_one()

    blast = br.compute(db, node.id)
    rec = recurrence.for_node(db, node.id)

    events = (
        db.execute(
            select(TimelineEvent)
            .where(
                TimelineEvent.subject_type == "issue",
                TimelineEvent.subject_id.in_(select(Issue.id).where(Issue.node_id == node.id)),
            )
            .order_by(TimelineEvent.created_at.desc())
            .limit(40)
        )
        .scalars()
        .all()
    )

    return s.Node360Out(
        **base.model_dump(),
        attributes=node.attributes or {},
        open_issues=[ser.issue_row(db, i) for i in open_issues],
        resolved_issue_count=resolved_count,
        recurrence_count=rec.resolved_count,
        is_recurring=rec.is_recurring,
        blast_radius=blast.score,
        people_affected=blast.people_affected,
        upstream=[
            ser.node_out(
                db, db.get(InfraNode, n.node_id), open_issue_count=counts.get(n.node_id, 0)
            )
            for n in upstream(db, node.id, max_hops=1)
        ],
        downstream=[
            ser.node_out(
                db, db.get(InfraNode, n.node_id), open_issue_count=counts.get(n.node_id, 0)
            )
            for n in downstream(db, node.id, max_hops=1)
        ],
        timeline=[ser.timeline_out(db, e) for e in events],
    )


@router.get("/{node_id}/subgraph", response_model=s.SubgraphOut)
def subgraph(
    node_id: uuid.UUID,
    db: Session = Depends(get_db),
    max_hops: int = Query(4, ge=1, le=6),
) -> s.SubgraphOut:
    """Everything downstream of a faulted asset, ready to draw.

    This is what makes the dependency reasoning visible rather than a number
    inside a scoring function. Without it the console looks like a ticketing
    app with an unexplained priority column.
    """
    node = db.get(InfraNode, node_id)
    if node is None:
        raise HTTPException(404, "Infrastructure node not found")

    reached = downstream(db, node_id, max_hops=max_hops)
    result = br.from_reached(node_id, reached)
    counts = ser.open_issue_counts(db)

    nodes = [ser.node_out(db, node, open_issue_count=counts.get(node.id, 0))]
    for hit in reached:
        target = db.get(InfraNode, hit.node_id)
        if target is not None:
            nodes.append(ser.node_out(db, target, open_issue_count=counts.get(target.id, 0)))

    return s.SubgraphOut(
        origin_node_id=node_id,
        nodes=nodes,
        edges=[s.EdgeOut(**e) for e in subgraph_edges(db, node_id, reached)],
        blast_radius=result.score,
        people_affected=result.people_affected,
        downstream_nodes=result.downstream_nodes,
        explanation=result.explanation,
    )
