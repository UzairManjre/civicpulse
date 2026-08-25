"""Data integrity, run as tests.

Shares its check list with tools/audit_data.py so there is exactly one
definition of what "correct data" means. Adding a check there adds it here.

These run against whatever the current database holds. They are the layer that
caught five defects the unit tests could not see, because each one lived in the
relationship between rows rather than inside any function.
"""

from __future__ import annotations

import pytest
from sqlalchemy import text

from app.db.session import engine
from tools.audit_data import CHECKS


@pytest.fixture(scope="module")
def seeded():
    """Skip rather than fail on an unseeded database, so a fresh clone running
    `pytest` gets a clear message instead of 37 mysterious failures.

    Uses its own short-lived connection deliberately: borrowing the shared one
    would leave an open transaction on it, and the graph fixtures need to start
    their own.
    """
    with engine.connect() as conn:
        if not conn.execute(text("SELECT count(*) FROM infra_node")).scalar():
            pytest.skip("Database is empty - run `python -m app.seed.seed --reset` first")
    return True


@pytest.mark.parametrize(
    ("group", "label", "sql"),
    CHECKS,
    ids=[f"{g}:{label[:48]}" for g, label, _ in CHECKS],
)
def test_no_offending_rows(seeded, group, label, sql):
    with engine.connect() as conn:
        count = conn.execute(text(sql)).scalar() or 0
    assert count == 0, f"[{group}] {label}: {count} offending row(s)"


def test_the_audit_tool_agrees(seeded):
    """The tool and the suite must never diverge."""
    from tools.audit_data import run

    assert run() == []


def test_seed_produced_a_usable_ward(seeded):
    """A smoke check on volume. Zero rows pass every integrity check above."""
    with engine.connect() as conn:
        counts = {
            table: conn.execute(text(f"SELECT count(*) FROM {table}")).scalar()
            for table in ("infra_node", "infra_edge", "issue", "report", "project", "app_user")
        }

    assert counts["infra_node"] >= 30, "graph too small to demonstrate propagation"
    assert counts["infra_edge"] >= 40
    assert counts["issue"] >= 10
    assert counts["report"] >= 15
    assert counts["project"] >= 4, "need at least the conflict pair and the intercept project"
    assert counts["app_user"] >= 10


def test_the_demo_scenarios_actually_exist(seeded):
    """The three set pieces the product is demonstrated with.

    If any of these silently stops holding, the system is still 'working' and
    the demo is dead. Worth asserting explicitly.
    """
    with engine.connect() as conn:
        clusters = conn.execute(text("SELECT count(*) FROM issue WHERE report_count > 1")).scalar()
        recurring = conn.execute(text("SELECT count(*) FROM issue WHERE is_recurring")).scalar()
        confirmed_cause = conn.execute(
            text(
                "SELECT count(*) FROM issue WHERE root_cause_verdict='confirmed' "
                "AND root_cause_node_id IS NOT NULL"
            )
        ).scalar()
        pending_cause = conn.execute(
            text(
                "SELECT count(*) FROM issue WHERE root_cause_verdict='pending' "
                "AND root_cause_summary IS NOT NULL"
            )
        ).scalar()
        conflicts = conn.execute(
            text("""
                SELECT count(*) FROM project a JOIN project b ON a.id < b.id
                 WHERE ST_Intersects(a.geom, b.geom)
                   AND a.starts_on <= b.expected_completion
                   AND b.starts_on <= a.expected_completion
                   AND a.department_id <> b.department_id
            """)
        ).scalar()

    assert clusters >= 2, "no multi-report clusters: clustering has nothing to show"
    assert recurring >= 1, "no recurring location: the 'stop patching' story is gone"
    assert confirmed_cause >= 1, "no confirmed root cause: what-if has nothing to remove"
    assert pending_cause >= 1, "nothing left pending: the confirm/reject gate cannot be demoed"
    assert conflicts >= 1, "no multi-agency conflict between departments"


def test_the_backlog_looks_like_a_real_one(seeded):
    """A ward where every issue sits in one status, or every SLA is breached,
    is not a demo of a working system - it is a demo of a broken one.

    An earlier seed produced exactly that: 15 issues, all `submitted`, no work
    orders at all, and nothing awaiting citizen verification. The system was
    functioning perfectly and had nothing to show for it.
    """
    with engine.connect() as conn:
        statuses = dict(conn.execute(text("SELECT status, count(*) FROM issue GROUP BY 1")).all())
        work_orders = dict(
            conn.execute(text("SELECT status, count(*) FROM work_order GROUP BY 1")).all()
        )
        sla = dict(
            conn.execute(
                text("""
                    SELECT CASE WHEN sla_deadline < now() THEN 'breached'
                                WHEN sla_deadline < now() + interval '24 hours' THEN 'due_soon'
                                ELSE 'ok' END, count(*)
                      FROM issue
                     WHERE status IN ('submitted','acknowledged','assigned',
                                      'in_progress','reopened')
                     GROUP BY 1
                """)
            ).all()
        )

    assert len(statuses) >= 4, f"pipeline barely visible, statuses present: {statuses}"
    assert statuses.get("resolved", 0) >= 1, (
        "nothing awaiting citizen verification - the step that distinguishes this "
        "from a system where the department closes its own work"
    )
    assert sum(work_orders.values()) >= 3, "field queue is empty"
    assert len(work_orders) >= 2, f"work orders all in one state: {work_orders}"

    assert len(sla) >= 3, f"no spread of SLA pressure: {sla}"
    breached_share = sla.get("breached", 0) / max(1, sum(sla.values()))
    assert breached_share < 0.75, (
        f"{breached_share:.0%} of open issues breached - if everything is red, nothing is"
    )


def test_resolved_work_carries_photo_proof(seeded):
    """Resolution without evidence is a claim, not a fix - and its absence is
    itself a signal the accountability check looks for."""
    with engine.connect() as conn:
        unproven = conn.execute(
            text(
                "SELECT count(*) FROM work_order "
                "WHERE status='done' AND resolution_photo_url IS NULL"
            )
        ).scalar()
    assert unproven == 0
