"""Domain configuration, and the live profile switch.

The frontend reads every user-facing label from here rather than hardcoding it.
That is what makes switching `urban_ward` to `campus` reconfigure the running
application instead of just relabelling one admin screen - and it is a far
stronger demonstration of domain independence than a half-built form builder
would have been, at a fraction of the cost.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.api.v1 import schemas as s
from app.db.session import get_db
from app.profiles.definitions import PROFILES
from app.profiles.loader import get_active_profile, set_active_profile
from app.profiles.schema import DomainProfileDef

router = APIRouter(prefix="/config", tags=["config"])


def _to_out(profile: DomainProfileDef) -> s.ProfileOut:
    return s.ProfileOut(
        key=profile.key,
        name=profile.name,
        terminology=profile.terminology,
        categories=[
            s.CategoryOut(key=c.key, label=c.label, department=c.department)
            for c in profile.categories
        ],
        statuses=[
            s.StatusOut(key=st.key, label=st.label, is_open=st.is_open) for st in profile.statuses
        ],
        node_types=[n.model_dump() for n in profile.node_types],
        available_profiles=sorted(PROFILES),
    )


@router.get("/profile", response_model=s.ProfileOut)
def get_profile(db: Session = Depends(get_db)) -> s.ProfileOut:
    return _to_out(get_active_profile(db))


@router.post("/profile", response_model=s.ProfileOut)
def switch_profile(payload: s.SwitchProfileIn, db: Session = Depends(get_db)) -> s.ProfileOut:
    try:
        return _to_out(set_active_profile(db, payload.key))
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
