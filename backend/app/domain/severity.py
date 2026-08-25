"""Deriving an issue's severity from its evidence.

An issue is as severe as its worst report. This sounds obvious and was not how
the first cut behaved: severity was taken from whichever report happened to
arrive first, so a cluster whose opening report was a medium-severity pothole
stayed medium even after a high-severity drainage report joined it.

Because severity is a hard tier in scoring (nothing below can outrank anything
above - see app/domain/scoring.py), that single wrong field pushed the ward's
largest, recurring, multi-department problem below unrelated single-report
tickets. The scoring was behaving exactly as designed; it was being fed a
severity that did not describe the issue.

Taking the maximum is also the safe direction to be wrong in. Over-stating
severity costs an officer a few seconds of triage; under-stating it buries a
hazard.
"""

from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.enums import SEVERITY_RANK, Severity
from app.db.models import Issue, Report


def worst(severities: list[Severity | str | None]) -> Severity:
    """Highest severity present, defaulting to medium when there is nothing."""
    present = [Severity(s) for s in severities if s]
    if not present:
        return Severity.MEDIUM
    return max(present, key=lambda s: SEVERITY_RANK[s])


def derive_for_issue(db: Session, issue_id: uuid.UUID) -> Severity:
    rows = db.execute(select(Report.severity).where(Report.issue_id == issue_id)).all()
    return worst([row[0] for row in rows])


def apply_to_issue(db: Session, issue: Issue, *, commit: bool = False) -> Severity:
    """Recompute and store. Call whenever an issue's report set changes."""
    derived = derive_for_issue(db, issue.id)
    if issue.severity != derived:
        issue.severity = derived
    if commit:
        db.commit()
    return derived
