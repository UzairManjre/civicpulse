"""Test fixtures.

Every database test runs inside a transaction that is rolled back afterwards, so
tests can build fixture graphs against a real Postgres - with real PostGIS and a
real recursive CTE - without needing a dedicated database or leaving residue.

Testing traversal against SQLite or a mock would be worse than not testing it:
the behaviour under examination *is* the recursive CTE.
"""

from __future__ import annotations

import uuid

import pytest
from sqlalchemy import func, text
from sqlalchemy.orm import Session

from app.db.models import InfraEdge, InfraNode
from app.db.session import engine


@pytest.fixture(scope="session")
def connection():
    conn = engine.connect()
    yield conn
    conn.close()


@pytest.fixture
def db(connection) -> Session:
    """A session whose work is always rolled back.

    Any transaction another fixture left autobegun on this connection is closed
    first - reads elsewhere in the suite would otherwise make begin() fail here,
    and the failure points at the graph tests rather than at whoever left it
    open.
    """
    if connection.in_transaction():
        connection.rollback()
    transaction = connection.begin()
    session = Session(bind=connection, join_transaction_mode="create_savepoint")
    try:
        yield session
    finally:
        session.close()
        transaction.rollback()


@pytest.fixture
def graph_factory(db):
    """Build a small named graph in the fixture transaction.

    Usage:
        nodes = graph_factory(
            nodes=[("a", 1.0, 100), ("b", 1.0, 100)],
            edges=[("a", "b", 0.5)],
        )
    Returns name -> id.
    """

    def build(
        nodes: list[tuple[str, float, int]],
        edges: list[tuple[str, str, float]],
        node_type: str = "junction",
    ) -> dict[str, uuid.UUID]:
        ids: dict[str, uuid.UUID] = {}
        # Distinct coordinates so nothing collides on a spatial index.
        for i, (name, criticality, population) in enumerate(nodes):
            node = InfraNode(
                name=f"test-{name}",
                type=node_type,
                geom=func.ST_GeomFromText(f"POINT(73.16{i:02d} 22.30{i:02d})", 4326),
                criticality=criticality,
                population_served=population,
                attributes={},
                external_ref=f"test:{uuid.uuid4()}",
            )
            db.add(node)
            db.flush()
            ids[name] = node.id

        for source, target, weight in edges:
            db.add(
                InfraEdge(
                    source_node_id=ids[source],
                    target_node_id=ids[target],
                    dependency_type="feeds",
                    weight=weight,
                )
            )
        db.flush()
        return ids

    return build


@pytest.fixture(scope="session", autouse=True)
def require_database():
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT PostGIS_Version()"))
    except Exception as exc:  # noqa: BLE001
        pytest.skip(f"Postgres with PostGIS not reachable: {exc}", allow_module_level=True)
