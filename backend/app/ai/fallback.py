"""Deterministic classification, used whenever the model is unavailable.

This is not a degraded curiosity - it is the reason the demo survives a venue
with no wifi, a cold GPU, or AI_ENABLED=false. Intake must always succeed.

Keywords come from the active domain profile, so the fallback reconfigures with
the domain rather than hardcoding civic vocabulary.
"""

from __future__ import annotations

import re

from app.ai.schemas import Classification
from app.db.enums import SEVERITY_RANK, Severity
from app.profiles.schema import DomainProfileDef

#: Phrases that move severity. Ordered most severe first.
#:
#: These are deliberately narrow. An earlier, looser list matched "days" and
#: "blocked", which promoted routine garbage and footpath complaints to high and
#: made the whole scale meaningless - if everything is high, nothing is.
_SEVERITY_CUES: list[tuple[Severity, tuple[str, ...]]] = [
    (
        Severity.CRITICAL,
        (
            "injur",
            "accident",
            "died",
            "death",
            "fell in",
            "fall in",
            "electrocut",
            "live wire",
            "collapse",
            "sinkhole",
            "gas leak",
            "emergency",
            "missing cover",
            "cover missing",
            "open manhole",
        ),
    ),
    (
        Severity.HIGH,
        (
            "danger",
            "unsafe",
            "hospital",
            "ambulance",
            "school crossing",
            "overflow",
            "burst",
            "knee deep",
            "waist deep",
            "no water",
            "whole area",
            "whole building",
            "cannot walk",
            "can't walk",
            "impassable",
        ),
    ),
    (Severity.LOW, ("small", "minor", "slight", "cosmetic", "little")),
]


def _tokenise(text: str) -> str:
    return re.sub(r"[^a-z0-9\s]+", " ", text.lower())


def classify(profile: DomainProfileDef, description: str) -> Classification:
    """Best-effort keyword classification. Always returns something."""
    haystack = _tokenise(description)

    # Score each category by how many of its keywords appear. Multi-word
    # keywords count double: "no water" is a far stronger signal than "water".
    best_key, best_score = None, 0.0
    for cat in profile.categories:
        score = 0.0
        for kw in cat.keywords:
            if kw in haystack:
                score += 2.0 if " " in kw else 1.0
        if score > best_score:
            best_key, best_score = cat.key, score

    if best_key is None:
        # Nothing matched. Pick the first category rather than fail, and say so
        # honestly - a staff member will re-categorise from the issue detail.
        fallback_cat = profile.categories[0]
        return Classification(
            category=fallback_cat.key,
            severity=Severity.MEDIUM,
            reasoning=(
                "Classified offline without a language model and no keywords matched; "
                "needs a human to confirm the category."
            ),
        )

    category = profile.category(best_key)
    severity = category.default_severity if category else Severity.MEDIUM

    matched_cue: str | None = None
    for cue_severity, words in _SEVERITY_CUES:
        hit = next((w for w in words if w in haystack), None)
        if not hit:
            continue
        # Cues escalate; they never quietly downgrade a category whose baseline
        # is already high. "minor leak" on a burst main is still a burst main.
        if SEVERITY_RANK[cue_severity] > SEVERITY_RANK[severity]:
            severity, matched_cue = cue_severity, hit
        break

    label = category.label if category else best_key
    reason = f"Classified offline from keywords as {label}"
    if matched_cue:
        reason += f'; severity raised to {severity} on the phrase "{matched_cue}"'
    reason += "."

    return Classification(category=best_key, severity=severity, reasoning=reason)
