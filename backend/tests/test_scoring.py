"""Priority scoring invariants.

The tier test is the one that matters. If popularity can ever outrank danger,
the prioritisation stops being defensible and the product loses the argument it
is built on.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from app.db.enums import Severity
from app.domain import scoring
from app.domain.severity import worst

NOW = datetime(2026, 8, 25, tzinfo=UTC)


def score(
    severity=Severity.MEDIUM,
    blast_radius=0.0,
    people=0,
    nodes=0,
    reports=1,
    upvotes=0,
    verified_ratio=0.0,
    age_days=0.0,
    recurring=False,
):
    return scoring.compute(
        severity=severity,
        blast_radius=blast_radius,
        people_affected=people,
        downstream_nodes=nodes,
        report_count=reports,
        upvote_count=upvotes,
        verified_ratio=verified_ratio,
        first_seen_at=NOW - timedelta(days=age_days),
        is_recurring=recurring,
        now=NOW,
    )


# --------------------------------------------------------------------------- #
# The invariant
# --------------------------------------------------------------------------- #


def test_severity_tier_cannot_be_bought_by_popularity():
    """A maximally loud low-severity issue must still lose to a silent high one."""
    loud_low = score(
        severity=Severity.LOW,
        blast_radius=99.0,
        nodes=50,
        reports=500,
        upvotes=5000,
        verified_ratio=1.0,
        age_days=365,
        recurring=True,
    )
    quiet_high = score(severity=Severity.HIGH)

    assert loud_low.score < quiet_high.score


@pytest.mark.parametrize(
    ("lower", "higher"),
    [
        (Severity.LOW, Severity.MEDIUM),
        (Severity.MEDIUM, Severity.HIGH),
        (Severity.HIGH, Severity.CRITICAL),
    ],
)
def test_every_adjacent_tier_boundary_holds(lower, higher):
    maxed = score(
        severity=lower,
        blast_radius=99.0,
        nodes=50,
        reports=500,
        upvotes=5000,
        verified_ratio=1.0,
        age_days=365,
        recurring=True,
    )
    bare = score(severity=higher)

    assert maxed.score < bare.score


# --------------------------------------------------------------------------- #
# Ordering within a tier
# --------------------------------------------------------------------------- #


def test_blast_radius_orders_within_a_tier():
    assert score(blast_radius=3.0, nodes=12).score > score(blast_radius=0.2, nodes=1).score


def test_age_raises_priority_so_issues_do_not_go_stale():
    assert score(age_days=10).score > score(age_days=0).score


def test_recurrence_raises_priority():
    assert score(recurring=True).score > score(recurring=False).score


def test_verified_reporters_weigh_more_than_anonymous_ones():
    assert score(upvotes=20, verified_ratio=1.0).score > score(upvotes=20, verified_ratio=0.0).score


def test_report_count_has_diminishing_returns():
    """The 100th report on one pothole must not dominate the ward.

    Compared as marginal gain - one extra report early against one extra report
    late. An earlier version of this test compared 1->3 against 3->100, which
    measures interval width rather than diminishing returns and fails against
    a curve that is behaving correctly.
    """
    gain_early = score(reports=2).score - score(reports=1).score
    gain_late = score(reports=101).score - score(reports=100).score

    assert gain_early > gain_late
    # And the curve is bounded: 100 reports cannot lift an issue a whole tier.
    assert score(reports=100).score < score(severity=Severity.HIGH, reports=1).score


def test_terms_are_retained_for_the_explanation():
    result = score(blast_radius=2.0, nodes=8, reports=4, age_days=5)
    keys = {t.key for t in result.terms}

    assert keys == {"blast_radius", "reports", "upvotes", "age", "recurrence"}
    assert all(t.contribution == pytest.approx(t.value * t.weight) for t in result.terms)


def test_explanation_leads_with_severity_and_names_real_drivers():
    result = score(severity=Severity.HIGH, blast_radius=3.0, nodes=9, people=4200, reports=4)

    assert result.reason.startswith("High severity")
    assert "9 downstream assets" in result.reason
    assert "4.2k people" in result.reason


# --------------------------------------------------------------------------- #
# Severity derivation
# --------------------------------------------------------------------------- #


def test_issue_severity_is_its_worst_report():
    assert worst([Severity.LOW, Severity.HIGH, Severity.MEDIUM]) is Severity.HIGH


def test_severity_ignores_missing_values():
    assert worst([None, Severity.MEDIUM, None]) is Severity.MEDIUM


def test_severity_defaults_to_medium_when_there_is_no_evidence():
    assert worst([]) is Severity.MEDIUM
