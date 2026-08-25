"""API surface for v1.

Routes are declared here with their response models before they are
implemented, so the OpenAPI document is complete from day one and the frontend
can generate a typed client and mocks against shapes that will not move.

An unimplemented route returns 501 with a header naming the owning track, so a
missing implementation is obvious in the network tab rather than looking like a
frontend bug.

  [core]    intake, issues, nodes/graph, config
  [backend] auth, projects, work orders, public stats
"""

from __future__ import annotations

import uuid

from fastapi import APIRouter, HTTPException, Query, status

from app.api.v1 import schemas as s
from app.api.v1.config import router as config_router
from app.api.v1.issues import router as issues_router
from app.api.v1.nodes import router as nodes_router

api_router = APIRouter(prefix="/api/v1")


def _todo(track: str, what: str) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_501_NOT_IMPLEMENTED,
        detail=f"Not implemented yet ({track} track): {what}",
    )


# --------------------------------------------------------------------------- #
auth = APIRouter(prefix="/auth", tags=["auth"])


@auth.post("/login", response_model=s.Token)
async def login(payload: s.LoginIn) -> s.Token:
    raise _todo("backend", "JWT login")


@auth.get("/me", response_model=s.UserOut)
async def me() -> s.UserOut:
    raise _todo("backend", "current user")


@auth.post("/switch-role", response_model=s.Token)
async def switch_role(payload: s.SwitchRoleIn) -> s.Token:
    raise _todo("backend", "demo persona switch")


@auth.get("/personas", response_model=list[s.UserOut])
async def personas() -> list[s.UserOut]:
    """Seeded demo accounts, for the role switcher."""
    raise _todo("backend", "seeded persona list")


# --------------------------------------------------------------------------- #
reports = APIRouter(prefix="/reports", tags=["reports"])


@reports.post("/precheck", response_model=s.PrecheckOut)
async def precheck(payload: s.PrecheckIn) -> s.PrecheckOut:
    """Both intake intercepts, before anything is filed.

    Returns an announced project covering this location and category, and any
    open report close enough to be the same problem.
    """
    raise _todo("core", "reverse project lookup + near-duplicate detection")


@reports.post("", response_model=s.ReportOut, status_code=201)
async def create_report(payload: s.ReportCreateIn) -> s.ReportOut:
    raise _todo("core", "intake: classify, snap to node, cluster, route")


@reports.get("/mine", response_model=list[s.ReportOut])
async def my_reports() -> list[s.ReportOut]:
    raise _todo("core", "reports filed by the current user")


@reports.get("/{report_id}", response_model=s.ReportOut)
async def get_report(report_id: uuid.UUID) -> s.ReportOut:
    raise _todo("core", "report detail")


@reports.post("/{report_id}/upvote", response_model=s.ReportOut)
async def upvote(report_id: uuid.UUID) -> s.ReportOut:
    """One per user per report; verified accounts weigh more."""
    raise _todo("core", "upvote")


# --------------------------------------------------------------------------- #
projects = APIRouter(prefix="/projects", tags=["projects"])


@projects.get("", response_model=list[s.ProjectOut])
async def list_projects(status_filter: str | None = None) -> list[s.ProjectOut]:
    raise _todo("backend", "project list")


@projects.get("/conflicts", response_model=list[s.ConflictOut])
async def conflicts() -> list[s.ConflictOut]:
    """Intersecting geometry plus overlapping date windows. No model involved."""
    raise _todo("backend", "multi-agency conflict detection")


@projects.get("/{project_id}", response_model=s.ProjectDetailOut)
async def get_project(project_id: uuid.UUID) -> s.ProjectDetailOut:
    raise _todo("backend", "project detail with issues in radius")


@projects.post("/{project_id}/follow", response_model=s.ProjectOut)
async def follow_project(project_id: uuid.UUID) -> s.ProjectOut:
    raise _todo("backend", "follow instead of filing a duplicate")


# --------------------------------------------------------------------------- #
work_orders = APIRouter(prefix="/work-orders", tags=["field"])


@work_orders.get("", response_model=list[s.WorkOrderOut])
async def list_work_orders(mine: bool = True) -> list[s.WorkOrderOut]:
    raise _todo("backend", "field queue")


@work_orders.post("/{work_order_id}/resolve", response_model=s.WorkOrderOut)
async def resolve_work_order(
    work_order_id: uuid.UUID, payload: s.WorkOrderResolveIn
) -> s.WorkOrderOut:
    """Photo proof is mandatory."""
    raise _todo("backend", "resolve with photo proof")


# --------------------------------------------------------------------------- #
public = APIRouter(prefix="/public", tags=["public"])


@public.get("/feed", response_model=list[s.PublicReportOut])
async def public_feed(
    bbox: str | None = Query(None, description="south,west,north,east"),
    limit: int = Query(100, le=500),
) -> list[s.PublicReportOut]:
    """Fuzzed locations, anonymous by default. No auth."""
    raise _todo("core", "public feed")


@public.get("/accountability", response_model=s.AccountabilityOut)
async def accountability() -> s.AccountabilityOut:
    """Open performance data, per department and ward."""
    raise _todo("backend", "accountability statistics")


# Real implementations live in their own modules; the rest remain stubs that
# return 501 naming the owning track.
for r in (auth, config_router, reports, issues_router, nodes_router, projects, work_orders, public):
    api_router.include_router(r)
