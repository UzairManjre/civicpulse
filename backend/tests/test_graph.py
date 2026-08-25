"""Traversal and blast-radius behaviour.

The cycle tests are the important ones. The real graph is cyclic by
construction - a road degrades its junction and that junction backs traffic onto
the road - so a traversal that only terminates on acyclic input would be a
production hang, not a test failure.
"""

from __future__ import annotations

import pytest

from app.graph import blast_radius as br
from app.graph.traversal import ReachedNode, downstream, subgraph_edges, upstream

# --------------------------------------------------------------------------- #
# Traversal
# --------------------------------------------------------------------------- #


def test_single_edge_carries_its_weight(db, graph_factory):
    ids = graph_factory(nodes=[("a", 1.0, 100), ("b", 1.0, 200)], edges=[("a", "b", 0.5)])
    reached = downstream(db, ids["a"])

    assert len(reached) == 1
    assert reached[0].node_id == ids["b"]
    assert reached[0].weight == pytest.approx(0.5)
    assert reached[0].hop == 1


def test_weight_decays_multiplicatively_along_a_path(db, graph_factory):
    ids = graph_factory(
        nodes=[("a", 1.0, 0), ("b", 1.0, 0), ("c", 1.0, 0)],
        edges=[("a", "b", 0.5), ("b", "c", 0.4)],
    )
    by_id = {n.node_id: n for n in downstream(db, ids["a"])}

    assert by_id[ids["b"]].weight == pytest.approx(0.5)
    assert by_id[ids["c"]].weight == pytest.approx(0.2)  # 0.5 * 0.4
    assert by_id[ids["c"]].hop == 2


def test_cycle_terminates(db, graph_factory):
    """A <-> B with high weights. Without path tracking this never ends."""
    ids = graph_factory(
        nodes=[("a", 1.0, 100), ("b", 1.0, 100)],
        edges=[("a", "b", 0.9), ("b", "a", 0.9)],
    )
    reached = downstream(db, ids["a"])

    # B is reachable; A must not appear as its own downstream.
    assert [n.node_id for n in reached] == [ids["b"]]


def test_three_node_cycle_terminates_and_does_not_double_count(db, graph_factory):
    ids = graph_factory(
        nodes=[("a", 1.0, 100), ("b", 1.0, 100), ("c", 1.0, 100)],
        edges=[("a", "b", 0.9), ("b", "c", 0.9), ("c", "a", 0.9)],
    )
    reached = downstream(db, ids["a"])

    assert sorted(n.node_id for n in reached) == sorted([ids["b"], ids["c"]])
    # Each node appears exactly once regardless of how many paths reach it.
    assert len({n.node_id for n in reached}) == len(reached)


def test_hop_bound_is_enforced(db, graph_factory):
    """A chain of six at weight 1.0 - only the hop cap can stop this."""
    names = list("abcdef")
    ids = graph_factory(
        nodes=[(n, 1.0, 0) for n in names],
        edges=[(names[i], names[i + 1], 1.0) for i in range(len(names) - 1)],
    )
    reached = downstream(db, ids["a"], max_hops=2, min_weight=0.0)

    assert {n.node_id for n in reached} == {ids["b"], ids["c"]}
    assert max(n.hop for n in reached) == 2


def test_weight_floor_is_enforced(db, graph_factory):
    """A chain well inside the hop bound - only the weight floor can stop this."""
    names = list("abcd")
    ids = graph_factory(
        nodes=[(n, 1.0, 0) for n in names],
        edges=[(names[i], names[i + 1], 0.3) for i in range(len(names) - 1)],
    )
    # Cumulative weights: b=0.3, c=0.09, d=0.027
    reached = downstream(db, ids["a"], max_hops=10, min_weight=0.05)

    assert {n.node_id for n in reached} == {ids["b"], ids["c"]}


def test_node_reached_by_two_paths_keeps_the_strongest(db, graph_factory):
    ids = graph_factory(
        nodes=[("a", 1.0, 0), ("weak", 1.0, 0), ("strong", 1.0, 0), ("target", 1.0, 0)],
        edges=[
            ("a", "weak", 0.2),
            ("weak", "target", 0.2),  # 0.04
            ("a", "strong", 0.9),
            ("strong", "target", 0.9),  # 0.81
        ],
    )
    target = next(n for n in downstream(db, ids["a"]) if n.node_id == ids["target"])

    assert target.weight == pytest.approx(0.81)


def test_excluded_nodes_are_removed_from_the_graph(db, graph_factory):
    ids = graph_factory(
        nodes=[("a", 1.0, 0), ("b", 1.0, 0), ("c", 1.0, 0)],
        edges=[("a", "b", 0.9), ("b", "c", 0.9)],
    )
    reached = downstream(db, ids["a"], excluded_ids=[ids["b"]])

    # Removing B also removes C, which was only reachable through it.
    assert reached == []


def test_upstream_is_the_inverse_direction(db, graph_factory):
    ids = graph_factory(nodes=[("a", 1.0, 0), ("b", 1.0, 0)], edges=[("a", "b", 0.5)])

    assert [n.node_id for n in upstream(db, ids["b"])] == [ids["a"]]
    assert upstream(db, ids["a"]) == []


def test_subgraph_edges_cover_the_reached_set(db, graph_factory):
    ids = graph_factory(
        nodes=[("a", 1.0, 0), ("b", 1.0, 0), ("c", 1.0, 0)],
        edges=[("a", "b", 0.8), ("b", "c", 0.8)],
    )
    reached = downstream(db, ids["a"])
    edges = subgraph_edges(db, ids["a"], reached)

    assert len(edges) == 2
    assert all(e["propagated_weight"] is not None for e in edges)


# --------------------------------------------------------------------------- #
# Scoring - pure functions, no database
# --------------------------------------------------------------------------- #


def _node(name, weight, criticality=1.0, population=0, node_type="junction"):
    import uuid as _uuid

    return ReachedNode(
        node_id=_uuid.uuid4(),
        name=name,
        type=node_type,
        criticality=criticality,
        population_served=population,
        weight=weight,
        hop=1,
    )


def test_blast_radius_is_weight_times_criticality():
    import uuid as _uuid

    reached = [
        _node("x", weight=0.5, criticality=0.8, population=1000),
        _node("y", weight=0.25, criticality=0.4, population=400),
    ]
    result = br.from_reached(_uuid.uuid4(), reached)

    assert result.score == pytest.approx(0.5 * 0.8 + 0.25 * 0.4)
    assert result.people_affected == int(round(0.5 * 1000 + 0.25 * 400))
    assert result.downstream_nodes == 2


def test_empty_traversal_scores_zero_and_says_so():
    import uuid as _uuid

    result = br.from_reached(_uuid.uuid4(), [])

    assert result.score == 0
    assert result.is_empty
    assert "Nothing else" in result.explanation


def test_explanation_counts_match_the_traversal():
    """The sentence is generated from the same data as the score, so the two
    cannot drift. That is the entire reason it is not model-written."""
    reached = [
        _node("j1", 0.9, node_type="junction"),
        _node("j2", 0.8, node_type="junction"),
        _node("r1", 0.7, node_type="road_segment"),
        _node("t1", 0.6, node_type="transit_stop"),
    ]
    text = br.explain(reached, people_affected=4200)

    assert "1 transit stop" in text
    assert "2 junctions" in text
    assert "1 road" in text
    assert "4.2k people" in text


def test_explanation_names_the_worst_hit_asset():
    reached = [_node("Natubhai Circle", 0.9, criticality=0.9), _node("minor", 0.1)]

    assert "Natubhai Circle" in br.explain(reached, 0)


def test_explanation_omits_people_when_the_number_is_noise():
    assert "people" not in br.explain([_node("x", 0.5)], people_affected=12)
