"""Behaviour when things are broken or large.

The demo runs on venue wifi with a cold GPU. Every one of these failure modes is
foreseeable, so "it worked on my machine" is not a defence for any of them.

None of these tests need Ollama to be running - they assert what happens when it
is *not*, which is the case that matters.
"""

from __future__ import annotations

import time
import uuid

import pytest

from app.ai.client import OllamaClient, OllamaUnavailable
from app.ai.fallback import classify as rule_classify
from app.ai.schemas import Classification
from app.db.enums import Severity
from app.graph.blast_radius import compute
from app.graph.traversal import downstream
from app.profiles.definitions import CAMPUS, URBAN_WARD

#: Nothing listens here.
DEAD_ENDPOINT = "http://127.0.0.1:9"


@pytest.fixture
def dead_ollama() -> OllamaClient:
    return OllamaClient(base_url=DEAD_ENDPOINT, timeout=2.0)


# --------------------------------------------------------------------------- #
# AI unavailable
# --------------------------------------------------------------------------- #


def test_unreachable_ollama_reports_unavailable_rather_than_hanging(dead_ollama):
    started = time.perf_counter()
    assert dead_ollama.available() is False
    assert time.perf_counter() - started < 10


def test_structured_call_raises_a_typed_error_callers_can_catch(dead_ollama):
    with pytest.raises(OllamaUnavailable):
        dead_ollama.structured(schema=Classification, system="s", prompt="p", num_predict=64)


def test_embeddings_degrade_to_none_rather_than_raising(dead_ollama):
    """Intake must survive losing embeddings: they only rank duplicate
    candidates, they do not decide anything."""
    assert dead_ollama.embed("a pothole on the main road") is None
    assert dead_ollama.embed_many(["one", "two"]) is None


def test_the_rule_classifier_needs_no_model_at_all():
    result = rule_classify(URBAN_WARD, "Huge gadda on the road near the school crossing")

    assert result.category == "pothole"
    assert result.severity in set(Severity)
    assert result.reasoning


def test_the_rule_classifier_never_refuses_to_answer():
    """Intake cannot fail. Whatever arrives, something classifiable comes back."""
    for text in ["", "?????", "asdkjhaskjdh", "1234", "   ", "🙂"]:
        result = rule_classify(URBAN_WARD, text)
        assert result.category in {c.key for c in URBAN_WARD.categories}


def test_the_rule_classifier_follows_the_active_profile():
    """Switching domain has to change the offline path too, or the fallback
    quietly keeps answering in civic vocabulary on a campus deployment."""
    result = rule_classify(CAMPUS, "AC not cooling in lab 204, very hot")

    assert result.category in {c.key for c in CAMPUS.categories}
    assert result.category not in {"pothole", "waterlogging"}


def test_severity_cues_escalate_but_never_downgrade():
    """A cue must not pull a dangerous category below its baseline."""
    baseline = rule_classify(URBAN_WARD, "burst pipe on the road")
    with_minor = rule_classify(URBAN_WARD, "minor burst pipe on the road")

    rank = {Severity.LOW: 1, Severity.MEDIUM: 2, Severity.HIGH: 3, Severity.CRITICAL: 4}
    assert rank[with_minor.severity] >= rank[baseline.severity]


def test_ai_disabled_short_circuits_without_a_network_call(monkeypatch):
    from app.config import settings

    monkeypatch.setattr(settings, "ai_enabled", False)
    client = OllamaClient(base_url=DEAD_ENDPOINT, timeout=30.0)

    started = time.perf_counter()
    assert client.available() is False
    assert client.embed("anything") is None
    with pytest.raises(OllamaUnavailable):
        client.structured(schema=Classification, system="s", prompt="p")
    # No socket was opened, so this cannot have taken the timeout.
    assert time.perf_counter() - started < 1.0


# --------------------------------------------------------------------------- #
# Graph under load and abuse
# --------------------------------------------------------------------------- #


def test_traversal_of_a_missing_node_returns_empty_not_an_error(db):
    assert downstream(db, uuid.uuid4()) == []
    assert compute(db, uuid.uuid4()).score == 0


def test_a_long_chain_is_bounded_by_hops_not_by_length(db, graph_factory):
    """40 nodes at weight 1.0. Only the hop cap can stop this, and it must."""
    names = [f"n{i}" for i in range(40)]
    ids = graph_factory(
        nodes=[(n, 1.0, 10) for n in names],
        edges=[(names[i], names[i + 1], 1.0) for i in range(len(names) - 1)],
    )

    started = time.perf_counter()
    reached = downstream(db, ids["n0"], max_hops=4, min_weight=0.0)
    elapsed = time.perf_counter() - started

    assert len(reached) == 4
    assert elapsed < 2.0, f"traversal took {elapsed:.2f}s on a 40-node chain"


def test_a_dense_mesh_terminates_quickly(db, graph_factory):
    """Every node pointing at every other - the worst shape for a naive
    recursive query, and a shape a badly-drawn asset register could produce."""
    names = [f"m{i}" for i in range(12)]
    edges = [(a, b, 0.9) for a in names for b in names if a != b]
    ids = graph_factory(nodes=[(n, 1.0, 100) for n in names], edges=edges)

    started = time.perf_counter()
    reached = downstream(db, ids["m0"])
    elapsed = time.perf_counter() - started

    assert len(reached) == 11, "every other node should be reachable exactly once"
    assert elapsed < 5.0, f"dense mesh took {elapsed:.2f}s"


def test_every_seeded_node_scores_without_error(db):
    """A sweep over real data. One badly-connected asset must not take the
    worklist down."""
    from sqlalchemy import select

    from app.db.models import InfraNode

    ids = db.execute(select(InfraNode.id)).scalars().all()
    if not ids:
        pytest.skip("Database is empty")

    started = time.perf_counter()
    for node_id in ids:
        result = compute(db, node_id)
        assert result.score >= 0
        assert result.explanation
    elapsed = time.perf_counter() - started

    per_node = elapsed / len(ids)
    assert per_node < 0.1, f"{per_node * 1000:.0f}ms per traversal is too slow for a worklist"


def test_zero_weight_edges_cannot_be_created(db, graph_factory):
    """The schema forbids them; a zero-weight edge would be an invisible
    dependency that contributes nothing but still counts as a hop."""
    from sqlalchemy.exc import IntegrityError

    with pytest.raises(IntegrityError):
        graph_factory(nodes=[("a", 1.0, 0), ("b", 1.0, 0)], edges=[("a", "b", 0.0)])
