"""CivicPulse data model.

Twelve entities plus two join tables. Two structural rules remove most of the
edge cases a generic CRM schema would create here:

R6  Every report belongs to exactly one issue. There is no nullable cluster_id
    and no separate `clusters` table. A lone report is simply an issue with one
    piece of evidence, so status, SLA, assignment, routing and priority live on
    `issue` only - always, with no branch for "clustered vs unclustered".

R7  One append-only `timeline_event` table replaces audit log, interactions,
    notes and the notification log. Public-vs-internal is a column, not an
    architecture.

See docs/00-ARCHITECTURE-PLAN.md for the reasoning behind both.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime

from geoalchemy2 import Geometry
from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    Enum,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, Timestamped, UUIDPrimaryKey
from app.db.enums import (
    ActorType,
    AITaskType,
    Channel,
    ClassifiedBy,
    DependencyType,
    IssueStatus,
    NodeType,
    ProjectStatus,
    RootCauseVerdict,
    Severity,
    UserRole,
    Visibility,
    WorkOrderStatus,
)

#: Embedding width of nomic-embed-text.
EMBEDDING_DIM = 768

#: WGS84. Distances are computed by casting to ::geography, so metres are metres.
SRID = 4326


def enum_col(enum_cls: type, name: str) -> Enum:
    """VARCHAR + CHECK rather than a native PG enum - see app/db/enums.py."""
    return Enum(
        enum_cls,
        native_enum=False,
        length=32,
        values_callable=lambda e: [i.value for i in e],
        name=name,
    )


# --------------------------------------------------------------------------- #
# Configuration
# --------------------------------------------------------------------------- #


class DomainProfile(UUIDPrimaryKey, Timestamped, Base):
    """All domain vocabulary and rules as data.

    This is the seam that makes the claim of domain-independence real without
    building a configuration engine: terminology, categories, statuses, SLA
    matrix, routing and node types all live here, so switching from `urban_ward`
    to `campus` reconfigures the running app with no redeploy.
    """

    __tablename__ = "domain_profile"

    key: Mapped[str] = mapped_column(String(50), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    terminology: Mapped[dict] = mapped_column(JSONB, default=dict, nullable=False)
    categories: Mapped[list] = mapped_column(JSONB, default=list, nullable=False)
    #: Which categories plausibly share a physical cause. Grounds the root-cause
    #: prompt and constrains cross-category clustering, so the model cannot
    #: invent a relationship between a pothole and a broken streetlight.
    category_relationships: Mapped[list] = mapped_column(JSONB, default=list, nullable=False)
    statuses: Mapped[list] = mapped_column(JSONB, default=list, nullable=False)
    #: Hours to resolve, keyed by severity tier.
    sla_matrix: Mapped[dict] = mapped_column(JSONB, default=dict, nullable=False)
    node_types: Mapped[list] = mapped_column(JSONB, default=list, nullable=False)
    #: Department definitions travel with the profile: switching profiles has to
    #: change who owns what, or the switch proves nothing.
    departments: Mapped[list] = mapped_column(JSONB, default=list, nullable=False)


# --------------------------------------------------------------------------- #
# Organisation and geography
# --------------------------------------------------------------------------- #


class Ward(UUIDPrimaryKey, Timestamped, Base):
    __tablename__ = "ward"

    name: Mapped[str] = mapped_column(String(120), nullable=False)
    code: Mapped[str] = mapped_column(String(30), unique=True, nullable=False)
    population: Mapped[int | None] = mapped_column(Integer)
    boundary: Mapped[object | None] = mapped_column(
        Geometry("MULTIPOLYGON", srid=SRID, spatial_index=True)
    )

    nodes: Mapped[list[InfraNode]] = relationship(back_populates="ward")


class Department(UUIDPrimaryKey, Timestamped, Base):
    __tablename__ = "department"

    name: Mapped[str] = mapped_column(String(120), nullable=False)
    code: Mapped[str] = mapped_column(String(30), unique=True, nullable=False)
    #: Categories this department owns. Drives auto-routing.
    categories: Mapped[list] = mapped_column(JSONB, default=list, nullable=False)
    #: Hours to resolve, per severity tier: {"critical": 24, "high": 72, ...}
    sla_hours: Mapped[dict] = mapped_column(JSONB, default=dict, nullable=False)

    members: Mapped[list[User]] = relationship(back_populates="department")


class User(UUIDPrimaryKey, Timestamped, Base):
    __tablename__ = "app_user"  # "user" is reserved in Postgres

    name: Mapped[str] = mapped_column(String(120), nullable=False)
    email: Mapped[str] = mapped_column(String(255), unique=True, nullable=False)
    phone: Mapped[str | None] = mapped_column(String(30))
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[UserRole] = mapped_column(
        enum_col(UserRole, "user_role"), default=UserRole.CITIZEN, nullable=False
    )
    #: Verified citizens' reports and upvotes carry more weight in prioritisation.
    is_verified: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    department_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("department.id"))
    ward_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("ward.id"))

    department: Mapped[Department | None] = relationship(back_populates="members")


# --------------------------------------------------------------------------- #
# The dependency graph
# --------------------------------------------------------------------------- #


class InfraNode(UUIDPrimaryKey, Timestamped, Base):
    """A physical asset. Reports attach to nodes; blast radius propagates between them.

    Road and junction geometry is imported from OpenStreetMap so the topology is
    machine-derived rather than invented. The utility overlay (drains, feeders)
    is hand-authored because no public source provides it.
    """

    __tablename__ = "infra_node"

    name: Mapped[str] = mapped_column(String(160), nullable=False)
    type: Mapped[NodeType] = mapped_column(enum_col(NodeType, "node_type"), nullable=False)
    ward_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("ward.id"), index=True)
    #: Point for junctions and assets, LineString for road segments and mains.
    geom: Mapped[object] = mapped_column(
        Geometry("GEOMETRY", srid=SRID, spatial_index=True), nullable=False
    )
    #: How much this node matters independent of what depends on it (0-1).
    criticality: Mapped[float] = mapped_column(Float, default=0.5, nullable=False)
    population_served: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    #: Free-form per-type detail: {"lanes": 4, "school_route": true, ...}
    attributes: Mapped[dict] = mapped_column(JSONB, default=dict, nullable=False)
    #: Stable identifier from the import source, so re-import is idempotent.
    external_ref: Mapped[str | None] = mapped_column(String(80), index=True)

    ward: Mapped[Ward | None] = relationship(back_populates="nodes")

    __table_args__ = (
        CheckConstraint("criticality >= 0 AND criticality <= 1", name="criticality_range"),
    )


class InfraEdge(UUIDPrimaryKey, Timestamped, Base):
    """Directed dependency: if source fails, target degrades.

    Weight is the fraction of the fault that propagates along this edge. The
    traversal in app/graph multiplies weights along the path and stops below a
    floor, which - together with a hop bound - guarantees termination even when
    the topology contains cycles.
    """

    __tablename__ = "infra_edge"

    source_node_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("infra_node.id", ondelete="CASCADE"), nullable=False, index=True
    )
    target_node_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("infra_node.id", ondelete="CASCADE"), nullable=False, index=True
    )
    dependency_type: Mapped[DependencyType] = mapped_column(
        enum_col(DependencyType, "dependency_type"), nullable=False
    )
    weight: Mapped[float] = mapped_column(Float, default=0.5, nullable=False)
    note: Mapped[str | None] = mapped_column(Text)

    __table_args__ = (
        UniqueConstraint(
            "source_node_id", "target_node_id", "dependency_type", name="uq_infra_edge_triple"
        ),
        CheckConstraint("weight > 0 AND weight <= 1", name="weight_range"),
        CheckConstraint("source_node_id <> target_node_id", name="no_self_edge"),
    )


# --------------------------------------------------------------------------- #
# The work
# --------------------------------------------------------------------------- #


class Issue(UUIDPrimaryKey, Timestamped, Base):
    """One real-world problem. The staff unit of work.

    Staff never work individual reports - reports are evidence attached here.
    """

    __tablename__ = "issue"

    reference: Mapped[str] = mapped_column(String(20), unique=True, nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    category: Mapped[str] = mapped_column(String(60), nullable=False, index=True)
    status: Mapped[IssueStatus] = mapped_column(
        enum_col(IssueStatus, "issue_status"),
        default=IssueStatus.SUBMITTED,
        nullable=False,
        index=True,
    )
    severity: Mapped[Severity] = mapped_column(
        enum_col(Severity, "severity"), default=Severity.MEDIUM, nullable=False
    )

    ward_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("ward.id"), index=True)
    node_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("infra_node.id"), index=True)
    department_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("department.id"), index=True)
    assignee_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("app_user.id"))

    #: Centroid of member reports. Kept denormalised for map queries.
    geom: Mapped[object | None] = mapped_column(Geometry("POINT", srid=SRID, spatial_index=True))

    # --- Prioritisation -----------------------------------------------------
    # Every contributing term is retained, because the explanation is generated
    # from the same numbers that produced the score (R3). An LLM never writes
    # these: an explanation of a number the model did not compute is fluent and
    # occasionally wrong, which is worse than none on the trust pillar.
    priority_score: Mapped[float] = mapped_column(Float, default=0.0, nullable=False, index=True)
    blast_radius: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    people_affected: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    downstream_nodes: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    priority_terms: Mapped[dict] = mapped_column(JSONB, default=dict, nullable=False)
    priority_reason: Mapped[str | None] = mapped_column(Text)

    # --- Root cause (AI proposes, a human decides) --------------------------
    root_cause_summary: Mapped[str | None] = mapped_column(Text)
    root_cause_explanation: Mapped[str | None] = mapped_column(Text)
    root_cause_confidence: Mapped[float | None] = mapped_column(Float)
    root_cause_verdict: Mapped[RootCauseVerdict] = mapped_column(
        enum_col(RootCauseVerdict, "root_cause_verdict"),
        default=RootCauseVerdict.PENDING,
        nullable=False,
    )
    root_cause_reviewed_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("app_user.id"))
    #: The asset a confirmed root cause blames. This is what makes the
    #: human-in-the-loop gate consequential rather than ceremonial: complaints
    #: land on the road, but the drain underneath is what is actually broken.
    #: Once staff confirm, that drain counts as faulted for scoring and what-if,
    #: so the system can be asked "what happens if we fix the cause?" - which is
    #: the entire point and is unanswerable while only ticketed nodes count.
    root_cause_node_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("infra_node.id"), index=True
    )

    # --- Flags --------------------------------------------------------------
    #: Same node resolved repeatedly - a systemic fault needing redesign, not
    #: another patch. Replaces the predictive-spread modelling the source docs
    #: proposed, which would have needed data that does not exist.
    is_recurring: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    recurrence_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    #: Resolved near an active project with no field photo - possible negligence.
    accountability_flag: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    # --- Lifecycle ----------------------------------------------------------
    report_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    upvote_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    sla_deadline: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), index=True)
    sla_breached: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    escalated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    first_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    reports: Mapped[list[Report]] = relationship(
        back_populates="issue", cascade="all, delete-orphan"
    )
    work_orders: Mapped[list[WorkOrder]] = relationship(back_populates="issue")

    __table_args__ = (Index("ix_issue_rank", "status", "priority_score"),)


class Report(UUIDPrimaryKey, Timestamped, Base):
    """One citizen submission. Evidence, never the unit of work.

    `issue_id` is NOT NULL by design (R6): intake resolves or creates the issue
    first, then attaches the report. Re-clustering is a re-parent operation.
    """

    __tablename__ = "report"

    reference: Mapped[str] = mapped_column(String(20), unique=True, nullable=False)
    issue_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("issue.id", ondelete="CASCADE"), nullable=False, index=True
    )
    reporter_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("app_user.id"), index=True)
    node_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("infra_node.id"), index=True)

    channel: Mapped[Channel] = mapped_column(
        enum_col(Channel, "channel"), default=Channel.WEB, nullable=False
    )
    description: Mapped[str] = mapped_column(Text, nullable=False)
    photo_url: Mapped[str | None] = mapped_column(String(500))
    #: Reporter chose not to be named publicly. Default for every submission.
    is_anonymous: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    #: Precise location - internal use only (staff, clustering, snap-to-node).
    geom: Mapped[object] = mapped_column(
        Geometry("POINT", srid=SRID, spatial_index=True), nullable=False
    )
    #: Fuzzed to ~25m for the public feed. Never overwrite this with `geom`.
    public_geom: Mapped[object | None] = mapped_column(
        Geometry("POINT", srid=SRID, spatial_index=True)
    )
    location_label: Mapped[str | None] = mapped_column(String(200))

    category: Mapped[str | None] = mapped_column(String(60), index=True)
    severity: Mapped[Severity | None] = mapped_column(enum_col(Severity, "report_severity"))
    ai_reasoning: Mapped[str | None] = mapped_column(Text)
    classified_by: Mapped[ClassifiedBy] = mapped_column(
        enum_col(ClassifiedBy, "classified_by"), default=ClassifiedBy.RULES, nullable=False
    )
    #: nomic-embed-text vector, for semantic near-duplicate detection. Nullable:
    #: the rule fallback path produces a report without one.
    embedding: Mapped[object | None] = mapped_column(Vector(EMBEDDING_DIM))

    #: Vision check flagged the photo as not matching the described category.
    photo_mismatch: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    upvote_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    issue: Mapped[Issue] = relationship(back_populates="reports")


class ReportUpvote(UUIDPrimaryKey, Timestamped, Base):
    """A "me too" instead of a duplicate filing.

    One per user per report, and verified accounts weigh more - both are
    anti-gaming measures, not incidental constraints.
    """

    __tablename__ = "report_upvote"

    report_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("report.id", ondelete="CASCADE"), nullable=False, index=True
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("app_user.id", ondelete="CASCADE"), nullable=False
    )

    __table_args__ = (UniqueConstraint("report_id", "user_id", name="uq_report_upvote_once"),)


class IssueDepartment(UUIDPrimaryKey, Timestamped, Base):
    """Co-ownership. A drainage root cause may need Water and Roads jointly,
    with neither able to close it alone - a generic CRM's single-owner case
    cannot express this."""

    __tablename__ = "issue_department"

    issue_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("issue.id", ondelete="CASCADE"), nullable=False, index=True
    )
    department_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("department.id", ondelete="CASCADE"), nullable=False
    )
    is_primary: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    __table_args__ = (
        UniqueConstraint("issue_id", "department_id", name="uq_issue_department_pair"),
    )


class WorkOrder(UUIDPrimaryKey, Timestamped, Base):
    """Field task derived from an issue. Resolution requires photo proof -
    and the absence of proof is itself a signal (see accountability_flag)."""

    __tablename__ = "work_order"

    reference: Mapped[str] = mapped_column(String(20), unique=True, nullable=False)
    issue_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("issue.id", ondelete="CASCADE"), nullable=False, index=True
    )
    assignee_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("app_user.id"), index=True)
    status: Mapped[WorkOrderStatus] = mapped_column(
        enum_col(WorkOrderStatus, "work_order_status"),
        default=WorkOrderStatus.OPEN,
        nullable=False,
    )
    instructions: Mapped[str | None] = mapped_column(Text)
    drafted_by_ai: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    due_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    resolution_note: Mapped[str | None] = mapped_column(Text)
    resolution_photo_url: Mapped[str | None] = mapped_column(String(500))
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    issue: Mapped[Issue] = relationship(back_populates="work_orders")


# --------------------------------------------------------------------------- #
# Projects
# --------------------------------------------------------------------------- #


class Project(UUIDPrimaryKey, Timestamped, Base):
    """An announced government project.

    Two cheap queries against this table carry disproportionate weight: reverse
    impact lookup at intake (tell the citizen the work is already scheduled) and
    multi-agency conflict detection (two departments digging the same road weeks
    apart).
    """

    __tablename__ = "project"

    name: Mapped[str] = mapped_column(String(200), nullable=False)
    type: Mapped[str] = mapped_column(String(60), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    department_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("department.id"))
    ward_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("ward.id"), index=True)
    status: Mapped[ProjectStatus] = mapped_column(
        enum_col(ProjectStatus, "project_status"), default=ProjectStatus.ANNOUNCED, nullable=False
    )
    #: Polygon, or a buffered line along the affected stretch.
    geom: Mapped[object] = mapped_column(
        Geometry("GEOMETRY", srid=SRID, spatial_index=True), nullable=False
    )
    #: Categories this project will actually resolve. Reverse lookup only fires
    #: when the citizen's category is in here - a road-widening project must not
    #: intercept a garbage complaint.
    addresses_categories: Mapped[list] = mapped_column(JSONB, default=list, nullable=False)
    starts_on: Mapped[date | None] = mapped_column(Date)
    expected_completion: Mapped[date | None] = mapped_column(Date)
    budget_inr: Mapped[float | None] = mapped_column(Float)
    follower_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)


# --------------------------------------------------------------------------- #
# History and AI governance
# --------------------------------------------------------------------------- #


class TimelineEvent(UUIDPrimaryKey, Base):
    """Append-only history: audit log, interactions, notes and notifications in
    one table (R7). The audit view is a filter over this, not a second store."""

    __tablename__ = "timeline_event"

    subject_type: Mapped[str] = mapped_column(String(40), nullable=False)
    subject_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    actor_type: Mapped[ActorType] = mapped_column(
        enum_col(ActorType, "actor_type"), default=ActorType.SYSTEM, nullable=False
    )
    actor_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("app_user.id"))
    verb: Mapped[str] = mapped_column(String(60), nullable=False)
    summary: Mapped[str | None] = mapped_column(Text)
    payload: Mapped[dict] = mapped_column(JSONB, default=dict, nullable=False)
    visibility: Mapped[Visibility] = mapped_column(
        enum_col(Visibility, "visibility"), default=Visibility.INTERNAL, nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, index=True
    )

    __table_args__ = (Index("ix_timeline_subject", "subject_type", "subject_id", "created_at"),)


class AIResult(UUIDPrimaryKey, Base):
    """Governance record for every model call.

    Nearly free once we are already storing the output, and it is the direct
    evidence behind the explainability claim: model, prompt version, input,
    output, confidence and - where a human reviewed it - their verdict.
    """

    __tablename__ = "ai_result"

    task_type: Mapped[AITaskType] = mapped_column(
        enum_col(AITaskType, "ai_task_type"), nullable=False, index=True
    )
    model: Mapped[str] = mapped_column(String(160), nullable=False)
    prompt_version: Mapped[str] = mapped_column(String(20), nullable=False)
    subject_type: Mapped[str] = mapped_column(String(40), nullable=False)
    subject_id: Mapped[uuid.UUID] = mapped_column(nullable=False, index=True)
    input_summary: Mapped[str | None] = mapped_column(Text)
    output: Mapped[dict] = mapped_column(JSONB, default=dict, nullable=False)
    confidence: Mapped[float | None] = mapped_column(Float)
    explanation: Mapped[str | None] = mapped_column(Text)
    latency_ms: Mapped[int | None] = mapped_column(Integer)
    #: False when the deterministic rule table produced this instead of the model.
    used_model: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    human_verdict: Mapped[RootCauseVerdict | None] = mapped_column(
        enum_col(RootCauseVerdict, "ai_human_verdict")
    )
    approved_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("app_user.id"))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, index=True
    )
