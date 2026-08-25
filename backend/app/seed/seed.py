"""Populate a database with a working ward.

    python -m app.seed.seed --reset
    python -m app.seed.seed --reset --profile campus
    python -m app.seed.seed --reset --refresh-osm     # re-pull from Overpass

Order matters: profiles, then geography, then people, then the graph, then the
content that hangs off the graph.

On clustering: this seeder groups reports into issues using the authored
`group` field rather than running them through the real clustering service.
That is deliberate for now - it gets the database populated so the graph engine
and the frontend have something to work against - and the seeder gains a
--via-intake mode once intake exists, at which point the seed also becomes an
end-to-end test of clustering rather than a fixture that assumes it works.
"""

from __future__ import annotations

import argparse
import logging
import random
import sys
import uuid
from datetime import UTC, datetime, timedelta

import bcrypt
from shapely import wkt as shapely_wkt
from shapely.geometry import Point, box
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.config import settings
from app.db.enums import (
    ActorType,
    AITaskType,
    Channel,
    ClassifiedBy,
    IssueStatus,
    RootCauseVerdict,
    Severity,
    UserRole,
    Visibility,
    WorkOrderStatus,
)
from app.db.models import (
    AIResult,
    Department,
    DomainProfile,
    InfraEdge,
    InfraNode,
    Issue,
    Project,
    Report,
    ReportUpvote,
    TimelineEvent,
    User,
    Ward,
    WorkOrder,
)
from app.db.session import SessionLocal
from app.domain.ranking import refresh_open_issues
from app.domain.severity import worst as worst_severity
from app.geo.util import clamp_into, fuzz_for_public, jitter, point_along
from app.profiles.definitions import PROFILES
from app.profiles.schema import DomainProfileDef
from app.seed import content
from app.seed.osm_import import VADODARA_WARD_BBOX, build_from_osm, fetch_osm
from app.seed.overlay import build_overlay

log = logging.getLogger("seed")

DEMO_PASSWORD = "civicpulse"
WARD_NAME = "Vadodara Ward 3 (Alkapuri / Race Course)"
WARD_CODE = "VAD-W3"

#: Tables are truncated in dependency order on --reset.
TRUNCATE_ORDER = [
    "report_upvote",
    "timeline_event",
    "ai_result",
    "work_order",
    "report",
    "issue_department",
    "issue",
    "project",
    "infra_edge",
    "infra_node",
    "app_user",
    "department",
    "ward",
    "domain_profile",
]


def now() -> datetime:
    return datetime.now(UTC)


def hash_password(raw: str) -> str:
    return bcrypt.hashpw(raw.encode(), bcrypt.gensalt()).decode()


def geom_from_wkt(wkt_str: str):
    return func.ST_GeomFromText(wkt_str, 4326)


def reset(db: Session) -> None:
    db.execute(text(f"TRUNCATE {', '.join(TRUNCATE_ORDER)} RESTART IDENTITY CASCADE"))
    db.commit()
    log.info("Truncated %d tables", len(TRUNCATE_ORDER))


# --------------------------------------------------------------------------- #


def seed_profiles(db: Session, active_key: str) -> DomainProfileDef:
    for key, profile in PROFILES.items():
        db.add(
            DomainProfile(
                key=key,
                name=profile.name,
                is_active=(key == active_key),
                terminology=profile.terminology,
                categories=[c.model_dump() for c in profile.categories],
                category_relationships=[r.model_dump() for r in profile.category_relationships],
                statuses=[s.model_dump(mode="json") for s in profile.statuses],
                sla_matrix=profile.sla_hours,
                node_types=[n.model_dump() for n in profile.node_types],
                departments=[d.model_dump() for d in profile.departments],
            )
        )
    db.commit()
    log.info("Seeded %d domain profiles (active: %s)", len(PROFILES), active_key)
    return PROFILES[active_key]


def seed_ward(db: Session) -> Ward:
    south, west, north, east = VADODARA_WARD_BBOX
    boundary = box(west, south, east, north)
    ward = Ward(
        name=WARD_NAME,
        code=WARD_CODE,
        population=148_000,
        boundary=geom_from_wkt(f"MULTIPOLYGON((({_ring(boundary)})))"),
    )
    db.add(ward)
    db.commit()
    db.refresh(ward)
    log.info("Seeded ward %s", ward.code)
    return ward


def _ring(poly) -> str:
    return ", ".join(f"{x} {y}" for x, y in poly.exterior.coords)


def seed_departments(db: Session, profile: DomainProfileDef) -> dict[str, Department]:
    out: dict[str, Department] = {}
    for spec in profile.departments:
        dept = Department(
            name=spec.name,
            code=spec.code,
            categories=spec.categories,
            sla_hours=profile.sla_hours,
        )
        db.add(dept)
        out[spec.code] = dept
    db.commit()
    log.info("Seeded %d departments", len(out))
    return out


def seed_users(
    db: Session, ward: Ward, departments: dict[str, Department]
) -> tuple[dict[str, User], list[User]]:
    password = hash_password(DEMO_PASSWORD)
    staff: dict[str, User] = {}
    for spec in content.USERS:
        user = User(
            name=spec.name,
            email=spec.email,
            password_hash=password,
            role=UserRole(spec.role),
            is_verified=True,
            department_id=departments[spec.department].id if spec.department else None,
            ward_id=ward.id,
        )
        db.add(user)
        staff[spec.email] = user

    citizens: list[User] = []
    for spec in content.CITIZENS:
        user = User(
            name=spec.name,
            email=spec.email,
            password_hash=password,
            role=UserRole.CITIZEN,
            is_verified=spec.is_verified,
            ward_id=ward.id,
        )
        db.add(user)
        citizens.append(user)

    db.commit()
    log.info("Seeded %d staff and %d citizens", len(staff), len(citizens))
    return staff, citizens


def seed_graph(db: Session, ward: Ward, refresh_osm: bool) -> dict[str, InfraNode]:
    osm = fetch_osm(refresh=refresh_osm)
    road_specs, road_edges = build_from_osm(osm)
    overlay_specs, overlay_edges = build_overlay(road_specs)

    by_ref: dict[str, InfraNode] = {}
    for spec in road_specs + overlay_specs:
        node = InfraNode(
            name=spec.name,
            type=spec.type,
            ward_id=ward.id,
            geom=geom_from_wkt(spec.wkt),
            criticality=spec.criticality,
            population_served=spec.population_served,
            attributes=spec.attributes,
            external_ref=spec.external_ref,
        )
        db.add(node)
        by_ref[spec.external_ref] = node
    db.commit()

    edges = 0
    for spec in road_edges + overlay_edges:
        source, target = by_ref.get(spec.source_ref), by_ref.get(spec.target_ref)
        if source is None or target is None or source.id == target.id:
            continue
        db.add(
            InfraEdge(
                source_node_id=source.id,
                target_node_id=target.id,
                dependency_type=spec.dependency_type,
                weight=spec.weight,
                note=spec.note,
            )
        )
        edges += 1
    db.commit()
    log.info("Seeded %d infrastructure nodes and %d edges", len(by_ref), edges)
    return by_ref


def _road_geometries(db: Session) -> dict[str, object]:
    """Name -> shapely geometry, for positioning authored content on real roads."""
    rows = db.execute(
        select(InfraNode.name, func.ST_AsText(InfraNode.geom)).where(
            InfraNode.type.in_(["road_segment", "junction"])
        )
    ).all()
    return {name: shapely_wkt.loads(wkt_str) for name, wkt_str in rows}


def seed_projects(
    db: Session, ward: Ward, departments: dict[str, Department], roads: dict[str, object]
) -> list[Project]:
    today = now().date()
    out = []
    for spec in content.PROJECTS:
        geom = roads.get(spec.along_road)
        if geom is None:
            log.warning("Project %s: road %s not found, skipping", spec.name, spec.along_road)
            continue
        # Buffer the road centreline into an impact area. Degrees, so scale the
        # metre buffer by latitude - crude, but the demo ward is 3km across.
        buffer_deg = spec.buffer_m / 111_320.0
        area = geom.buffer(buffer_deg)
        project = Project(
            name=spec.name,
            type=spec.type,
            description=spec.description,
            department_id=departments[spec.department].id
            if spec.department in departments
            else None,
            ward_id=ward.id,
            status=spec.status,
            geom=geom_from_wkt(area.wkt),
            addresses_categories=spec.addresses_categories,
            starts_on=today + timedelta(days=spec.starts_in_days),
            expected_completion=today + timedelta(days=spec.completes_in_days),
            budget_inr=spec.budget_inr,
            follower_count=random.randint(0, 40),
        )
        db.add(project)
        out.append(project)
    db.commit()
    log.info("Seeded %d projects", len(out))
    return out


# --------------------------------------------------------------------------- #


def _nearest_node(point: Point, nodes: list[tuple[uuid.UUID, object, str]]) -> uuid.UUID | None:
    best, best_d = None, float("inf")
    for node_id, geom, _ in nodes:
        d = geom.distance(point)
        if d < best_d:
            best, best_d = node_id, d
    return best


def seed_reports(
    db: Session,
    ward: Ward,
    profile: DomainProfileDef,
    departments: dict[str, Department],
    citizens: list[User],
    roads: dict[str, object],
) -> dict[str, uuid.UUID]:
    """Create issues and their evidence.

    Reports sharing an authored group become one issue; ungrouped reports each
    become an issue of one. Both paths run through the same code, which is the
    point of R6 - there is no separate notion of a clustered vs unclustered
    thing anywhere in the system.
    """
    node_rows = db.execute(
        select(InfraNode.id, func.ST_AsText(InfraNode.geom), InfraNode.type)
    ).all()
    nodes = [(nid, shapely_wkt.loads(w), t) for nid, w, t in node_rows]

    rng = random.Random(20260825)
    south, west, north, east = VADODARA_WARD_BBOX
    ward_area = box(west, south, east, north)
    grouped: dict[str, list[content.ReportSpec]] = {}
    singles: list[content.ReportSpec] = []
    for spec in content.ALL_REPORTS:
        if spec.group:
            grouped.setdefault(spec.group, []).append(spec)
        else:
            singles.append(spec)

    batches = list(grouped.values()) + [[s] for s in singles]
    issue_seq, report_seq = 0, 0
    issue_by_group: dict[str, uuid.UUID] = {}

    for batch in batches:
        first = min(batch, key=lambda s: -s.days_ago)
        road = roads.get(first.along_road)
        if road is None:
            log.warning("Road %s not found; skipping %d report(s)", first.along_road, len(batch))
            continue

        category_def = profile.category(first.category)
        dept_code = category_def.department if category_def else None
        department = departments.get(dept_code) if dept_code else None

        # An issue is as severe as its worst report, and the SLA follows from
        # that - so both are settled here, before the deadline is calculated.
        severity = worst_severity(
            [
                (
                    profile.category(spec.category).default_severity
                    if profile.category(spec.category)
                    else Severity.MEDIUM
                )
                for spec in batch
            ]
        )

        anchor = point_along(road, first.at, first.offset_m)
        node_id = _nearest_node(anchor, nodes)
        opened = now() - timedelta(days=first.days_ago)

        issue_seq += 1
        issue = Issue(
            reference=f"ISS-{issue_seq:04d}",
            title=_title_for(batch, category_def.label if category_def else first.category),
            category=first.category,
            status=IssueStatus.SUBMITTED,
            severity=severity,
            ward_id=ward.id,
            node_id=node_id,
            department_id=department.id if department else None,
            geom=geom_from_wkt(anchor.wkt),
            report_count=len(batch),
            upvote_count=0,  # summed from the reports once they exist
            first_seen_at=opened,
            sla_deadline=opened + timedelta(hours=profile.sla_hours[str(severity)]),
            created_at=opened,
        )
        db.add(issue)
        db.flush()
        if first.group:
            issue_by_group[first.group] = issue.id

        db.add(
            TimelineEvent(
                subject_type="issue",
                subject_id=issue.id,
                actor_type=ActorType.SYSTEM,
                verb="issue.created",
                summary=f"Issue opened from {len(batch)} report(s)",
                visibility=Visibility.PUBLIC,
                created_at=opened,
            )
        )

        for spec in batch:
            report_seq += 1
            reporter = rng.choice(
                [c for c in citizens if c.is_verified] if spec.verified_reporter else citizens
            )
            spec_road = roads.get(spec.along_road, road)
            precise = clamp_into(
                jitter(
                    point_along(spec_road, spec.at, spec.offset_m),
                    8.0,
                    f"{spec.text[:20]}{report_seq}",
                ),
                ward_area,
            )
            filed = now() - timedelta(days=spec.days_ago)
            report_id = uuid.uuid4()
            flat, flng = fuzz_for_public(
                precise.y, precise.x, settings.public_location_fuzz_metres, report_id
            )
            spec_cat = profile.category(spec.category)

            report = Report(
                id=report_id,
                reference=f"REP-{report_seq:04d}",
                issue_id=issue.id,
                reporter_id=reporter.id,
                node_id=_nearest_node(precise, nodes),
                channel=Channel(spec.channel),
                description=spec.text,
                is_anonymous=spec.anonymous,
                geom=geom_from_wkt(precise.wkt),
                public_geom=geom_from_wkt(Point(flng, flat).wkt),
                location_label=spec.along_road,
                category=spec.category,
                severity=spec_cat.default_severity if spec_cat else Severity.MEDIUM,
                classified_by=ClassifiedBy.RULES,
                ai_reasoning="Seeded with the authored category; re-run intake to classify.",
                upvote_count=spec.upvotes,
                created_at=filed,
            )
            db.add(report)
            db.flush()

            # Count what is actually inserted rather than what was asked for.
            # A reporter cannot upvote their own report and there are only so
            # many citizens, so the requested figure and the real one diverge -
            # and a counter that disagrees with its own rows is worse than no
            # counter, because every downstream number inherits the lie.
            eligible = [c for c in citizens if c.id != reporter.id]
            voters = rng.sample(eligible, min(spec.upvotes, len(eligible)))
            for voter in voters:
                db.add(ReportUpvote(report_id=report.id, user_id=voter.id, created_at=filed))
            report.upvote_count = len(voters)

            db.add(
                TimelineEvent(
                    subject_type="issue",
                    subject_id=issue.id,
                    actor_type=ActorType.USER,
                    actor_id=reporter.id,
                    verb="report.filed",
                    summary=spec.text[:140],
                    payload={"report_reference": report.reference, "channel": spec.channel},
                    visibility=Visibility.PUBLIC,
                    created_at=filed,
                )
            )

    db.flush()
    # Roll the real per-report totals up to their issues.
    for issue_id in db.execute(select(Issue.id)).scalars().all():
        total = db.execute(
            select(func.coalesce(func.sum(Report.upvote_count), 0)).where(
                Report.issue_id == issue_id
            )
        ).scalar_one()
        db.get(Issue, issue_id).upvote_count = total

    db.commit()
    log.info("Seeded %d issues from %d reports", issue_seq, report_seq)
    return issue_by_group


def seed_root_causes(db: Session, issue_by_group: dict[str, uuid.UUID], reviewer: User) -> None:
    """Attach hypotheses, and sign off the one the demo needs already decided."""
    for spec in content.ROOT_CAUSES:
        issue_id = issue_by_group.get(spec.group)
        if issue_id is None:
            continue
        node_id = db.execute(select(InfraNode.id).where(InfraNode.name == spec.node_name)).scalar()
        if node_id is None:
            log.warning("Root cause node %s not found", spec.node_name)
            continue

        issue = db.get(Issue, issue_id)
        issue.root_cause_summary = spec.summary
        issue.root_cause_explanation = spec.explanation
        issue.root_cause_confidence = spec.confidence
        issue.root_cause_verdict = RootCauseVerdict(spec.verdict)
        if spec.verdict == "confirmed":
            issue.root_cause_node_id = node_id
            issue.root_cause_reviewed_by_id = reviewer.id

        db.add(
            AIResult(
                task_type=AITaskType.ROOT_CAUSE,
                model=settings.ollama_chat_model,
                prompt_version="v1",
                subject_type="issue",
                subject_id=issue.id,
                input_summary=f"{issue.report_count} reports clustered at {issue.title}",
                output={"summary": spec.summary, "implicated_node": spec.node_name},
                confidence=spec.confidence,
                explanation=spec.explanation,
                used_model=True,
                human_verdict=RootCauseVerdict(spec.verdict),
                approved_by_id=reviewer.id if spec.verdict == "confirmed" else None,
                created_at=now(),
            )
        )
        db.add(
            TimelineEvent(
                subject_type="issue",
                subject_id=issue.id,
                actor_type=ActorType.AI,
                verb="root_cause.proposed",
                summary=spec.summary,
                payload={"confidence": spec.confidence, "node": spec.node_name},
                visibility=Visibility.INTERNAL,
                created_at=now(),
            )
        )
        if spec.verdict == "confirmed":
            db.add(
                TimelineEvent(
                    subject_type="issue",
                    subject_id=issue.id,
                    actor_type=ActorType.USER,
                    actor_id=reviewer.id,
                    verb="root_cause.confirmed",
                    summary=f"Confirmed: {spec.summary}",
                    visibility=Visibility.INTERNAL,
                    created_at=now(),
                )
            )
    db.commit()
    log.info("Seeded %d root cause hypotheses", len(content.ROOT_CAUSES))


def _title_for(batch: list[content.ReportSpec], category_label: str) -> str:
    where = batch[0].along_road
    if len(batch) == 1:
        return f"{category_label} - {where}"
    return f"{category_label} and {len(batch) - 1} related report(s) - {where}"


def seed_lifecycle(db: Session, staff: dict[str, User], departments: dict[str, Department]) -> None:
    """Advance a realistic slice of the backlog through the status pipeline.

    Seeding everything as `submitted` left the pipeline invisible: no work
    orders, an empty field queue, a status filter with one value, and nothing
    awaiting citizen verification - which is the step that most distinguishes
    this from a system where the department closes its own tickets.

    Issues are advanced by priority rank so the states land on the rows a
    reviewer actually looks at, and deterministically so the demo is the same
    every run.
    """
    ranked = (
        db.execute(
            select(Issue)
            .where(Issue.status == IssueStatus.SUBMITTED)
            .order_by(Issue.priority_score.desc(), Issue.reference)
        )
        .scalars()
        .all()
    )
    if not ranked:
        return

    field_by_dept = {
        u.department_id: u
        for u in db.execute(select(User).where(User.role == UserRole.FIELD)).scalars().all()
    }
    officer_by_dept = {
        u.department_id: u
        for u in db.execute(select(User).where(User.role == UserRole.STAFF)).scalars().all()
    }

    # (index into the ranked list, target status)
    plan = [
        (1, IssueStatus.IN_PROGRESS),
        (2, IssueStatus.ASSIGNED),
        (3, IssueStatus.ACKNOWLEDGED),
        (4, IssueStatus.ASSIGNED),
        (5, IssueStatus.RESOLVED),  # awaiting the reporter's confirmation
        (7, IssueStatus.ACKNOWLEDGED),
    ]
    order_seq = 0

    for index, status in plan:
        if index >= len(ranked):
            continue
        issue = ranked[index]
        officer = officer_by_dept.get(issue.department_id)
        acknowledged_at = (issue.first_seen_at or now()) + timedelta(hours=6)

        issue.status = status
        db.add(
            TimelineEvent(
                subject_type="issue",
                subject_id=issue.id,
                actor_type=ActorType.USER,
                actor_id=officer.id if officer else None,
                verb="issue.acknowledged",
                summary="Acknowledged by the department",
                visibility=Visibility.PUBLIC,
                created_at=acknowledged_at,
            )
        )

        if status == IssueStatus.ACKNOWLEDGED:
            continue

        # Assigned and beyond get an owner and a work order.
        crew = field_by_dept.get(issue.department_id)
        issue.assignee_id = crew.id if crew else (officer.id if officer else None)
        order_seq += 1
        assigned_at = acknowledged_at + timedelta(hours=4)
        order = WorkOrder(
            reference=f"WO-{order_seq:04d}",
            issue_id=issue.id,
            assignee_id=crew.id if crew else None,
            status=WorkOrderStatus.OPEN,
            instructions=(
                f"Attend {issue.title}. Inspect the reported location, photograph the "
                f"defect before and after works, and confirm the cause before repair."
            ),
            due_at=issue.sla_deadline,
            created_at=assigned_at,
        )
        db.add(order)
        db.add(
            TimelineEvent(
                subject_type="issue",
                subject_id=issue.id,
                actor_type=ActorType.USER,
                actor_id=officer.id if officer else None,
                verb="issue.assigned",
                summary=f"Assigned to {crew.name if crew else 'the department'}",
                payload={"work_order": order.reference},
                visibility=Visibility.PUBLIC,
                created_at=assigned_at,
            )
        )

        if status == IssueStatus.IN_PROGRESS:
            order.status = WorkOrderStatus.IN_PROGRESS
            db.add(
                TimelineEvent(
                    subject_type="issue",
                    subject_id=issue.id,
                    actor_type=ActorType.USER,
                    actor_id=crew.id if crew else None,
                    verb="work_order.started",
                    summary="Crew on site",
                    visibility=Visibility.PUBLIC,
                    created_at=assigned_at + timedelta(hours=20),
                )
            )

        if status == IssueStatus.RESOLVED:
            resolved_at = assigned_at + timedelta(hours=30)
            order.status = WorkOrderStatus.DONE
            order.resolution_note = "Defect repaired and site cleared."
            # Photo proof is mandatory to resolve; its absence is itself a signal.
            order.resolution_photo_url = f"/uploads/seed/proof-{order.reference.lower()}.jpg"
            order.resolved_at = resolved_at
            issue.resolved_at = resolved_at
            db.add(
                TimelineEvent(
                    subject_type="issue",
                    subject_id=issue.id,
                    actor_type=ActorType.USER,
                    actor_id=crew.id if crew else None,
                    verb="issue.resolved",
                    summary="Marked resolved with photo proof - awaiting the reporter",
                    payload={"photo": order.resolution_photo_url},
                    visibility=Visibility.PUBLIC,
                    created_at=resolved_at,
                )
            )

    db.commit()
    log.info(
        "Advanced %d issues through the pipeline, created %d work orders", len(plan), order_seq
    )


def seed_history(
    db: Session,
    ward: Ward,
    profile: DomainProfileDef,
    departments: dict[str, Department],
    roads: dict[str, object],
) -> None:
    """Resolved issues, so recurrence flagging has real history to read."""
    node_rows = db.execute(
        select(InfraNode.id, func.ST_AsText(InfraNode.geom), InfraNode.type)
    ).all()
    nodes = [(nid, shapely_wkt.loads(w), t) for nid, w, t in node_rows]

    seq = 9000
    for spec in content.HISTORY:
        road = roads.get(spec.along_road)
        if road is None:
            continue
        seq += 1
        anchor = point_along(road, spec.at, 10.0)
        opened = now() - timedelta(days=spec.opened_days_ago)
        resolved = now() - timedelta(days=spec.resolved_days_ago)
        category_def = profile.category(spec.category)
        department = departments.get(spec.department)

        issue = Issue(
            reference=f"ISS-{seq}",
            title=spec.title,
            category=spec.category,
            status=IssueStatus.VERIFIED,
            severity=category_def.default_severity if category_def else Severity.MEDIUM,
            ward_id=ward.id,
            node_id=_nearest_node(anchor, nodes),
            department_id=department.id if department else None,
            geom=geom_from_wkt(anchor.wkt),
            report_count=1,
            first_seen_at=opened,
            resolved_at=resolved,
            verified_at=resolved + timedelta(days=1),
            created_at=opened,
        )
        db.add(issue)
        db.flush()
        for verb, when in (
            ("issue.created", opened),
            ("issue.resolved", resolved),
            ("issue.verified", resolved + timedelta(days=1)),
        ):
            db.add(
                TimelineEvent(
                    subject_type="issue",
                    subject_id=issue.id,
                    actor_type=ActorType.SYSTEM,
                    verb=verb,
                    visibility=Visibility.PUBLIC,
                    created_at=when,
                )
            )
    db.commit()
    log.info("Seeded %d historical resolved issues", len(content.HISTORY))


# --------------------------------------------------------------------------- #


def main() -> int:
    parser = argparse.ArgumentParser(description="Seed a CivicPulse ward")
    parser.add_argument("--reset", action="store_true", help="truncate everything first")
    parser.add_argument("--profile", default="urban_ward", choices=sorted(PROFILES))
    parser.add_argument("--refresh-osm", action="store_true", help="re-pull from Overpass")
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")

    with SessionLocal() as db:
        if args.reset:
            reset(db)
        elif db.execute(select(func.count(InfraNode.id))).scalar():
            log.error("Database already has data. Re-run with --reset.")
            return 1

        profile = seed_profiles(db, args.profile)
        ward = seed_ward(db)
        departments = seed_departments(db, profile)
        staff, citizens = seed_users(db, ward, departments)
        seed_graph(db, ward, refresh_osm=args.refresh_osm)
        roads = _road_geometries(db)
        seed_projects(db, ward, departments, roads)
        groups = seed_reports(db, ward, profile, departments, citizens, roads)
        seed_root_causes(db, groups, staff["roads@vmc.gov.in"])
        seed_history(db, ward, profile, departments, roads)
        # Ranking first: the lifecycle plan advances issues by priority, so the
        # states land on the rows a reviewer actually looks at.
        refresh_open_issues(db)
        seed_lifecycle(db, staff, departments)
        refresh_open_issues(db)

    print()
    print("Seed complete.")
    print(f"  Every account's password is '{DEMO_PASSWORD}' - demo only.")
    print("  Sign in as admin@vmc.gov.in, roads@vmc.gov.in, or meera@example.com.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
