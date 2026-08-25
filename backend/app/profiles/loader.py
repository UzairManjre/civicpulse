"""Active-profile resolution.

The profile lives in the database so an admin can switch it at runtime. Code
definitions in definitions.py are the seed source and the fallback when the
table is empty (fresh database, or a test that never seeded).
"""

import logging

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.db.models import DomainProfile
from app.profiles.definitions import PROFILES
from app.profiles.schema import DomainProfileDef

log = logging.getLogger(__name__)

#: Cleared by set_active_profile(); avoids a query per request without needing
#: a cache server for a single small row.
_cache: dict[str, DomainProfileDef] = {}


def _row_to_def(row: DomainProfile) -> DomainProfileDef:
    return DomainProfileDef.model_validate(
        {
            "key": row.key,
            "name": row.name,
            "terminology": row.terminology,
            "categories": row.categories,
            "category_relationships": row.category_relationships,
            "statuses": row.statuses,
            "sla_hours": row.sla_matrix,
            "node_types": row.node_types,
            "departments": row.departments,
        }
    )


def get_active_profile(db: Session) -> DomainProfileDef:
    if "active" in _cache:
        return _cache["active"]

    row = db.execute(
        select(DomainProfile).where(DomainProfile.is_active.is_(True)).limit(1)
    ).scalar_one_or_none()

    if row is not None:
        profile = _row_to_def(row)
    else:
        fallback = settings.active_domain_profile
        log.warning("No active domain profile in database; falling back to '%s'", fallback)
        profile = PROFILES[fallback]

    _cache["active"] = profile
    return profile


def set_active_profile(db: Session, key: str) -> DomainProfileDef:
    """Switch profiles. Exactly one row is active at a time."""
    if key not in PROFILES:
        known = ", ".join(sorted(PROFILES))
        raise ValueError(f"Unknown domain profile '{key}'. Known profiles: {known}")

    rows = db.execute(select(DomainProfile)).scalars().all()
    target = None
    for row in rows:
        row.is_active = row.key == key
        if row.key == key:
            target = row
    if target is None:
        raise ValueError(f"Domain profile '{key}' is not seeded in this database")

    db.commit()
    invalidate()
    return get_active_profile(db)


def invalidate() -> None:
    _cache.clear()
