"""API contract - the frozen boundary between backend, frontend and each other.

This file is the integration surface for three parallel workstreams. Change a
shape here and you break someone else's branch, so treat additions as cheap and
renames as expensive.

Naming: nothing in this file uses CRM vocabulary. There is no "case", no
"contact", no "pipeline", no "record". A citizen files a Report; staff work an
Issue, which is one real-world problem evidenced by one or more Reports.

Ownership while we build in parallel:
  * intake, issues, nodes, graph, config  - core
  * auth, projects, SLA                   - backend track
  * every consumer of these shapes        - frontend track
"""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.db.enums import (
    Channel,
    ClassifiedBy,
    DependencyType,
    IssueStatus,
    NodeType,
    ProjectStatus,
    RootCauseVerdict,
    Severity,
    UserRole,
    WorkOrderStatus,
)


class ORMModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class Page[T](BaseModel):
    items: list[T]
    total: int
    limit: int
    offset: int


class Point(BaseModel):
    """GeoJSON-ish point. lng first anywhere it becomes a coordinate pair."""

    lat: float
    lng: float


# --------------------------------------------------------------------------- #
# Auth  [backend track]
# --------------------------------------------------------------------------- #


class LoginIn(BaseModel):
    email: str
    password: str


class Token(BaseModel):
    access_token: str
    token_type: Literal["bearer"] = "bearer"
    user: UserOut


class UserOut(ORMModel):
    id: uuid.UUID
    name: str
    email: str
    role: UserRole
    is_verified: bool
    department_id: uuid.UUID | None = None
    ward_id: uuid.UUID | None = None


class SwitchRoleIn(BaseModel):
    """Demo affordance: jump between seeded personas without logging out."""

    user_id: uuid.UUID


# --------------------------------------------------------------------------- #
# Domain configuration
# --------------------------------------------------------------------------- #


class CategoryOut(BaseModel):
    key: str
    label: str
    department: str


class StatusOut(BaseModel):
    key: IssueStatus
    label: str
    is_open: bool


class ProfileOut(BaseModel):
    """Everything the UI needs to render domain vocabulary.

    The frontend must read labels from here rather than hardcoding them - the
    profile switch (urban_ward <-> campus) has to change the interface with no
    redeploy, and hardcoded strings are exactly what breaks that.
    """

    key: str
    name: str
    terminology: dict[str, str]
    categories: list[CategoryOut]
    statuses: list[StatusOut]
    node_types: list[dict]
    available_profiles: list[str]


class SwitchProfileIn(BaseModel):
    key: str


# --------------------------------------------------------------------------- #
# Intake
# --------------------------------------------------------------------------- #


class PrecheckIn(BaseModel):
    """Sent as the citizen finishes describing the problem, before submitting."""

    description: str
    lat: float
    lng: float


class ProjectMatchOut(BaseModel):
    """Intercept 1 - an announced project already covers this location.

    Shown *before* the report is filed so the citizen can follow the project
    instead of filing something that is already scheduled.
    """

    id: uuid.UUID
    name: str
    type: str
    status: ProjectStatus
    department_name: str | None = None
    expected_completion: date | None = None
    message: str = Field(description="Ready-to-display sentence for the citizen")


class NearbyReportOut(BaseModel):
    """Intercept 2 - somebody already reported this."""

    id: uuid.UUID
    reference: str
    description: str
    category: str | None = None
    distance_m: float
    age_hours: float
    upvote_count: int
    photo_url: str | None = None
    #: Cosine similarity, when embeddings were available. Ranks candidates; it
    #: does not decide the merge - geography, time and category do that.
    similarity: float | None = None


class PrecheckOut(BaseModel):
    project_match: ProjectMatchOut | None = None
    nearby_reports: list[NearbyReportOut] = Field(default_factory=list)
    suggested_category: str | None = None
    suggested_severity: Severity | None = None
    classified_by: ClassifiedBy | None = None


class ReportCreateIn(BaseModel):
    description: str = Field(min_length=4, max_length=2000)
    lat: float
    lng: float
    channel: Channel = Channel.WEB
    is_anonymous: bool = True
    location_label: str | None = None
    #: Set when the citizen chose "file separately" after seeing intercept 2.
    acknowledged_duplicate_of: uuid.UUID | None = None


class ReportOut(ORMModel):
    id: uuid.UUID
    reference: str
    issue_id: uuid.UUID
    description: str
    category: str | None = None
    severity: Severity | None = None
    channel: Channel
    photo_url: str | None = None
    location: Point
    location_label: str | None = None
    upvote_count: int
    classified_by: ClassifiedBy
    ai_reasoning: str | None = None
    photo_mismatch: bool = False
    created_at: datetime
    #: Denormalised from the parent issue so "my reports" needs one call.
    issue_status: IssueStatus | None = None
    issue_reference: str | None = None


# --------------------------------------------------------------------------- #
# Issues
# --------------------------------------------------------------------------- #


SlaState = Literal["ok", "due_soon", "breached", "not_applicable"]


class IssueRowOut(ORMModel):
    """One line of the Ward Pulse worklist - the staff home screen.

    Everything needed to decide "do I open this next" is on the row, including
    priority_reason. A ranked list whose ranking needs a click to explain is a
    ranked list nobody trusts.
    """

    id: uuid.UUID
    reference: str
    title: str
    category: str
    status: IssueStatus
    severity: Severity
    report_count: int
    upvote_count: int
    priority_score: float
    blast_radius: float
    people_affected: int
    downstream_nodes: int
    priority_reason: str | None = None
    sla_deadline: datetime | None = None
    sla_state: SlaState = "ok"
    is_recurring: bool = False
    accountability_flag: bool = False
    node_name: str | None = None
    ward_name: str | None = None
    department_name: str | None = None
    location: Point | None = None
    first_seen_at: datetime | None = None


class PriorityTermOut(BaseModel):
    """One contributing term, so the score can be shown as arithmetic.

    Explanations are generated from these numbers rather than narrated by a
    model afterwards: an explanation of a score the model did not compute is
    fluent and occasionally wrong, which is worse than none.
    """

    key: str
    label: str
    value: float
    weight: float
    contribution: float


class RootCauseOut(BaseModel):
    summary: str | None = None
    explanation: str | None = None
    confidence: float | None = None
    verdict: RootCauseVerdict = RootCauseVerdict.PENDING
    is_uncertain: bool = False
    implicated_node_id: uuid.UUID | None = None
    implicated_node_name: str | None = None
    reviewed_by: str | None = None
    model: str | None = None


class TimelineEventOut(BaseModel):
    id: uuid.UUID
    verb: str
    summary: str | None = None
    actor_type: str
    actor_name: str | None = None
    payload: dict = Field(default_factory=dict)
    created_at: datetime


class IssueDetailOut(IssueRowOut):
    root_cause: RootCauseOut | None = None
    priority_terms: list[PriorityTermOut] = Field(default_factory=list)
    reports: list[ReportOut] = Field(default_factory=list)
    timeline: list[TimelineEventOut] = Field(default_factory=list)
    work_orders: list[WorkOrderOut] = Field(default_factory=list)
    co_department_names: list[str] = Field(default_factory=list)
    assignee_name: str | None = None
    resolved_at: datetime | None = None
    verified_at: datetime | None = None


class IssueFilters(BaseModel):
    """Query parameters for the worklist. All optional, all combinable."""

    status: list[IssueStatus] | None = None
    category: list[str] | None = None
    ward_id: uuid.UUID | None = None
    department_id: uuid.UUID | None = None
    severity: list[Severity] | None = None
    sla_state: SlaState | None = None
    is_recurring: bool | None = None
    q: str | None = None
    sort: Literal["priority", "newest", "oldest", "sla"] = "priority"
    limit: int = 50
    offset: int = 0


class RootCauseVerdictIn(BaseModel):
    """The one human-in-the-loop gate. Routing does not proceed on a rejection."""

    verdict: Literal["confirmed", "rejected", "edited"]
    edited_summary: str | None = None
    note: str | None = None


class AssignIn(BaseModel):
    department_id: uuid.UUID
    assignee_id: uuid.UUID | None = None
    co_department_ids: list[uuid.UUID] = Field(default_factory=list)


class StatusChangeIn(BaseModel):
    status: IssueStatus
    note: str | None = None


class VerifyIn(BaseModel):
    """Closure authority sits with the reporter, not the department."""

    confirmed: bool
    note: str | None = None


# --------------------------------------------------------------------------- #
# Infrastructure graph
# --------------------------------------------------------------------------- #


class NodeOut(ORMModel):
    id: uuid.UUID
    name: str
    type: NodeType
    criticality: float
    population_served: int
    ward_name: str | None = None
    #: GeoJSON geometry - Point for assets, LineString/MultiLineString for runs.
    geometry: dict
    open_issue_count: int = 0
    health: Literal["ok", "degraded", "faulted"] = "ok"


class EdgeOut(BaseModel):
    source_id: uuid.UUID
    target_id: uuid.UUID
    dependency_type: DependencyType
    weight: float
    note: str | None = None
    #: Cumulative weight along the path from the faulted node, for line opacity.
    propagated_weight: float | None = None
    hop: int | None = None


class SubgraphOut(BaseModel):
    """The money shot: what actually depends on a faulted node.

    If the dependency reasoning is only a number in a scoring function, a
    reviewer cannot see the moat. This is what makes it visible.
    """

    origin_node_id: uuid.UUID
    nodes: list[NodeOut]
    edges: list[EdgeOut]
    blast_radius: float
    people_affected: int
    downstream_nodes: int
    explanation: str


class Node360Out(NodeOut):
    """Everything that ever happened at this place.

    In a CRM the richest record is a person; in a civic system it is a place.
    """

    attributes: dict = Field(default_factory=dict)
    open_issues: list[IssueRowOut] = Field(default_factory=list)
    resolved_issue_count: int = 0
    recurrence_count: int = 0
    is_recurring: bool = False
    blast_radius: float = 0.0
    people_affected: int = 0
    upstream: list[NodeOut] = Field(default_factory=list)
    downstream: list[NodeOut] = Field(default_factory=list)
    timeline: list[TimelineEventOut] = Field(default_factory=list)


class WhatIfIn(BaseModel):
    """Fix these nodes; what happens to the ward's total bottleneck score?"""

    node_ids: list[uuid.UUID]


class WhatIfOut(BaseModel):
    baseline_score: float
    projected_score: float
    reduction: float
    reduction_pct: float
    issues_cleared: int
    people_relieved: int
    explanation: str


# --------------------------------------------------------------------------- #
# Projects  [backend track]
# --------------------------------------------------------------------------- #


class ProjectOut(ORMModel):
    id: uuid.UUID
    name: str
    type: str
    description: str | None = None
    status: ProjectStatus
    department_name: str | None = None
    ward_name: str | None = None
    geometry: dict
    addresses_categories: list[str] = Field(default_factory=list)
    starts_on: date | None = None
    expected_completion: date | None = None
    budget_inr: float | None = None
    follower_count: int = 0


class ProjectDetailOut(ProjectOut):
    active_issue_count: int = 0
    issues_in_radius: list[IssueRowOut] = Field(default_factory=list)
    conflicts: list[ConflictOut] = Field(default_factory=list)


class ConflictOut(BaseModel):
    """Two agencies about to dig the same road weeks apart.

    Deterministic: intersecting geometry plus overlapping date windows. No model
    involved, and the source material calls this out as a headline feature for
    Indian municipal use.
    """

    project_a_id: uuid.UUID
    project_a_name: str
    project_a_department: str | None = None
    project_b_id: uuid.UUID
    project_b_name: str
    project_b_department: str | None = None
    overlap_area_m2: float
    days_apart: int
    explanation: str


# --------------------------------------------------------------------------- #
# Work orders
# --------------------------------------------------------------------------- #


class WorkOrderOut(ORMModel):
    id: uuid.UUID
    reference: str
    issue_id: uuid.UUID
    issue_title: str | None = None
    status: WorkOrderStatus
    instructions: str | None = None
    drafted_by_ai: bool = False
    assignee_name: str | None = None
    due_at: datetime | None = None
    resolution_note: str | None = None
    resolution_photo_url: str | None = None
    resolved_at: datetime | None = None
    location: Point | None = None


class WorkOrderResolveIn(BaseModel):
    """Photo is mandatory. Its absence near an active project is itself a
    signal - see accountability_flag on the issue."""

    note: str | None = None
    photo_url: str


# --------------------------------------------------------------------------- #
# Public surface (unauthenticated)
# --------------------------------------------------------------------------- #


class PublicReportOut(BaseModel):
    """Feed entry. Location is fuzzed to ~25m and attribution is anonymous by
    default; the precise coordinate never leaves the internal API."""

    id: uuid.UUID
    reference: str
    description: str
    category: str | None = None
    severity: Severity | None = None
    status: IssueStatus
    location: Point
    photo_url: str | None = None
    upvote_count: int
    reporter_name: str | None = None
    created_at: datetime


class DepartmentStatsOut(BaseModel):
    department_name: str
    open_count: int
    resolved_count: int
    median_resolution_hours: float | None = None
    verified_closure_rate: float | None = None
    sla_breach_rate: float | None = None


class AccountabilityOut(BaseModel):
    ward_name: str | None = None
    generated_at: datetime
    total_open: int
    total_resolved: int
    median_resolution_hours: float | None = None
    verified_closure_rate: float | None = None
    departments: list[DepartmentStatsOut] = Field(default_factory=list)


# Resolve forward references declared before their targets.
Token.model_rebuild()
IssueDetailOut.model_rebuild()
ProjectDetailOut.model_rebuild()
