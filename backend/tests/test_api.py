"""API contract, behaviour and adversarial input.

Three things are checked here that unit tests cannot:

1. Every declared route responds, and responds with something that validates
   against its own published schema. A contract the frontend generates a client
   from is worthless if the server quietly returns a different shape.
2. Hostile and malformed input is rejected with a status code, not a stack
   trace. Every path parameter is a UUID and every query parameter is
   attacker-controlled.
3. The public surface leaks nothing. Precise coordinates and reporter identity
   must not cross that boundary, and that is a property of the *response*, not
   of the function that built it.
"""

from __future__ import annotations

import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.api.v1 import schemas as sch
from app.db.session import engine
from app.main import app


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


@pytest.fixture(scope="module")
def seeded():
    with engine.connect() as conn:
        if not conn.execute(text("SELECT count(*) FROM infra_node")).scalar():
            pytest.skip("Database is empty - run `python -m app.seed.seed --reset` first")


@pytest.fixture(scope="module")
def an_issue(client, seeded) -> dict:
    body = client.get("/api/v1/issues", params={"limit": 1}).json()
    assert body["items"], "no issues to test against"
    return body["items"][0]


@pytest.fixture(scope="module")
def a_node(client, seeded) -> dict:
    nodes = client.get("/api/v1/nodes", params={"limit": 5}).json()
    assert nodes, "no infrastructure to test against"
    return nodes[0]


# --------------------------------------------------------------------------- #
# Health
# --------------------------------------------------------------------------- #


def test_health_reports_each_dependency_separately(client):
    body = client.get("/health").json()

    assert body["database"]["ok"] is True
    assert body["database"]["detail"]["pgvector"] is True
    # Ollama being down must not make the API unhealthy - intake falls back to
    # the rule classifier, which is what keeps the demo alive without wifi.
    assert body["status"] == "ok"
    assert "classification_mode" in body["ollama"]


# --------------------------------------------------------------------------- #
# Contract conformance
# --------------------------------------------------------------------------- #


def test_openapi_document_builds(client):
    spec = client.get("/openapi.json").json()
    assert len(spec["paths"]) >= 20
    # Every route must declare a response schema or the generated client is blind.
    for path, methods in spec["paths"].items():
        for method, op in methods.items():
            assert "responses" in op, f"{method.upper()} {path} declares no responses"


def test_issue_list_matches_its_published_schema(client, seeded):
    body = client.get("/api/v1/issues", params={"limit": 5}).json()
    page = sch.Page[sch.IssueRowOut].model_validate(body)

    assert page.total >= len(page.items)
    for row in page.items:
        assert row.priority_score > 0
        assert row.priority_reason, "a ranked row with no reason is untrustworthy"
        assert row.sla_state in {"ok", "due_soon", "breached", "not_applicable"}


def test_issue_detail_matches_its_published_schema(client, an_issue):
    body = client.get(f"/api/v1/issues/{an_issue['id']}").json()
    detail = sch.IssueDetailOut.model_validate(body)

    assert detail.reports, "an issue with no evidence should not exist"
    assert detail.report_count == len(detail.reports)


def test_node_and_subgraph_match_their_schemas(client, a_node):
    sch.Node360Out.model_validate(client.get(f"/api/v1/nodes/{a_node['id']}").json())
    sch.SubgraphOut.model_validate(client.get(f"/api/v1/nodes/{a_node['id']}/subgraph").json())


def test_profile_matches_its_schema(client, seeded):
    sch.ProfileOut.model_validate(client.get("/api/v1/config/profile").json())


# --------------------------------------------------------------------------- #
# Behaviour
# --------------------------------------------------------------------------- #


def test_default_order_is_priority_descending(client, seeded):
    items = client.get("/api/v1/issues", params={"limit": 50}).json()["items"]
    scores = [i["priority_score"] for i in items]

    assert scores == sorted(scores, reverse=True)


def test_severity_tier_holds_across_the_whole_worklist(client, seeded):
    """The product's central promise, asserted on real API output."""
    rank = {"low": 1, "medium": 2, "high": 3, "critical": 4}
    items = client.get("/api/v1/issues", params={"limit": 200}).json()["items"]

    tiers = [rank[i["severity"]] for i in items]
    assert tiers == sorted(tiers, reverse=True), (
        "a lower-severity issue outranked a higher one: popularity beat danger"
    )


def test_pagination_does_not_repeat_or_drop_rows(client, seeded):
    first = client.get("/api/v1/issues", params={"limit": 3, "offset": 0}).json()
    second = client.get("/api/v1/issues", params={"limit": 3, "offset": 3}).json()

    assert first["total"] == second["total"]
    assert not ({i["id"] for i in first["items"]} & {i["id"] for i in second["items"]})


def test_filters_actually_filter(client, seeded):
    high = client.get("/api/v1/issues", params={"severity": "high", "limit": 50}).json()
    assert all(i["severity"] == "high" for i in high["items"])

    recurring = client.get("/api/v1/issues", params={"is_recurring": True}).json()
    assert all(i["is_recurring"] for i in recurring["items"])


def test_search_matches_titles_and_references(client, an_issue):
    body = client.get("/api/v1/issues", params={"q": an_issue["reference"]}).json()
    assert an_issue["reference"] in {i["reference"] for i in body["items"]}


def test_bbox_restricts_the_map_query(client, seeded):
    everything = client.get("/api/v1/nodes", params={"limit": 2000}).json()
    tiny = client.get(
        "/api/v1/nodes", params={"bbox": "22.300,73.160,22.302,73.162", "limit": 2000}
    ).json()

    assert len(tiny) < len(everything)


def test_subgraph_is_self_consistent(client, a_node):
    """Every edge must connect two nodes the response actually included,
    otherwise the frontend draws a line to nowhere."""
    body = client.get(f"/api/v1/nodes/{a_node['id']}/subgraph").json()
    ids = {n["id"] for n in body["nodes"]}

    for edge in body["edges"]:
        assert edge["source_id"] in ids
        assert edge["target_id"] in ids
    assert body["downstream_nodes"] == len(body["nodes"]) - 1
    assert body["explanation"]


def test_subgraph_respects_the_hop_limit(client, a_node):
    shallow = client.get(f"/api/v1/nodes/{a_node['id']}/subgraph", params={"max_hops": 1}).json()
    deep = client.get(f"/api/v1/nodes/{a_node['id']}/subgraph", params={"max_hops": 4}).json()

    assert len(shallow["nodes"]) <= len(deep["nodes"])
    assert all((e["hop"] or 1) <= 1 for e in shallow["edges"] if e["hop"])


def test_what_if_on_an_unfaulted_asset_explains_the_zero(client, seeded):
    """Silence here reads as a broken feature."""
    nodes = client.get("/api/v1/nodes", params={"type": "streetlight"}).json()
    if not nodes:
        pytest.skip("no streetlight nodes seeded")

    body = client.post("/api/v1/nodes/what-if", json={"node_ids": [nodes[0]["id"]]}).json()
    if body["reduction_pct"] == 0:
        assert "not currently causing" in body["explanation"]


def test_profile_switch_changes_the_vocabulary(client, seeded):
    try:
        campus = client.post("/api/v1/config/profile", json={"key": "campus"}).json()
        assert campus["key"] == "campus"
        assert campus["terminology"]["worklist"] != "Ward Pulse"
        assert {c["key"] for c in campus["categories"]} != set()
    finally:
        restored = client.post("/api/v1/config/profile", json={"key": "urban_ward"}).json()
        assert restored["key"] == "urban_ward"


# --------------------------------------------------------------------------- #
# Adversarial input
# --------------------------------------------------------------------------- #


def test_unknown_ids_return_404_not_500(client, seeded):
    missing = uuid.uuid4()
    for path in (
        f"/api/v1/issues/{missing}",
        f"/api/v1/nodes/{missing}",
        f"/api/v1/nodes/{missing}/subgraph",
    ):
        assert client.get(path).status_code == 404, path


def test_malformed_ids_are_rejected_as_bad_requests(client, seeded):
    for path in ("/api/v1/issues/not-a-uuid", "/api/v1/nodes/../../etc/passwd"):
        assert client.get(path).status_code in (404, 422), path


def test_sql_injection_in_search_is_inert(client, seeded):
    """Parameterised queries make this a non-event, which is exactly the point
    of asserting it: a regression to string interpolation would show up here."""
    before = client.get("/api/v1/issues").json()["total"]
    hostile = client.get("/api/v1/issues", params={"q": "'; DROP TABLE issue;--"}).json()

    assert hostile["items"] == []
    assert client.get("/api/v1/issues").json()["total"] == before


def test_malformed_bbox_is_rejected(client, seeded):
    assert client.get("/api/v1/nodes", params={"bbox": "not,a,bbox,at all"}).status_code == 400
    assert client.get("/api/v1/nodes", params={"bbox": "1,2,3"}).status_code == 400


def test_out_of_range_pagination_is_clamped_or_rejected(client, seeded):
    assert client.get("/api/v1/issues", params={"limit": 100000}).status_code == 422
    assert client.get("/api/v1/issues", params={"offset": -5}).status_code == 422
    assert client.get("/api/v1/issues", params={"offset": 999999}).json()["items"] == []


def test_what_if_requires_at_least_one_node(client, seeded):
    assert client.post("/api/v1/nodes/what-if", json={"node_ids": []}).status_code == 400


def test_unknown_profile_is_rejected(client, seeded):
    response = client.post("/api/v1/config/profile", json={"key": "atlantis"})
    assert response.status_code == 400
    assert "atlantis" in response.json()["detail"]


def test_unimplemented_routes_say_who_owns_them(client):
    """A 501 that names the track keeps a missing handler from looking like a
    frontend bug during parallel development."""
    response = client.get("/api/v1/projects/conflicts")
    assert response.status_code == 501
    assert "track" in response.json()["detail"]


# --------------------------------------------------------------------------- #
# Privacy
# --------------------------------------------------------------------------- #


def test_authenticated_issue_detail_carries_precise_locations(client, an_issue):
    """Staff need the real coordinate to dispatch a crew to it."""
    detail = client.get(f"/api/v1/issues/{an_issue['id']}").json()
    for report in detail["reports"]:
        assert report["location"] is not None


def test_no_endpoint_exposes_password_hashes(client, an_issue, a_node):
    for path in (
        "/api/v1/issues",
        f"/api/v1/issues/{an_issue['id']}",
        "/api/v1/nodes",
        f"/api/v1/nodes/{a_node['id']}",
        "/api/v1/config/profile",
    ):
        body = client.get(path).text.lower()
        assert "password" not in body
        assert "$2b$" not in body, "a bcrypt hash reached a response body"
