# CivicPulse

An AI-native civic issue platform for Smart India Hackathon 2026.

Citizens report problems. CivicPulse clusters those reports into **issues** — one real-world
problem, not N tickets — attaches each to a physical **infrastructure node**, and ranks issues
by how much downstream damage they cause, so departments fix the *cause* instead of repeatedly
patching the *symptom*.

> Most civic apps are ticketing systems with a map. This one models the city as a dependency
> graph and prioritises fixes by blast radius, with a plain-language reason attached to every score.

## Status

**Planning.** No implementation has begun.

The architecture and scope decisions are in
[`docs/00-ARCHITECTURE-PLAN.md`](docs/00-ARCHITECTURE-PLAN.md) — read that first. It covers:

| § | Contents |
|---|---|
| 1–2 | Product understanding and the five contradictions between the source documents |
| 3 | Generic CRM → CivicPulse feature mapping (keep / adapt / integrate / defer / reject) |
| 4 | What makes this a product rather than a re-skinned CRM |
| 5 | Ten recommendations that challenge the source documents |
| 6–8 | Data model, core workflows, screen and navigation architecture |
| 9 | MVP scope, and what is explicitly out of scope |
| 10–11 | Technical architecture and design direction |
| 12–13 | Risks, pre-mortem, and build order |
| 14–15 | Assumptions, and open questions requiring a decision |

## Source documents

Kept in `docs/source/` locally and excluded from this public repo by default
(pre-submission competition material). See `.gitignore`.
