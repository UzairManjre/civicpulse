"""Verify the local AI stack on this machine.

Run before trusting anything AI-shaped, and after changing a model, prompt or
threshold:

    python -m tools.probe_ai
    OLLAMA_BASE_URL=http://localhost:11434 python -m tools.probe_ai   # from the host

Checks, in order of how badly each would hurt if it broke:
  1. classification accuracy against a labelled civic sample
  2. root cause finds a real shared cause when one exists
  3. root cause DECLINES when the reports are merely nearby  <- the guardrail
  4. the rule fallback still classifies with the model switched off
  5. embedding separation between same-problem and different-problem pairs
  6. the campus profile drives the same code with different vocabulary
"""

from __future__ import annotations

import sys

from app.ai.client import OllamaUnavailable, ollama
from app.ai.fallback import classify as rule_classify
from app.ai.prompts import (
    CLASSIFY_SYSTEM,
    ROOT_CAUSE_SYSTEM,
    classify_prompt,
    root_cause_prompt,
)
from app.ai.schemas import Classification, RootCause
from app.config import settings
from app.profiles.definitions import CAMPUS, URBAN_WARD

LABELLED = [
    (
        "Huge pit on Gotri road near the school crossing, an auto almost tipped over "
        "yesterday. Been like this for two weeks.",
        "pothole",
    ),
    (
        "water is standing knee deep outside our society gate since morning rain, cannot walk out",
        "waterlogging",
    ),
    ("street light number 44 not working since 4 days, very dark at night", "streetlight"),
    ("kachra not collected from our lane for 3 days, smell is terrible", "garbage"),
    ("Manhole cover missing near Alkapuri circle. Someone will fall in.", "drainage"),
    ("no water supply in whole building since yesterday morning", "water_supply"),
]

RELATED = [
    {
        "category": "pothole",
        "description": "Road broken badly outside 22 Gotri main road",
        "created_at": "2 days ago",
        "distance_m": 0,
    },
    {
        "category": "waterlogging",
        "description": "Water always collects here even without rain",
        "created_at": "3 days ago",
        "distance_m": 40,
    },
    {
        "category": "drainage",
        "description": "Drain near the corner is overflowing and smells",
        "created_at": "1 day ago",
        "distance_m": 65,
    },
]

UNRELATED = [
    {
        "category": "streetlight",
        "description": "Light pole not working near park",
        "created_at": "2 days ago",
        "distance_m": 0,
    },
    {
        "category": "garbage",
        "description": "Dustbin overflowing at the market",
        "created_at": "5 days ago",
        "distance_m": 90,
    },
]

SIMILARITY_PAIRS = [
    ("big pothole on gotri road", "road has a large pit near gotri", True),
    ("drain overflowing bad smell", "sewage backing up in the gutter", True),
    ("water standing outside society gate", "knee deep water near the society entrance", True),
    ("kachra not collected 3 days", "garbage pile not picked up since tuesday", True),
    ("big pothole on gotri road", "street light not working", False),
    ("garbage not collected 3 days", "no water supply since morning", False),
    ("drain overflowing bad smell", "bus shelter roof is broken", False),
]

failures: list[str] = []


def cosine(u: list[float], v: list[float]) -> float:
    dot = sum(a * b for a, b in zip(u, v, strict=True))
    return dot / ((sum(a * a for a in u) ** 0.5) * (sum(b * b for b in v) ** 0.5))


def main() -> int:
    print(f"endpoint   {settings.ollama_base_url}")
    print(f"chat       {settings.ollama_chat_model}")
    print(f"embed      {settings.ollama_embed_model}")
    installed = ollama.installed_models()
    print(f"installed  {len(installed)} models | reachable={ollama.available()}\n")

    if not ollama.available():
        print("Ollama unreachable. Checking the fallback path only.\n")
    else:
        for name in (settings.ollama_chat_model, settings.ollama_embed_model):
            if name not in installed:
                failures.append(f"model not installed: {name}")

    # 1 - classification
    if ollama.available():
        print("1. CLASSIFICATION")
        hits, times = 0, []
        for text, expected in LABELLED:
            try:
                result, ms = ollama.structured(
                    schema=Classification,
                    system=CLASSIFY_SYSTEM,
                    prompt=classify_prompt(URBAN_WARD, text),
                )
            except OllamaUnavailable as exc:
                print(f"   FAIL  {exc}")
                failures.append(f"classification failed: {exc}")
                continue
            times.append(ms)
            good = result.category == expected
            hits += good
            print(
                f"   {'ok  ' if good else 'MISS'} {ms:>5}ms  {result.category:<15}"
                f"{result.severity:<9} (expected {expected})"
            )
        if times:
            print(
                f"   -> {hits}/{len(LABELLED)} correct, median {sorted(times)[len(times) // 2]}ms"
            )
        if hits < len(LABELLED) - 1:
            failures.append(f"classification accuracy {hits}/{len(LABELLED)}")
        print()

        # 2 + 3 - root cause, and the guardrail that matters more
        print("2. ROOT CAUSE - related cluster")
        try:
            rc, ms = ollama.structured(
                schema=RootCause,
                system=ROOT_CAUSE_SYSTEM,
                prompt=root_cause_prompt(
                    URBAN_WARD, RELATED, node_context="Storm drain D-12 runs under this stretch"
                ),
            )
            print(f"   {ms}ms confidence={rc.confidence} uncertain={rc.is_uncertain}")
            print(f"   {rc.summary}")
            if rc.is_uncertain:
                failures.append("root cause declined a genuinely related cluster")
        except OllamaUnavailable as exc:
            failures.append(f"root cause failed: {exc}")
            print(f"   FAIL {exc}")
        print()

        print("3. ROOT CAUSE - unrelated cluster (must decline)")
        try:
            rc, ms = ollama.structured(
                schema=RootCause,
                system=ROOT_CAUSE_SYSTEM,
                prompt=root_cause_prompt(URBAN_WARD, UNRELATED),
            )
            verdict = "declined correctly" if rc.is_uncertain else "INVENTED A CONNECTION"
            print(f"   {ms}ms confidence={rc.confidence} uncertain={rc.is_uncertain} <- {verdict}")
            if not rc.is_uncertain:
                failures.append("root cause invented a connection between unrelated reports")
        except OllamaUnavailable as exc:
            failures.append(f"root cause failed: {exc}")
            print(f"   FAIL {exc}")
        print()

    # 4 - fallback must work with or without a model
    print("4. RULE FALLBACK (no model)")
    hits = 0
    for text, expected in LABELLED:
        result = rule_classify(URBAN_WARD, text)
        good = result.category == expected
        hits += good
        print(
            f"   {'ok  ' if good else 'MISS'} {result.category:<15}{result.severity:<9}"
            f"(expected {expected})"
        )
    print(f"   -> {hits}/{len(LABELLED)} correct")
    if hits < len(LABELLED) - 1:
        failures.append(f"fallback accuracy {hits}/{len(LABELLED)}")
    print()

    # 5 - embedding separation. Reported, not asserted: this is a ranking signal,
    # and the measured margin is too thin to gate a merge on. See app/config.py.
    if ollama.available():
        print("5. EMBEDDING SEPARATION")
        texts = sorted({t for pair in SIMILARITY_PAIRS for t in pair[:2]})
        vectors = ollama.embed_many(texts)
        if not vectors:
            failures.append("embeddings unavailable")
            print("   FAIL unavailable")
        else:
            table = dict(zip(texts, vectors, strict=True))
            same = [cosine(table[a], table[b]) for a, b, lbl in SIMILARITY_PAIRS if lbl]
            diff = [cosine(table[a], table[b]) for a, b, lbl in SIMILARITY_PAIRS if not lbl]
            print(f"   same-problem  min={min(same):.3f} avg={sum(same) / len(same):.3f}")
            print(f"   different     max={max(diff):.3f} avg={sum(diff) / len(diff):.3f}")
            print(
                f"   margin        {min(same) - max(diff):+.3f}  "
                f"(thin by design - similarity ranks candidates, geography and"
            )
            print("                 category decide the merge)")
        print()

        # 6 - the profile switch has to reach the prompts, not just the labels
        print("6. PROFILE SWITCH (campus)")
        try:
            result, ms = ollama.structured(
                schema=Classification,
                system=CLASSIFY_SYSTEM,
                prompt=classify_prompt(CAMPUS, "AC in lab 204 not cooling at all since Monday"),
            )
            print(f"   {ms}ms -> {result.category}/{result.severity}")
            if result.category not in {c.key for c in CAMPUS.categories}:
                failures.append(f"campus profile produced a foreign category: {result.category}")
        except OllamaUnavailable as exc:
            failures.append(f"campus classification failed: {exc}")
            print(f"   FAIL {exc}")
        print()

    print("=" * 70)
    if failures:
        print(f"{len(failures)} PROBLEM(S):")
        for f in failures:
            print(f"  - {f}")
        return 1
    print("All AI checks passed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
