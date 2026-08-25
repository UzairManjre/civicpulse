# Dev tracks — who owns what

Three people working in parallel. The API contract (`backend/app/api/v1/schemas.py`)
is the boundary between us. It is **frozen**: adding a field is cheap, renaming or
removing one breaks someone else's branch — raise it before you do it.

`docs/openapi.json` is the generated spec. Regenerate after contract changes:

```bash
cd backend && .venv/Scripts/python -c "from app.main import app; import json,pathlib; pathlib.Path('../docs/openapi.json').write_text(json.dumps(app.openapi(),indent=2))"
```

Every unimplemented route already exists and returns **501** with the owning track
in the message, so a missing implementation looks like a missing implementation
rather than a frontend bug.

---

## Setup (all tracks)

```bash
git clone https://github.com/UzairManjre/civicpulse && cd civicpulse
cp .env.example .env
docker compose up -d postgres

cd backend
python -m venv .venv
.venv/Scripts/pip install -e ".[dev]"
DATABASE_URL="postgresql+psycopg://civicpulse:civicpulse@localhost:5432/civicpulse" \
  .venv/Scripts/python -m alembic upgrade head
.venv/Scripts/python -m uvicorn app.main:app --reload
```

Open http://localhost:8000/docs for live API docs.

**Frontend work needs neither Ollama nor a GPU.** Backend work only needs Ollama
for AI paths — set `AI_ENABLED=false` and everything runs on the deterministic
rule classifier.

If you do have Ollama, verify it first: `.venv/Scripts/python -m tools.probe_ai`
(from the host, prefix `OLLAMA_BASE_URL=http://localhost:11434`).

Before pushing: `.venv/Scripts/python -m ruff check app && .venv/Scripts/python -m ruff format app`

---

## Track A — Frontend

**Owns:** everything under `frontend/`. Nothing else.

| # | Task | Notes |
|---|---|---|
| A1 | Scaffold: Vite + React + TS + Tailwind + React Router + TanStack Query | |
| A2 | Design system primitives | `Button Input Textarea Badge Chip List Table Sheet Field EmptyState Spinner` |
| A3 | Two app shells | Citizen (mobile-first, single-column) and Ops (desktop, dense). Separate shells — **not** one app with role-hidden menus |
| A4 | Map component | MapLibre GL + free OSM style, no API key. Ward-extent default, marker layer |
| A5 | **Dependency subgraph overlay** | Node-link render over the map: faulted node, downstream nodes, edge opacity by `propagated_weight`. Consumes `GET /nodes/{id}/subgraph`. This is the most valuable visual in the product |
| A6 | Citizen intake flow | Photo capture + client-side compression, geolocation with manual-pin fallback |
| A7 | Ward Pulse list | Consumes `GET /issues`. Ranked rows with `priority_reason` visible on the row |

### Design rules — these are not preferences

- **Colour is data.** Near-monochrome base. Hue is reserved *exclusively* for
  severity, SLA state and status. Nothing is coloured for decoration.
- **No card grids.** Lists and tables with real hierarchy. A card only where the
  item genuinely is a self-contained object (a report's photo evidence).
- **Tabular numerals** on every metric, so ranked lists align.
- Citizen shell airy, ops shell dense. They have opposite needs — a citizen files
  one report, an officer scans forty.
- The map is a tool, never a hero. Opens at ward extent.
- Empty states are a sentence and the primary action. No illustrations.
- **Read all labels from `GET /config/profile`.** Hardcoded strings break the
  profile switch, which is a demo feature.
- The words *CRM, case, contact, pipeline, record* must never appear in the UI.

### Mocking before the API lands

Generate types from `docs/openapi.json` (`openapi-typescript`), and mock with MSW.
Every shape you need is already in the spec.

---

## Track B — Backend services

**Owns:** `app/api/v1/auth.py`, `app/api/v1/projects.py`, `app/domain/projects.py`,
`app/domain/sla.py`, `app/api/v1/work_orders.py`, and the accountability endpoint.

Do **not** touch `app/graph/`, `app/domain/intake.py`, `app/domain/clustering.py`,
`app/domain/scoring.py`, or `app/seed/` — those are in flight on the core track.

| # | Task | Notes |
|---|---|---|
| B1 | **Reverse project lookup** | `POST /reports/precheck` half. Point inside an active project's geometry **AND** the citizen's category ∈ `project.addresses_categories`. The category check matters — a road-widening project must not intercept a garbage complaint. Returns `ProjectMatchOut` with a ready-to-display sentence |
| B2 | **Multi-agency conflict detection** | `GET /projects/conflicts`. `ST_Intersects(a.geom, b.geom)` **AND** overlapping date windows → `ConflictOut`. Purely deterministic, no model. The source docs call this a headline feature for Indian municipal use |
| B3 | Auth + roles | JWT cookie sessions, bcrypt, 5 roles (`citizen/staff/field/supervisor/admin`), department-scoping dependency |
| B4 | Demo persona switcher | `GET /auth/personas`, `POST /auth/switch-role`. One click between seeded users — the demo depends on it |
| B5 | SLA engine | Deadline from `department.sla_hours[severity]`; `sla_state` = ok / due_soon / breached; one escalation hop to supervisor. Pure function over an issue, unit-testable without a DB |
| B6 | Work orders + field resolve | `GET /work-orders`, `POST /work-orders/{id}/resolve`. **Photo is mandatory.** Resolving without one near an active project sets `issue.accountability_flag` |
| B7 | Accountability stats | `GET /public/accountability`. Median resolution time, verified-closure rate, SLA breach rate, per department |

B1 and B2 are the highest impact-per-line features in the whole spec and depend on
nothing else. Start there.

---

## Track C — Core (in flight, do not touch)

Seed writer, graph engine (traversal / blast radius / what-if / recurrence),
snap-to-node, clustering, scoring, intake orchestration, issues API, nodes API,
public feed, profile switch.

---

## Seed content needed (no coding — anyone can do this)

Drop into `docs/seed-content.md`, and it gets wired into the seeder:

1. **~40 citizen reports** around Alkapuri / RC Dutt Road / Race Course Road, in
   the register people actually use ("kachra not collected", "gadda on the road",
   Gujarati-inflected English). Group several that describe **one** physical
   problem in different words — that is what makes clustering look real rather
   than staged.
2. **4 projects**, one road-widening on RC Dutt Road that should intercept a
   pothole report, and **two deliberately overlapping** in geometry and dates to
   trigger conflict detection.
3. **Historical resolved issues** at 2 nodes across ~9 months, so recurrence
   flagging has something genuine to find.

---

## Conventions

- Branch per task: `track-a/design-system`, `track-b/project-conflicts`.
- `app/domain` and `app/graph` never import from `app/api`.
- `app/ai/client.py` is the only place that talks to Ollama.
- Nothing that reaches a citizen assumes AI is available. Intake must succeed
  with Ollama switched off — that is what keeps the demo alive on venue wifi.
