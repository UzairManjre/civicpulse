"""Adversarial data audit.

    python -m tools.audit_data          # human-readable
    python -m tools.audit_data --quiet  # exit code only, for CI

Every check is written to return the number of rows that are WRONG, so zero is
always the passing answer and a new check cannot be added ambiguously.

This exists because the unit tests were green while the seeded database
contained five real defects: upvote counters that disagreed with their own rows,
a critical issue carrying a 168-hour SLA instead of 24, junctions and reports
placed up to 700m outside the ward, and three pairs of reports metres apart that
should have been one issue. None of those are catchable by testing functions in
isolation - they only appear when you interrogate the data the system actually
produced. tests/test_data_integrity.py runs the same checks in CI.
"""

from __future__ import annotations

import argparse
import sys

from sqlalchemy import text

from app.db.session import engine

#: Statuses where an issue is still being worked. Repeated inline because these
#: checks are deliberately written in raw SQL - they must be able to catch a bug
#: in the very ORM layer they would otherwise depend on.
_OPEN = "('submitted','acknowledged','assigned','in_progress','reopened')"

#: Historical seeded issues use a distinct reference range and are exempt from
#: the checks that only apply to live, evidence-backed issues.
_LIVE = "reference NOT LIKE 'ISS-9%'"

_SEVERITY_RANK = (
    "CASE {t}.severity WHEN 'critical' THEN 4 WHEN 'high' THEN 3 WHEN 'medium' THEN 2 ELSE 1 END"
)

CHECKS: list[tuple[str, str, str]] = [
    # (group, description, SQL returning the count of offending rows)
    # --- referential integrity --------------------------------------------- #
    (
        "integrity",
        "reports whose issue does not exist",
        "SELECT count(*) FROM report r LEFT JOIN issue i ON i.id=r.issue_id WHERE i.id IS NULL",
    ),
    (
        "integrity",
        "issues with no reports (impossible: every report has an issue)",
        f"SELECT count(*) FROM issue i LEFT JOIN report r ON r.issue_id=i.id "
        f"WHERE r.id IS NULL AND i.{_LIVE}",
    ),
    (
        "integrity",
        "reports pointing at a missing infrastructure node",
        "SELECT count(*) FROM report r LEFT JOIN infra_node n ON n.id=r.node_id "
        "WHERE r.node_id IS NOT NULL AND n.id IS NULL",
    ),
    (
        "integrity",
        "edges pointing at missing nodes",
        "SELECT count(*) FROM infra_edge e "
        "LEFT JOIN infra_node a ON a.id=e.source_node_id "
        "LEFT JOIN infra_node b ON b.id=e.target_node_id WHERE a.id IS NULL OR b.id IS NULL",
    ),
    (
        "integrity",
        "self-referencing edges",
        "SELECT count(*) FROM infra_edge WHERE source_node_id=target_node_id",
    ),
    # --- denormalised counters --------------------------------------------- #
    (
        "counters",
        "issue.report_count disagrees with its reports",
        f"SELECT count(*) FROM issue i WHERE i.{_LIVE} "
        f"AND i.report_count <> (SELECT count(*) FROM report r WHERE r.issue_id=i.id)",
    ),
    (
        "counters",
        "report.upvote_count disagrees with its upvote rows",
        "SELECT count(*) FROM report r WHERE r.upvote_count <> "
        "(SELECT count(*) FROM report_upvote u WHERE u.report_id=r.id)",
    ),
    (
        "counters",
        "issue.upvote_count disagrees with the sum of its reports",
        f"SELECT count(*) FROM issue i WHERE i.{_LIVE} AND i.upvote_count <> "
        f"COALESCE((SELECT sum(r.upvote_count) FROM report r WHERE r.issue_id=i.id),0)",
    ),
    (
        "counters",
        "a user upvoting the same report twice",
        "SELECT count(*) FROM (SELECT report_id,user_id FROM report_upvote "
        "GROUP BY 1,2 HAVING count(*)>1) x",
    ),
    (
        "counters",
        "a reporter upvoting their own report",
        "SELECT count(*) FROM report_upvote u JOIN report r ON r.id=u.report_id "
        "WHERE r.reporter_id = u.user_id",
    ),
    # --- severity and SLA --------------------------------------------------- #
    (
        "severity",
        "issue.severity is not its worst report's severity",
        f"SELECT count(*) FROM issue i WHERE i.{_LIVE} AND i.severity <> ("
        f"  SELECT CASE max({_SEVERITY_RANK.format(t='r')}) WHEN 4 THEN 'critical' "
        f"  WHEN 3 THEN 'high' WHEN 2 THEN 'medium' ELSE 'low' END "
        f"  FROM report r WHERE r.issue_id=i.id)",
    ),
    (
        "severity",
        "open issue with no SLA deadline",
        f"SELECT count(*) FROM issue WHERE sla_deadline IS NULL AND status IN {_OPEN}",
    ),
    (
        "severity",
        "SLA window does not match the issue's severity tier",
        f"SELECT count(*) FROM issue i WHERE i.{_LIVE} "
        f"AND i.first_seen_at IS NOT NULL AND i.sla_deadline IS NOT NULL "
        f"AND abs(EXTRACT(EPOCH FROM (i.sla_deadline - i.first_seen_at))/3600 - "
        f"CASE i.severity WHEN 'critical' THEN 24 WHEN 'high' THEN 72 "
        f"WHEN 'medium' THEN 168 ELSE 336 END) > 1",
    ),
    # --- geometry ------------------------------------------------------------ #
    (
        "geometry",
        "invalid node geometry",
        "SELECT count(*) FROM infra_node WHERE NOT ST_IsValid(geom)",
    ),
    (
        "geometry",
        "invalid project geometry",
        "SELECT count(*) FROM project WHERE NOT ST_IsValid(geom)",
    ),
    (
        "geometry",
        "reports outside the ward boundary",
        "SELECT count(*) FROM report r, ward w WHERE NOT ST_Contains(w.boundary, r.geom)",
    ),
    (
        "geometry",
        "infrastructure outside the ward boundary",
        "SELECT count(*) FROM infra_node n, ward w WHERE NOT ST_Intersects(w.boundary, n.geom)",
    ),
    (
        "geometry",
        "issues located outside the ward boundary",
        "SELECT count(*) FROM issue i, ward w "
        "WHERE i.geom IS NOT NULL AND NOT ST_Contains(w.boundary, i.geom)",
    ),
    # --- privacy -------------------------------------------------------------- #
    (
        "privacy",
        "reports with no fuzzed public location",
        "SELECT count(*) FROM report WHERE public_geom IS NULL",
    ),
    (
        "privacy",
        "public location identical to the precise one",
        "SELECT count(*) FROM report WHERE ST_Equals(geom, public_geom)",
    ),
    (
        "privacy",
        "public location fuzzed by more than 60m (unusable distortion)",
        "SELECT count(*) FROM report "
        "WHERE ST_Distance(geom::geography, public_geom::geography) > 60",
    ),
    (
        "privacy",
        "public location fuzzed by less than 5m (protects nobody)",
        "SELECT count(*) FROM report "
        "WHERE ST_Distance(geom::geography, public_geom::geography) < 5",
    ),
    # --- scoring -------------------------------------------------------------- #
    (
        "scoring",
        "open issue with no priority explanation",
        f"SELECT count(*) FROM issue WHERE priority_reason IS NULL AND status IN {_OPEN}",
    ),
    (
        "scoring",
        "open issue never scored",
        f"SELECT count(*) FROM issue WHERE priority_score = 0 AND status IN {_OPEN}",
    ),
    (
        "scoring",
        "SEVERITY TIER VIOLATED: lower severity outranking higher",
        f"SELECT count(*) FROM issue a, issue b WHERE a.status IN {_OPEN} AND b.status IN {_OPEN} "
        f"AND {_SEVERITY_RANK.format(t='a')} < {_SEVERITY_RANK.format(t='b')} "
        f"AND a.priority_score > b.priority_score",
    ),
    (
        "scoring",
        "blast radius recorded with no downstream nodes",
        "SELECT count(*) FROM issue WHERE blast_radius > 0 AND downstream_nodes = 0",
    ),
    (
        "scoring",
        "issue flagged recurring with a count below the threshold",
        "SELECT count(*) FROM issue WHERE is_recurring AND recurrence_count < 3",
    ),
    # --- root cause ----------------------------------------------------------- #
    (
        "root_cause",
        "confirmed root cause naming no asset",
        "SELECT count(*) FROM issue WHERE root_cause_verdict='confirmed' "
        "AND root_cause_node_id IS NULL",
    ),
    (
        "root_cause",
        "confirmed root cause not connected to the issue's own node",
        "SELECT count(*) FROM issue i WHERE i.root_cause_verdict='confirmed' "
        "AND i.root_cause_node_id IS NOT NULL AND i.node_id IS NOT NULL "
        "AND NOT EXISTS (SELECT 1 FROM infra_edge e WHERE e.source_node_id=i.root_cause_node_id "
        "AND e.target_node_id=i.node_id)",
    ),
    (
        "root_cause",
        "root cause reviewed but no reviewer recorded",
        "SELECT count(*) FROM issue WHERE root_cause_verdict IN ('confirmed','rejected') "
        "AND root_cause_reviewed_by_id IS NULL",
    ),
    # --- clustering quality ---------------------------------------------------- #
    (
        "clustering",
        "separate issues that are plainly the same problem",
        f"SELECT count(*) FROM issue a JOIN issue b ON a.id < b.id "
        f"WHERE a.category = b.category AND a.{_LIVE} AND b.{_LIVE} "
        f"AND a.status IN {_OPEN} AND b.status IN {_OPEN} "
        f"AND ST_Distance(a.geom::geography, b.geom::geography) < 150 "
        f"AND abs(EXTRACT(EPOCH FROM (a.first_seen_at - b.first_seen_at))/86400) < 14",
    ),
    # --- accounts -------------------------------------------------------------- #
    (
        "accounts",
        "password stored unhashed",
        "SELECT count(*) FROM app_user WHERE password_hash NOT LIKE '$2%'",
    ),
    (
        "accounts",
        "duplicate email addresses",
        "SELECT count(*) FROM (SELECT email FROM app_user GROUP BY 1 HAVING count(*)>1) x",
    ),
    (
        "accounts",
        "staff or field worker with no department",
        "SELECT count(*) FROM app_user WHERE role IN ('staff','field') AND department_id IS NULL",
    ),
    # --- projects --------------------------------------------------------------- #
    (
        "projects",
        "project completing before it starts",
        "SELECT count(*) FROM project WHERE expected_completion < starts_on",
    ),
    (
        "projects",
        "project addressing no categories (would never intercept anything)",
        "SELECT count(*) FROM project WHERE jsonb_array_length(addresses_categories) = 0",
    ),
    (
        "projects",
        "project referencing a category the active profile does not define",
        "SELECT count(*) FROM project p, jsonb_array_elements_text(p.addresses_categories) c "
        "WHERE c NOT IN (SELECT jsonb_array_elements(categories)->>'key' "
        "FROM domain_profile WHERE is_active)",
    ),
]


def run() -> list[tuple[str, str, int | str]]:
    """Returns only the failures: (group, description, offending count)."""
    failures: list[tuple[str, str, int | str]] = []
    with engine.connect() as conn:
        for group, label, sql in CHECKS:
            try:
                count = conn.execute(text(sql)).scalar() or 0
            except Exception as exc:  # noqa: BLE001 - a broken check is a failure
                failures.append((group, label, f"query error: {exc}"))
                continue
            if count:
                failures.append((group, label, count))
    return failures


def main() -> int:
    parser = argparse.ArgumentParser(description="Audit CivicPulse data integrity")
    parser.add_argument("--quiet", action="store_true", help="print only failures")
    args = parser.parse_args()

    failures = run()
    failed = {(g, label) for g, label, _ in failures}

    if not args.quiet:
        current = None
        for group, label, _sql in CHECKS:
            if group != current:
                print(f"\n[{group}]")
                current = group
            mark = "FAIL" if (group, label) in failed else "ok  "
            print(f"  {mark}  {label}")

    print()
    if failures:
        print(f"{len(failures)} of {len(CHECKS)} checks FAILED:")
        for group, label, count in failures:
            print(f"  [{group}] {label}: {count}")
        return 1
    print(f"All {len(CHECKS)} data integrity checks passed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
