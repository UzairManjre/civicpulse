"""Dependency-graph traversal.

The whole product thesis reduces to one question: if this node is broken, what
else is degraded? A recursive CTE answers it in a single round trip, which is
why this needs no graph database. At ward scale - tens of nodes, hundreds of
edges - Postgres returns in single-digit milliseconds, and we keep one datastore
instead of two plus a synchronisation problem.

Termination is guaranteed by two independent bounds, and both are load-bearing:

  max_hops     caps path length.
  min_weight   stops a path once its cumulative weight decays below a floor.

The graph is cyclic by construction - a road degrades its junction and the
junction backs traffic onto the road - so a naive reachability query would not
terminate. Neither bound alone is enough to keep results meaningful: without the
weight floor, four hops of 0.35 still contribute noise; without the hop cap, a
tight high-weight cycle could spin. Both, always.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from functools import lru_cache

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.config import settings

#: Cumulative weight decays multiplicatively along a path: an edge of 0.5
#: followed by an edge of 0.4 delivers 0.2 of the original fault. That is the
#: whole propagation model, and it is deliberately simple enough to explain to
#: a ward officer in one sentence.
#:
#: The exclusion clause is spliced in only when something is actually excluded.
#: Two reasons, both practical: a bind parameter followed directly by a `::`
#: cast confuses SQLAlchemy's parameter parser (it reads `:excluded_ids:` as the
#: name), and an empty array has no inferable element type for the driver. The
#: common path gets simpler SQL as a result.
_EXCLUDE_CLAUSE = "AND NOT (e.target_node_id = ANY(:excluded_ids))"

_DOWNSTREAM_TEMPLATE = """
WITH RECURSIVE downstream AS (
    SELECT  e.target_node_id AS node_id,
            e.weight         AS weight,
            1                AS hop,
            ARRAY[e.source_node_id, e.target_node_id] AS path
      FROM  infra_edge e
     WHERE  e.source_node_id = :origin
       {exclude}

    UNION ALL

    SELECT  e.target_node_id,
            d.weight * e.weight,
            d.hop + 1,
            d.path || e.target_node_id
      FROM  infra_edge e
      JOIN  downstream d ON e.source_node_id = d.node_id
     WHERE  d.hop < :max_hops
       AND  d.weight * e.weight >= :min_weight
       -- Do not revisit a node already on this path. The hop and weight bounds
       -- would terminate anyway, but this stops a cycle inflating a node's
       -- contribution by arriving at it repeatedly around the loop.
       AND  NOT (e.target_node_id = ANY(d.path))
       {exclude}
)
-- A node reachable by several paths counts once, at its strongest path.
SELECT  d.node_id,
        MAX(d.weight) AS weight,
        MIN(d.hop)    AS hop,
        n.name,
        n.type,
        n.criticality,
        n.population_served
  FROM  downstream d
  JOIN  infra_node n ON n.id = d.node_id
 WHERE  d.node_id <> :origin
 GROUP BY d.node_id, n.name, n.type, n.criticality, n.population_served
 ORDER BY weight DESC
"""


@lru_cache(maxsize=2)
def _downstream_sql(with_exclusions: bool):
    return text(_DOWNSTREAM_TEMPLATE.format(exclude=_EXCLUDE_CLAUSE if with_exclusions else ""))


_UPSTREAM_SQL = text("""
WITH RECURSIVE upstream AS (
    SELECT  e.source_node_id AS node_id, e.weight, 1 AS hop,
            ARRAY[e.target_node_id, e.source_node_id] AS path
      FROM  infra_edge e
     WHERE  e.target_node_id = :origin
    UNION ALL
    SELECT  e.source_node_id, u.weight * e.weight, u.hop + 1,
            u.path || e.source_node_id
      FROM  infra_edge e
      JOIN  upstream u ON e.target_node_id = u.node_id
     WHERE  u.hop < :max_hops
       AND  u.weight * e.weight >= :min_weight
       AND  NOT (e.source_node_id = ANY(u.path))
)
SELECT  u.node_id, MAX(u.weight) AS weight, MIN(u.hop) AS hop,
        n.name, n.type, n.criticality, n.population_served
  FROM  upstream u JOIN infra_node n ON n.id = u.node_id
 WHERE  u.node_id <> :origin
 GROUP BY u.node_id, n.name, n.type, n.criticality, n.population_served
 ORDER BY weight DESC
""")


@dataclass(frozen=True)
class ReachedNode:
    node_id: uuid.UUID
    name: str
    type: str
    criticality: float
    population_served: int
    #: Cumulative fraction of the origin's fault arriving here (0-1].
    weight: float
    hop: int


def downstream(
    db: Session,
    origin_id: uuid.UUID,
    *,
    max_hops: int | None = None,
    min_weight: float | None = None,
    excluded_ids: list[uuid.UUID] | None = None,
) -> list[ReachedNode]:
    """Everything degraded by `origin_id` failing.

    `excluded_ids` removes nodes from the graph before traversing, which is how
    what-if simulation asks "if we fixed these, what would still be affected?"
    """
    params = {
        "origin": origin_id,
        "max_hops": max_hops or settings.graph_max_hops,
        "min_weight": min_weight if min_weight is not None else settings.graph_min_weight,
    }
    if excluded_ids:
        params["excluded_ids"] = list(excluded_ids)

    rows = db.execute(_downstream_sql(bool(excluded_ids)), params).all()
    return [_to_node(r) for r in rows]


def upstream(
    db: Session,
    origin_id: uuid.UUID,
    *,
    max_hops: int | None = None,
    min_weight: float | None = None,
) -> list[ReachedNode]:
    """Everything that could be *causing* trouble at `origin_id`.

    This is the direction that matters for root cause: a pothole's upstream set
    is the list of assets whose failure would explain it.
    """
    rows = db.execute(
        _UPSTREAM_SQL,
        {
            "origin": origin_id,
            "max_hops": max_hops or settings.graph_max_hops,
            "min_weight": min_weight if min_weight is not None else settings.graph_min_weight,
        },
    ).all()
    return [_to_node(r) for r in rows]


def _to_node(row) -> ReachedNode:
    return ReachedNode(
        node_id=row.node_id,
        name=row.name,
        type=row.type,
        criticality=float(row.criticality),
        population_served=int(row.population_served),
        weight=float(row.weight),
        hop=int(row.hop),
    )


def subgraph_edges(db: Session, origin_id: uuid.UUID, reached: list[ReachedNode]) -> list[dict]:
    """Edges connecting the origin to its reachable set, for the map overlay.

    Rendered rather than merely scored: if the dependency reasoning only ever
    exists inside a scoring function, a reviewer sees an unexplained number and
    the differentiation is invisible.
    """
    ids = [origin_id] + [n.node_id for n in reached]
    if len(ids) < 2:
        return []
    weight_by_node = {n.node_id: n.weight for n in reached}
    hop_by_node = {n.node_id: n.hop for n in reached}

    rows = db.execute(
        text("""
            SELECT e.source_node_id, e.target_node_id, e.dependency_type, e.weight, e.note
              FROM infra_edge e
             WHERE e.source_node_id = ANY(:ids) AND e.target_node_id = ANY(:ids)
        """),
        {"ids": ids},
    ).all()

    return [
        {
            "source_id": r.source_node_id,
            "target_id": r.target_node_id,
            "dependency_type": r.dependency_type,
            "weight": float(r.weight),
            "note": r.note,
            "propagated_weight": weight_by_node.get(r.target_node_id),
            "hop": hop_by_node.get(r.target_node_id),
        }
        for r in rows
    ]
