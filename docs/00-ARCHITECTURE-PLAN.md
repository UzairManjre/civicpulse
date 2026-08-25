# CivicPulse — Architecture & Decision Plan

**Status:** Awaiting review. No implementation until approved.
**Sources analysed:** `smart-city-crm-features.pdf` (product vision), `System_Architecture.md` (scoped build architecture), `CivicPulse_SIH2026.pptx` (pitch deck, 14 slides), `Core_CRM_Architecture.md` (domain-independent CRM platform spec).

---

## 1. Understanding the Product

### 1.1 What it actually is

CivicPulse is **not** a complaint-ticketing system with a map. Its thesis, stated most clearly in the feature doc and the deck, is:

> A city's problems are *connected*. A complaint system that treats them as a flat list of tickets will forever patch symptoms. Model the connections, and you can (a) collapse many complaints into one real cause, and (b) rank fixes by how much downstream damage they prevent.

Everything else — intake, routing, SLAs, dashboards — is table stakes that exists to feed that engine and to close the loop with the citizen so they keep feeding it.

### 1.2 The real problem

Four failures, from deck slide 2 and PDF §1:

| Failure | Consequence |
|---|---|
| Reactive, not predictive | The same pothole is refilled four times; the broken drain under it is never touched |
| Departments in silos | One physical cause becomes three unrelated tickets in three systems |
| No cause-and-effect visibility | Announced projects and live complaints never meet; citizens re-file for work already scheduled |
| Priority by loudness | Whoever complains most gets fixed, not whichever fix prevents the most harm |

### 1.3 Target users and their jobs

| User | Job to be done | Success looks like |
|---|---|---|
| **Citizen / reporter** | "Report this and know something happened" | ≤3 taps to file; sees status change; is told when a project already covers it; confirms the fix themselves |
| **Ward / department officer** | "Work the right thing next" | Opens the console and the top of the list is already the highest-impact issue, with a defensible reason |
| **Supervisor** | "Nothing rots in a queue; the right department owns it" | SLA breaches surface; cross-department root causes get co-assigned |
| **Field crew** | "What do I fix, where, and how do I prove it" | Work order with navigation; resolve-with-photo |
| **Planner / commissioner** | "Which project is worth doing, and is the last one working" | Complaint density + bottleneck severity ranking; conflict warnings |
| **Public / press** | "Is this government actually resolving things" | Open accountability numbers per ward/department |

### 1.4 Design philosophy inherited from the documents

- **MVP-first, engine-later** (`System_Architecture.md`)
- **Configurable, not hardcoded** — departments, categories, locations are data
- **Explainable over clever** — every AI decision ships a plain-language reason
- **Trust is the feature** (deck slide 10) — civic apps die in month two when the status bar stops being believed

These four are non-negotiable and drive most decisions below.

---

## 2. Document Reconciliation — Contradictions Found

The four documents are **not** one spec. They have different jobs and they disagree in five material places.

| # | Conflict | PDF (vision) | System_Architecture.md (build) | Deck (pitch) | Resolution |
|---|---|---|---|---|---|
| **C1** | Graph database | "essentially a graph database problem (Neo4j or similar)" | "A true graph DB (Neo4j) is a **Phase 4+ upgrade** — don't over-engineer this now"; PostGIS proximity only | Slide 8 data layer: "Geospatial / Graph Store (Neo4j)" | **Build the graph, in Postgres.** See R1. |
| **C2** | Is the bottleneck engine in scope? | Phase 2 | Phase 2, reduced to *proximity clustering + LLM root cause only* — blast radius, what-if, spread all dropped | Sold as "THE MOAT", front and centre | **In scope, minus the parts that need data we don't have.** See R2. |
| **C3** | Public feed & upvotes | One bullet ("upvote / me too") | A full Phase 1 service with anti-gaming, privacy fuzzing, priority weighting | Barely mentioned | **Keep — cheapest credibility feature in the set.** |
| **C4** | Project Impact Intelligence | An entire moat pillar, 8 features | "Phase 3, **only if time remains**", reduced to one containment check | Pillar 03, a moat | **Split it.** Two features are near-free and headline-worthy; six need data we don't have. See R4. |
| **C5** | Domain-independent CRM engine | Not mentioned at all | Not mentioned at all | Slides 1, 8, 9, 12 — a core pitch pillar and the entire scalability story | **Build the seams and prove them with a profile switch. Do not build a config engine.** See R5. |

There is also a **silent gap**: `Core_CRM_Architecture.md` is a 1,600-line generic platform spec whose Stage 1 alone (multi-tenancy, config engine, custom entities, workflow designer, permission matrix) is a multi-month product. Taken literally it would consume the entire build window and produce **zero** civic demo value. It must be used as a *capability checklist*, never as a build plan. That is the single biggest scoping risk in this project.

---

## 3. CRM → Product Feature Mapping

**Legend:** **Keep** = build as-is · **Adapt** = keep the capability, redesign around our workflow · **Integrate** = exists, but inside another feature, not as a module · **Defer** = later · **Reject** = do not build

### 3.1 Records & relationships

| CRM capability | Verdict | Becomes | Why |
|---|---|---|---|
| Contacts | **Adapt** | **Reporter** — a thin profile, never a browsable module | We need a person record for notification, verified-vs-anonymous weighting, and citizen-verified closure. We do **not** need contact management: nobody in a municipality "works a contact list". Surfaces only inside an issue's evidence list. |
| Organizations | **Adapt** | **Department** + **Ward** | Both are seeded, admin-owned reference data, not user-created records. A "create organization" flow would be nonsense here. |
| Leads | **Reject** | — | There is no acquisition funnel. A citizen with a problem is not a lead, and framing them as one is exactly the "CRM with a skin" failure. |
| Deals / Opportunities | **Reject** (object) / **Adapt** (concept) | **Priority score** | The *concept* worth stealing is "a scored, ranked thing you work in order". We keep the ranking; we reject the object, the value field, and the close-date. |
| Pipelines | **Adapt** | Issue **status lifecycle** as a filter, not a board | A kanban of civic issues is a UX trap: it sorts by *stage*, but the whole product thesis is that you should sort by *impact*. Stage becomes a filter chip on a ranked list. |
| Person 360 | **Adapt** → **the most important adaptation in this document** | **Node 360** (see §6) | In a CRM the richest record is a person. In a civic system it is a **place**. Staff need "everything that ever happened at this junction", not "everything this citizen ever filed". |
| Relationship management (metadata-driven) | **Adapt** | **InfraEdge** — typed, weighted, directed dependency between physical assets | The CRM doc's relationship object is person↔org. Ours is drain↔road↔junction↔bus-route. Same shape, entirely different payload, and it is the product's spine rather than a side feature. |
| Custom entities | **Reject** (prototype) | — | A custom-entity builder is weeks of work with no demo payload. |

### 3.2 Work & process

| CRM capability | Verdict | Becomes | Why |
|---|---|---|---|
| Cases | **Keep** (renamed) | **Report** (citizen-facing) / **Issue** (staff-facing) | Foundational. See R6 for the one-report-always-belongs-to-an-issue simplification. |
| Activities | **Integrate** | Unified **timeline** on Issue and Node | An "Activities" module is a list of things detached from the thing they happened to. Nobody wants that view. |
| Tasks | **Adapt** | **Work Order** — only ever created from an Issue, only ever assigned to field staff | A standalone task manager competes with the issue queue and splits attention. |
| Notes | **Integrate** | Internal comment events in the issue timeline | Not a separate object, not a separate tab. |
| Communication history | **Integrate** | Same timeline + a notification delivery log | |
| Follow-ups | **Adapt** | **SLA timers** + automatic citizen-verification prompts | Manual "set a follow-up reminder" is CRM muscle memory. In an SLA-governed system the follow-up should be automatic or it will not happen. |
| Automation | **Integrate** | ~6 named server-side rules (route, escalate, cluster, flag conflict, flag recurrence, request verification) | Real, but as code with named events — not a visual builder. |
| Workflow management | **Integrate** + **Reject builder** | as above | The workflow *designer UI* on deck slide 9 is a product in itself. We build the seam (rules are declarative config), not the canvas. |
| SLA & escalation | **Keep** (simplified) | Per-priority deadline + one escalation hop | Drop business-hours calendars, holiday tables, pause states, multi-level chains — all real, none demoable in the time available. |
| Approvals | **Adapt** | **Root-cause confirm/reject** by staff | The CRM approval engine collapses to exactly one high-value instance: a human must sign off on the AI's root-cause hypothesis before it drives routing. That single approval is our whole human-in-the-loop story. |

### 3.3 Information & surfaces

| CRM capability | Verdict | Becomes | Why |
|---|---|---|---|
| Search | **Keep**, **Adapt** shape | Location-first global search (street, ward, node, issue #) | CRM search is contact-first. Ours must resolve *places* first, because that is how staff think. |
| Filtering | **Keep** | Filter chips on the ranked list + map | Genuinely load-bearing in ops. |
| Tags | **Defer** | — | Category + node type + ward already cover every real query. Free-form tags in a multi-department government system produce governance debt and inconsistent data with no upside in a prototype. |
| Custom fields | **Defer** (seam only) | `attributes` JSONB per category | Category-specific attributes exist in the schema; a field-builder UI does not. |
| Dashboards | **Adapt**, hard | Exactly **two**: **Ward Pulse** (operational, *is* the home screen) and **Public Accountability** | A generic dashboard module and a KPI-card wall are the two most common ways this product becomes generic SaaS. The operational dashboard should not be a page you visit — it should be the worklist you land on. |
| Reports | **Defer** | CSV + JSON export of issues | Also does double duty as the "Open API for journalists/RTI" trust feature at near-zero cost. A report builder is rejected. |
| Analytics | **Adapt** | Resolution time / backlog / recurrence / complaint density, computed and surfaced *in context* | Numbers appear next to the thing they describe (ward, department, node), not in a separate BI section. |
| Notifications | **Keep** | Status change, SLA breach, verification request | In-app real; SMS/push simulated. |
| Documents | **Adapt**, radically | Photo evidence on reports and work orders. That is the only document type. | Versioning, folders, OCR, expiry, classification — all rejected. A civic prototype has exactly one document use case: proof. |
| Calendar | **Reject** (module) / **Integrate** (logic) | Project date ranges, SLA deadlines, conflict windows | Date logic matters; a calendar view does not. |
| Import / Export | **Export Keep / Import Reject** | CSV + JSON out | Import has no demo value and invites data-quality bugs mid-demo. |

### 3.4 Platform

| CRM capability | Verdict | Becomes | Why |
|---|---|---|---|
| User / team management | **Adapt** (thin) | Seeded staff, department membership, 4 roles, demo role-switcher | |
| Permissions | **Adapt** | 4 roles; route-level + department-scoping on records | Field-level permission engine rejected — invisible in a demo, expensive to build. |
| Multi-tenancy | **Defer** (seam only) | `tenant_id` + domain profile; no tenant admin UI | |
| Configuration engine | **Defer** (seam only) | One `domain_profile` record driving terminology, categories, statuses, SLA matrix, routing | See R5 — we prove reconfigurability by *switching profiles live*, which is more convincing than a half-built builder. |
| Audit log | **Keep** | Merged into the timeline (R7) | |
| Event bus | **Defer** | Named in-process events, no broker | Keeps the seam so it is swappable; adds no infrastructure. |
| Integrations / webhooks | **Reject** (prototype) | Read-only public JSON endpoints only | |
| AI agents (autonomous action) | **Defer** | — | |
| AI governance record | **Keep** | `ai_result` rows: model, prompt version, input, output, confidence, explanation, human verdict | Nearly free once you are already storing LLM output, and it is the direct evidence for the deck's entire trust pillar. |

### 3.5 What the CRM document **fails** to describe — and this product needs

The generic CRM spec was written for people-and-org workflows. Seven things it does not model are load-bearing here:

1. **Geospatial as a primitive, not an option.** `Core_CRM_Architecture.md` §23 calls geo "optional… not mandatory parts of the base engine". For CivicPulse, location *is* the join key between every entity.
2. **Many-to-one evidence aggregation.** The CRM has "duplicate merge" as a data-hygiene afterthought. Here, N reports collapsing into 1 issue is the **primary object-formation rule**, not cleanup.
3. **Physical asset topology.** Nothing in the CRM doc can express "this drain feeds that junction". Without it there is no product.
4. **A public read surface.** The CRM assumes authenticated internal users. Civic requires an entire second, anonymous, public experience layer (feed, map, accountability). That is not a permission setting — it is a second application.
5. **Externally-authorised closure.** CRM cases close on staff authority. Here, "Resolved" is a *claim* and closure requires the reporter to confirm. The status model genuinely differs.
6. **Cross-department co-ownership.** CRM cases have one owner. A drainage root cause may need Water and Roads jointly, with neither able to close it alone.
7. **Proof-of-work.** Resolution requires field photo evidence, and the *absence* of it is itself a signal (the accountability check in PDF §4).

---

## 4. PPD2 Analysis — Answering the Nine Questions

**1. What makes this different from a conventional CRM?**
A CRM records what happened to *people*. CivicPulse infers what is happening to a *city* — it treats reports as sensor readings on a physical network and reasons over the network. The unit of value is not a well-managed ticket; it is a correctly identified cause.

**2. What is the central workflow?**
`Report → cluster into Issue → attach to Infrastructure Node → propagate through dependency graph → rank by blast radius → assign & fix → citizen verifies.` Everything else is support.

**3. What is the primary object?**
Three tiers, and getting this right is most of the design:
- **Citizen's primary object:** their **Report** (one thing, one status, personal).
- **Staff's primary object:** the **Issue** — a cluster of reports representing *one real-world problem*. Staff never work individual reports; reports are evidence.
- **Analysis primary object:** the **Infrastructure Node**.

**4. What should users see first?**
- Citizen → the report button, and the status of their own reports. Nothing else.
- Staff → **a ranked worklist**, sorted by blast radius, each row carrying its one-line reason. Not a KPI wall. Not a map. The map is a lens on the list.

**5. What should require the fewest clicks?**
Filing a report (photo → auto-location → submit; category and severity inferred, never a dropdown maze) and, on the ops side, *open the top issue → assign it*.

**6. Which CRM concepts hide behind our terminology?**
Case→Report/Issue · Contact→Reporter · Account→Department/Ward · Pipeline stage→Status · Opportunity score→Priority/Blast radius · Activity/Interaction→Timeline event · Task→Work order · Approval→Confirm root cause · Custom object→Infrastructure node.
**The words "CRM", "case", "contact", "pipeline", "record" must not appear anywhere in the UI.**

**7. Which CRM features become infrastructure rather than modules?**
Audit, interactions, notes, notifications, automation, permissions, search indexing, event bus, AI governance. All present, none navigable.

**8. Ideal end-to-end workflow?** See §7.

**9. What makes it feel purpose-built?**
Five concrete things: (a) the home screen is a ranked worklist, not a dashboard; (b) the map renders the *dependency graph*, not just pins; (c) the system talks the citizen *out of* filing when a project already covers it; (d) closure needs the citizen, not the department; (e) every priority number has a reason attached that a councillor could read aloud.

---

## 5. Recommendations — Challenging the Documents

Format: **Current → Problem → Proposal → Why better**

### R1. Build the dependency graph — in Postgres, not Neo4j
- **Current:** PDF and deck say Neo4j; `System_Architecture.md` says drop the graph entirely to Phase 4 and ship proximity clustering only.
- **Problem:** Both are wrong in opposite directions. Neo4j is a second datastore, a second query language, a second deploy and a sync problem — for a graph of a few thousand nodes. Dropping the graph is worse: without it there is no blast radius, no what-if, no prioritisation story, and the prototype becomes precisely the "glorified ticketing system layered with a map" the PDF opens by criticising.
- **Proposal:** Model `infra_node` and `infra_edge` as first-class Postgres tables. Traverse with recursive CTEs, geo with PostGIS. Blast radius = weighted downstream reachability within N hops.
- **Why better:** At city-ward scale a recursive CTE returns in single-digit milliseconds. We get the entire moat inside the MVP for roughly a day of work, on one datastore, with zero new operational surface. "Neo4j when volume justifies it" stays as a roadmap answer.

### R2. Replace *predictive spread* with *recurrence flagging*
- **Current:** Epidemic-style forecasting of which junctions become problem spots in 2–4 weeks (PDF §3, deck slide 5).
- **Problem:** It requires historical propagation data that does not exist. Anything we build is a curve fitted to our own seed data. A judge who asks "what is this trained on?" ends the conversation.
- **Proposal:** Ship **recurrence flagging** instead — same location resolved N times in M months → auto-flag as systemic, needs redesign not another patch.
- **Why better:** Deterministic, verifiable, computed from real system history, and it delivers the *identical narrative payload* ("stop patching, fix the cause") with none of the credibility risk. It is already in the PDF, so nothing is invented.

### R3. Deterministic explanations for scores; LLM only for genuine inference
- **Current:** "Every priority score comes with a plain-language reason" — implicitly LLM-generated.
- **Problem:** An LLM asked to explain a number it did not compute will produce fluent, occasionally wrong prose. Wrong explanations of a *correct* score are worse than no explanation — and this is the trust pillar.
- **Proposal:** Blast-radius and priority explanations are **template-generated from the actual traversal** — "ranked #1: affects 3 downstream junctions, 1 school route, ~4,200 residents; open 6 days". Reserve the LLM for the one place real inference is needed: the root-cause hypothesis.
- **Why better:** Explanations become provably correct by construction, instant, free, and offline-safe. The LLM is used where it is genuinely better than code, and nowhere else — a much stronger answer than "we use AI everywhere".

### R4. Split Project Impact Intelligence — take the two cheap wins now
- **Current:** Eight features, all "Phase 3, only if time remains".
- **Problem:** Two of the eight are the highest impact-per-line-of-code features in the entire document set, and deferring them wholesale throws them away. The other six need budget/progress data nobody has.
- **Proposal:** Into the MVP: **reverse impact lookup** (on submit, if the location falls inside an active project, tell the citizen and offer to follow it instead of filing) and **multi-agency conflict detection** (two projects, overlapping geometry, overlapping date windows → flag). Both are single PostGIS queries against seeded data. Defer before/after tracking, budget ratio, redistribution modelling, public Gantt.
- **Why better:** Reverse lookup is the most *emotionally* legible feature in the product — the system visibly saves the citizen a wasted complaint, live, on stage. Conflict detection is the one the PDF itself calls "a headline feature for Indian municipal use cases". Together: under a day. The deferred six: weeks, and dependent on data we cannot source.

### R5. Prove domain-independence with a profile switch, not a config engine
- **Current:** Deck slides 9 and 12 sell a workflow designer, dashboard builder, custom entity builder, and a 64,756-institution TAM.
- **Problem:** A real metadata-driven configuration engine is the single largest item in the entire document set. Half-built, it demos as an empty form builder — which actively *undermines* the claim.
- **Proposal:** Put every piece of domain vocabulary — terminology, categories, statuses, SLA matrix, department routing, node types — into one `domain_profile` record. Ship two seeded profiles: **Urban Ward** and **Campus**. Add an admin toggle that reconfigures the running app.
- **Why better:** "Watch me turn this into a campus facilities system in four seconds, no deploy" is a far stronger proof of the same claim than any builder UI, costs about a day, and forces the codebase to actually be domain-clean instead of merely claiming to be.

### R6. Reports are evidence; Issues are the unit of work
- **Current:** `System_Architecture.md` schema has a `cases` table with a nullable `cluster_id` and a separate `clusters` table.
- **Problem:** Nullable cluster produces two classes of thing that behave differently everywhere — every list, filter, assignment, SLA and status path needs a branch for "clustered vs unclustered". This bug-farms endlessly.
- **Proposal:** **Every report belongs to exactly one issue.** A lone report is simply an issue with one piece of evidence. Clustering is `move report from issue A to issue B`, then garbage-collect empty issues.
- **Why better:** One code path everywhere. Status, SLA, assignment, routing and priority live on Issue only, always. Clustering becomes a re-parent operation instead of a state transition. Significantly less code, dramatically fewer edge cases.

### R7. Collapse audit + interaction + activity + note into one append-only timeline
- **Current:** `Core_CRM_Architecture.md` defines Interaction (§7), Audit Event (§26), and activity/notes separately.
- **Problem:** Three tables holding "a thing that happened", three write paths, and a UI that must merge them chronologically anyway.
- **Proposal:** One `timeline_event` table: actor (human/system/AI), verb, subject, payload, visibility (public/internal). The audit log is a filtered view of it.
- **Why better:** One write path, one read path, chronology for free, and public-vs-internal becomes a column instead of an architecture.

### R8. The graph must be *visible*, not merely computed
- **Current:** No document specifies how the dependency graph is presented; the deck shows it only as prose.
- **Problem:** If the graph exists only inside a scoring function, the demo looks like a ticketing app with an unexplained number. The reviewer cannot see the moat.
- **Proposal:** On the issue map, render the node-link subgraph — the faulted node, its downstream nodes, edges highlighted by propagation, affected routes drawn.
- **Why better:** It converts the central claim from an assertion into something visible in one screenshot. This is the money shot; it should be designed, not incidental.

### R9. Design for a demo that survives no internet
- **Current:** Not addressed anywhere.
- **Problem:** Every AI feature sits on a network call. Venue wifi fails. A dead demo is a lost hackathon, and this risk is entirely foreseeable.
- **Proposal:** Every LLM output is persisted in `ai_result`; seed data ships pre-computed. A deterministic keyword+category rule classifier is the fallback path, always present, auto-engaged on API failure with a visible "offline classification" badge.
- **Why better:** The demo cannot die. The fallback is also an honest engineering answer to "what if the model is down", which is a question judges ask.

### R10. Reject the KPI-card wall
- **Current:** `Core_CRM_Architecture.md` §20 — dashboards of KPI cards, charts, lists, alerts.
- **Problem:** It is the default that makes every product look like the same SaaS template, and it answers no question a ward officer actually has.
- **Proposal:** The staff home is a **ranked worklist**. Metrics appear inline, next to the entity they describe.
- **Why better:** A ward officer's real question is "what do I do next", not "what is my average". Answer that in row one.

---

## 6. Information Architecture & Data Model

### 6.1 Entities — 12 total (vs. 29 in the generic CRM spec)

| # | Entity | Purpose | Key attributes | Lifecycle | Appears in |
|---|---|---|---|---|---|
| 1 | **Report** | One citizen submission — *evidence*, never the unit of work | id, reporter_id, channel, description, photo_url, lat/lng, public_lat/lng (fuzzed), category, ai_severity, issue_id, node_id, upvote_count, created_at | none of its own — inherits issue status | Intake, My Reports, issue evidence list, public feed |
| 2 | **Issue** | The real-world problem. **The staff unit of work.** | id, title, category, ward_id, node_id, department_id, co_department_ids, status, priority_score, blast_radius, priority_reason (templated), root_cause_summary, root_cause_confidence, root_cause_verdict, sla_deadline, report_count, first_seen_at, resolved_at, verified_at | Submitted → Acknowledged → Assigned → In Progress → Resolved (claimed) → Verified / Reopened | Ward Pulse, issue detail, map, Node 360 |
| 3 | **InfraNode** | A physical asset: junction, road segment, drain, feeder, transit stop, water main | id, type, name, geom, ward_id, criticality, population_served, attributes | active / degraded / faulted (derived from open issues) | Node 360, map graph overlay, blast-radius math |
| 4 | **InfraEdge** | Directed dependency between nodes — **the graph** | id, source_node_id, target_node_id, dependency_type, weight | static (admin-editable) | Graph overlay, traversal |
| 5 | **Ward** | Admin + geographic unit | id, name, code, boundary (polygon), population | static | Filters, dashboards, routing |
| 6 | **Department** | Owning org unit | id, name, categories[], sla_policy, staff[] | static | Routing, console scoping, accountability |
| 7 | **User** | citizen / staff / supervisor / admin | id, name, role, contact, verified, department_id, ward_id | active / suspended | Auth, assignment, credibility weighting |
| 8 | **Project** | Announced government project | id, name, type, department_id, geom, status, start/expected_end, description, budget? | Announced → In Progress → Completed | Reverse lookup, conflict detection, planner console |
| 9 | **WorkOrder** | Field task derived from an issue | id, issue_id, assignee_id, instructions (LLM-drafted), status, due, resolution_photo_url, resolved_at | Open → In Progress → Done | Field queue, issue detail |
| 10 | **TimelineEvent** | Append-only history — audit + interactions + notes + notifications, unified (R7) | id, subject_type, subject_id, actor_type, actor_id, verb, payload, visibility, created_at | immutable | Issue timeline, Node 360, audit view |
| 11 | **AIResult** | Governance record for every model call | id, task_type, model, prompt_version, input_ref, output, confidence, explanation, human_verdict, approved_by, created_at | pending → confirmed / rejected | Root-cause panel, AI audit |
| 12 | **DomainProfile** | All domain vocabulary and rules as data (R5) | id, name, terminology, categories[], statuses[], sla_matrix, routing_rules, node_types[] | versioned | Admin, everywhere via a config hook |

Supporting join tables: `report_upvote` (unique on report+user), `issue_department` (co-ownership).

### 6.2 Relationships

```
User ──files──> Report ──evidence-of──> Issue ──occurs-at──> InfraNode
                                          │                      │
                                          ├──owned-by──> Department
                                          ├──located-in──> Ward <──contains── InfraNode
                                          ├──spawns──> WorkOrder ──assigned-to──> User
                                          └──has-many──> TimelineEvent, AIResult

InfraNode ──InfraEdge(weight, type)──> InfraNode        (the dependency graph)
Project ──covers(geom)──> Ward / InfraNode / Issue      (impact + reverse lookup)
Project ──conflicts-with(geom ∩ dates)──> Project       (multi-agency detection)
DomainProfile ──configures──> everything above
```

### 6.3 Derived, never stored as entities

`blast_radius` · `priority_score` · `priority_reason` · `recurrence_flag` · `conflict_flag` · node health. All computed from the graph and recomputed on write; cached on Issue for list performance.

---

## 7. Core Workflows

### W1 — Citizen files a report *(the most important flow in the product)*

```
Entry: "Report an issue" (home, one button)
  ↓ photo (camera/upload) + auto geolocation
  ↓ description (text or voice-to-text)
  ↓ ── INTERCEPT 1: reverse project lookup ────────────────
  │    location inside an active project's geometry?
  │    → "Road-widening on this stretch completes in March.
  │       Follow this project instead?"  [Follow] [File anyway]
  ↓ ── INTERCEPT 2: near-duplicate ───────────────────────
  │    open report within R metres, same/related category?
  │    → show it: "3 people already reported this"
  │       [This is my issue too] (upvote) [File separately]
  ↓ AI classify → category + severity + reason  (fallback: rules)
  ↓ snap to nearest InfraNode
  ↓ cluster → attach to existing Issue or create new
  ↓ route to department · start SLA clock
Result: reference number, live status, expected resolution date
Next: track, or view on the public map
```

- **Empty:** first-time users see a one-line explainer, not an illustration.
- **Loading:** submission is optimistic; AI classification streams in after ("Classifying…" → category chip).
- **Error:** no geolocation → manual map pin. No network → queue locally, submit on reconnect.
- **Edge:** photo/description mismatch, off-boundary location, repeat filer, anonymous submission.

### W2 — Officer triages *(the money shot)*

```
Entry: Ward Pulse — the ranked worklist, the landing page
  Row: title · report count · blast radius · SLA state · one-line reason
  ↓ open Issue
  Left:   evidence (N reports, photos, timeline)
  Right:  node context + dependency subgraph rendered on the map
  Centre: AI root-cause hypothesis + confidence + evidence
          → [Confirm] [Reject] [Edit]          ← the one human-in-the-loop gate
  ↓ Confirm → suggested department (and co-department if cross-domain)
  ↓ Assign → auto-drafted work order → field crew
Result: issue Assigned, citizen notified, SLA running
Next: the list re-ranks; the next issue is already at the top
```

### W3 — Field resolve · W4 — Citizen verify

```
Work order → navigate → fix → resolve WITH photo (mandatory)
  ↓ Issue → "Resolved — awaiting verification"
  ↓ reporter(s) notified
  ↓ [It's fixed] → Verified (closes)   [Still broken] → Reopened (escalates, keeps history)
  ↓ no response in 7 days → auto-close, marked "unverified" in accountability stats
```

Resolution without a photo near an active project raises the **accountability flag** (PDF §4).

### W5 — Planner
Project console → impact radius (wards + active issues inside) → **conflict warnings** → complaint-density ranking → **what-if:** "if we fix node X, total downstream bottleneck score drops 62%".

### W6 — Public
Map/feed with fuzzed locations and anonymous-by-default attribution → upvote instead of re-filing → accountability page: resolution time and verified-closure rate per ward and department.

---

## 8. Screens & Navigation

**Two shells, not one app with hidden menus.** This is deliberate: it is what stops it feeling like a CRM with role toggles.

```
CITIZEN (public / mobile-first)          OPS CONSOLE (staff / desktop)
─────────────────────────────            ──────────────────────────────
/                Report + my reports     /ops            Ward Pulse ← home, ranked list
/report          Intake flow (W1)        /ops/issue/:id  Issue detail (W2)
/report/:id      Status + timeline       /ops/map        Map + graph overlay
/map             Public map & feed       /ops/node/:id   Node 360
/projects        Announced projects      /ops/field      Work orders / field queue
/accountability  Open performance data   /ops/projects   Projects, conflicts, what-if (W5)
                                         /ops/admin      Departments, SLA, domain profile
```

11 screens. Every one answers a distinct question; none exists because a CRM has one.

---

## 9. MVP Scope

### 9.1 Core MVP — the demo spine
1. Citizen intake: photo + geo + description
2. AI categorisation + severity + reason (with rule fallback)
3. Near-duplicate interception → upvote instead of file
4. **Reverse project lookup interception** (R4)
5. Snap-to-node attachment
6. Report → Issue clustering (spatial + temporal + category-relationship table)
7. LLM root-cause hypothesis + confidence + **human confirm/reject**
8. **Dependency graph + blast-radius scoring + templated explanation** (R1, R3)
9. **Ward Pulse ranked worklist** — the staff home
10. Issue detail with evidence, node context, **rendered subgraph** (R8)
11. Status pipeline + notifications + **citizen-verified closure**
12. Public map/feed with upvotes and location fuzzing
13. Node 360
14. **What-if fix simulation** (cheap once #8 exists)
15. **Recurrence flagging** (R2)
16. **Multi-agency conflict detection** (R4) — *first item to cut if the schedule slips*

### 9.2 Supporting MVP
Auth + 4 roles + demo role-switcher · seed data (ward, ~60-node graph, projects, resolved history for recurrence) · SLA timers + one escalation hop · work orders + resolve-with-photo · `ai_result` governance records · unified timeline · domain profile config + **profile switch demo** (R5) · offline-safe AI fallback (R9) · design system primitives.

### 9.3 Phase 2 — in priority order
Public accountability dashboard · CSV/JSON open API · simulated WhatsApp intake pane (same API, no external dependency) · LLM-drafted work orders · NL query over issues · vision spam-check on photos · i18n seam + one second language · before/after project impact tracking.

### 9.4 Explicitly out of scope
Neo4j / any second datastore · predictive spread & epidemic forecasting · real WhatsApp Business API / IVR / telephony · sensor & IoT fusion · shadow-ticket ingestion from news/social scraping · participatory budgeting · budget-to-impact ratio · predictive redistribution modelling · predictive maintenance flagging · gamification & badges · workflow designer, dashboard builder, custom-entity builder, report builder · multi-tenant administration · real SMS/push (Twilio/FCM) · leads / deals / pipelines · document management (versioning, folders, OCR, expiry) · calendar module · data import · native mobile apps.

---

## 10. Technical Architecture

### 10.1 Stack *(pending Q1)*

| Layer | Choice | Rationale |
|---|---|---|
| App | **Next.js 15 (App Router) + TypeScript** | Both experience shells + the API in one deployable; server components keep geo/graph queries on the server; one language for the team |
| API | Route handlers + server actions, REST-shaped under `/api/v1` | Honours the API-first principle without a second service |
| DB | **Postgres + PostGIS** (Neon / Supabase free tier) | Geospatial *and* the dependency graph (recursive CTE) in one store — R1 |
| ORM | **Drizzle** + raw SQL for geo/recursive queries | Typed schema without fighting the ORM over PostGIS |
| Map | **MapLibre GL JS** + free OSM style | No API key, no billing risk mid-demo; supports the node-link overlay |
| AI | **Anthropic Claude API**, strict JSON output, results persisted, rule-based fallback | R3, R9 |
| Auth | Cookie session + JWT, seeded accounts, demo role-switcher | Sufficient for the prototype; OIDC is a roadmap line |
| UI | Tailwind + a small hand-built primitive set | Avoids the generic component-kit look |
| Deploy | Vercel + Neon | Live URL for judges |

### 10.2 Module boundaries

```
app/(citizen)/…      app/(ops)/…          ← two experience shells
components/          ui primitives + domain components (shared)
lib/domain/          intake · clustering · routing · sla · verification
lib/graph/           traversal · blast-radius · what-if · recurrence
lib/geo/             PostGIS helpers · fuzzing · snap-to-node
lib/ai/              provider adapter · prompts (versioned) · schemas · fallback
lib/config/          domain profile loader + terminology hook
lib/events/          named in-process events → rules
db/                  schema · migrations · seed
```

Rule: `lib/domain` and `lib/graph` never import from `app/`. `lib/ai` sits behind one adapter interface so the provider is swappable — the one Core-CRM principle worth honouring literally.

### 10.3 Blast radius (the core algorithm)

```sql
WITH RECURSIVE downstream AS (
  SELECT target_node_id AS node, weight AS w, 1 AS hop
    FROM infra_edge WHERE source_node_id = $1
  UNION ALL
  SELECT e.target_node_id, d.w * e.weight, d.hop + 1
    FROM infra_edge e JOIN downstream d ON e.source_node_id = d.node
   WHERE d.hop < 4 AND d.w * e.weight > 0.05
)
SELECT sum(w * n.criticality)      AS blast_radius,
       sum(w * n.population_served) AS people_affected,
       count(*)                     AS downstream_nodes
  FROM downstream d JOIN infra_node n ON n.id = d.node;
```

`priority = f(blast_radius, ai_severity, report_count, age_days, verified_reporter_ratio)`, with each contributing term captured so R3's templated explanation is generated from the same numbers that produced the score. **What-if** = re-run with node X's fault cleared; report the delta.

### 10.4 State & data flow
Server components read directly; mutations are server actions returning fresh data; only genuinely client-side state (map viewport, filters, intake draft) lives in the client. No global store, no client-side data layer — the prototype does not need one.

---

## 11. Design & UX Direction

**Principle: in a civic operations tool, colour is data.** The interface is near-monochrome; hue is reserved *exclusively* for semantic meaning — severity, SLA state, status. Nothing is coloured for decoration. This single rule does more for the "purpose-built, not generic SaaS" feel than any other choice.

- **Type:** one family (Inter or system stack), tabular numerals for every metric so ranked lists align.
- **Spacing:** 4px base scale; generous in the citizen shell, tight and information-dense in the ops console. The two shells deliberately have *different densities* — a ward officer scanning 40 issues and a citizen filing one report have opposite needs.
- **Layout:** ops = list-primary with a map lens; citizen = single-column, one primary action per screen.
- **No card grids.** Lists and tables with real hierarchy. Cards appear only where an item genuinely is a self-contained object (a report's photo evidence).
- **Progressive disclosure:** issue detail is one page with collapsible evidence, not five tabs.
- **Motion:** state transitions only (status change, re-rank). No decorative animation.
- **Map:** a tool, never a hero. It opens at ward extent, not a spinning globe.
- **Empty states:** a sentence and the primary action. No illustrations.
- **Theme:** light-first, tokens theme-aware, dark mode for the ops console.

---

## 12. Risks & Failure Points

| # | Risk | Severity | Mitigation |
|---|---|---|---|
| 1 | **The graph is hand-seeded** — "it only works because you drew it" | High | Derive road/junction nodes automatically from OSM geometry so the topology is real; hand-author only the drainage/power overlay. Ship an admin graph editor showing a municipality could map a ward in an afternoon. Be explicit that it is seeded — pretending otherwise is worse. |
| 2 | **LLM hallucinates a root cause** | High | Human confirm/reject gate before it drives routing; grounded category-relationship table; confidence shown; "uncertain" is a valid output. |
| 3 | **Demo dies without internet** | High | R9 — pre-computed seed, persisted AI results, deterministic fallback with a visible badge. |
| 4 | **Scope: 16 core items** | High | Strict build order (§13); items 14–16 are cheap *only after* 8 exists; #16 is the declared cut line. |
| 5 | **Reads as a ticketing app** | High | R8 — render the graph. If the reviewer cannot *see* the dependency reasoning, it does not exist for them. |
| 6 | **"Domain-independent CRM" reads as unfocused** | Medium | R5 — one four-second profile switch, then back to the civic story. Do not lead with the platform pitch. |
| 7 | **Clustering over- or under-merges** | Medium | Tunable radius/window; staff can split/merge; category-relationship table constrains cross-category merging. |
| 8 | **Privacy — public feed exposes locations** | Medium | Fuzz to ~25 m for display, precise internally; anonymous by default; opt-in named. |
| 9 | **Upvote gaming** | Low-Med | One vote per user per report; verified weighted higher; upvotes boost *within* a severity tier and can never let a low-danger issue outrank a high-danger one. |
| 10 | **Map/tile performance with graph overlay** | Low-Med | Viewport-bounded queries; render the subgraph only for the selected issue. |
| 11 | **Photo storage / upload latency** | Low | Client-side compression; object storage with signed URLs; seeded demo images. |

**Pre-mortem — the two most likely ways this fails:** (a) we build all 16 core items to 70% and none of them lands cleanly; (b) we build the intake and console beautifully, run out of time before the graph, and ship the exact product the source documents open by criticising. The build order below is designed against both: the graph lands *early*, not last.

---

## 13. Implementation Order

| Step | Deliverable | Unblocks |
|---|---|---|
| 0 | Repo, Next.js + TS + Tailwind, Postgres+PostGIS, Drizzle, CI, deploy | everything |
| 1 | Schema + migrations + **domain profile config** | all domain code |
| 2 | Seed: ward, ~60-node graph (OSM-derived + hand overlay), departments, users, projects, historical resolved issues | graph work, recurrence, demo |
| 3 | Design system primitives + the two app shells | all UI |
| 4 | Auth, roles, demo role-switcher | ops screens |
| 5 | **Graph engine** — traversal, blast radius, templated explanation *(early, deliberately — this is the moat)* | 9, 10, 14, 15 |
| 6 | Report intake + geo + photo + snap-to-node | everything citizen-side |
| 7 | AI adapter, versioned prompts, `ai_result`, rule fallback | classification, root cause |
| 8 | Clustering → Issue formation (R6) | ops console |
| 9 | **Ward Pulse ranked worklist** | first end-to-end demo |
| 10 | Issue detail + root-cause confirm/reject + assignment | triage flow |
| 11 | Map + **dependency subgraph overlay** (R8) | the money shot |
| 12 | Work orders + field resolve-with-photo | closure |
| 13 | Status pipeline + notifications + citizen verification | the loop closes |
| 14 | Public feed/map + upvotes + fuzzing | duplicate reduction, liveness |
| 15 | Projects: reverse lookup + conflict detection | R4 |
| 16 | What-if simulation + recurrence flagging | planner story |
| 17 | Node 360 | analysis |
| 18 | Profile switch demo (R5) | platform story |
| 19 | Polish, empty/error/loading states, seed-driven demo script | delivery |

**First vertical slice (target: end of step 9):** a citizen files a report → it clusters → it ranks on the officer's worklist with a real blast-radius explanation. That single path proves the entire thesis; everything after widens it.

---

## 14. Assumptions Made

1. Prototype for SIH 2026 evaluation, not production deployment.
2. Responsive web only; no native apps.
3. A single city + 2–3 wards is sufficient demo scope.
4. Infrastructure topology must be seeded — no public API supplies it.
5. Project data is seeded; no live government integration exists.
6. English first, i18n as a seam.
7. Demo runs on seeded data with a scripted path, plus live filing on stage.
8. SMS/push are simulated in-app; no telephony spend.
9. `report → issue` clustering is spatial + temporal + category-constrained, thresholds tunable, staff-overridable.
10. Public location fuzzing at ~25 m; anonymous by default.
11. One tenant; `tenant_id` present as a seam only.
12. Free-tier hosting; no paid infrastructure assumed beyond LLM API usage.

---

## 15. Questions Requiring Your Decision

**Q1 — Stack.** Next.js full-stack TypeScript (one repo, one deploy, fastest) **or** React + separate Python/FastAPI backend (matches `System_Architecture.md`'s suggestion, better if teammates must work in parallel on separate services, better if the team is stronger in Python)? *Which is your team actually fluent in, and how many people need to work simultaneously?*

**Q2 — The scope call (most important).** Do you accept **R1** — build the dependency graph in Postgres inside the MVP, so blast radius and what-if are demoable — rather than `System_Architecture.md`'s plan of proximity-clustering only? This is the difference between a differentiated prototype and a well-built ticketing app. *Strong recommendation: yes.*

**Q3 — What is the exact SIH problem statement?** ID and text. Not present in any document, and it materially affects emphasis — particularly whether the "domain-independent CRM engine" framing is *required* by the PS or is your own positioning (which changes how much weight R5 gets).

**Q4 — Which real place do we model?** A ward of a specific city (which?) — judges respond far better to a real, recognisable place with real road geometry than to "Ward 4". Also: do you want the **Campus** second profile for the platform pitch (slide 12), or a second city ward?

**Q5 — Timeline and team size.** Days remaining until submission, and how many people building. This determines how far down §13 we get and whether Phase 2 items are realistic.

**Q6 — LLM key and demo connectivity.** Do you have an Anthropic (or OpenAI) API key available? And will the demo have reliable internet, or should we assume offline and pre-compute everything?

**Q7 — Multi-channel.** Build the simulated WhatsApp intake pane (~2 hours, hits the same API, proves the channel abstraction, no external dependency), or leave `channel` as data-only with seeded WhatsApp/IVR reports showing in the channel mix?

---

*Awaiting answers to §15 and approval of §9 scope before any implementation begins.*
