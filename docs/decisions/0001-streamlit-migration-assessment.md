# 0001 — Streamlit migration assessment

- **Status:** Rejected for the product UI
- **Date:** 3 December 2026
- **Decision owner:** Product engineering

## Context

ProcuraOS is a transaction system, not a reporting app. The browser UI is the
place where a person raises a request, shortlists suppliers, compares total cost,
records an award, receives goods, approves an invoice and posts to the ledger.
Every screen is permission-gated and every action is version-bound.

The current frontend is a Next.js 14 App Router application (React 18,
TypeScript) talking to the FastAPI service:

- **18 routes**, including six list screens and six record-detail screens.
- **~7,000 lines** of TSX/TS and **~2,250 lines** of CSS built on one token set.
- A 17-screen Playwright journey covers the full request → ledger path for six
  roles, with zero console, page or HTTP errors.
- The API, database, permission model, seed data and 98 backend tests are
  independent of the UI and would survive any frontend choice.

The question was whether the UI should be rebuilt in Streamlit.

## What a Streamlit rebuild would and would not reuse

| Layer | Reuse |
| --- | --- |
| FastAPI endpoints, SQLAlchemy models, migrations, seed script | Reuse as-is |
| Permissions, separation-of-duties and version checks | Reuse as-is (enforced server-side) |
| Auth token handling, session bootstrap, role-aware navigation | Rebuild |
| All 18 routes and their loading/empty/error states | Rebuild |
| Forms, validation, inline API errors and version conflicts | Rebuild |
| Tables, filters, comparison matrix, money/quantity formatting | Rebuild |
| The Rail-Ledger design system, typography and responsive rules | Rebuild |
| Keyboard/focus behaviour and screen-reader structure | Rebuild and re-test |
| The 17-screen end-to-end journey | Rewrite against the new UI |

The backend is the durable asset. The interface is the part that would be
discarded.

## Why Streamlit is a poor fit for this interface

Streamlit optimises for short, exploratory Python scripts. ProcuraOS needs the
opposite: long-lived, role-specific transaction screens with stable URLs.

- **Full-script reruns and `session_state`** make multi-field forms, dependent
  selects and approval flows fragile. A page reload is not a state model.
- **Routing is not a first-class guard.** Streamlit multipage apps do not give
  each record a real URL with server-side permission checks; the API remains the
  authority, but the UI would still need to reconstruct route-level gating.
- **Layout control is limited.** The editorial layout (264px rail, split detail
  grids, aligned ledger tables, 1px rules) depends on DOM and CSS control that
  Streamlit only exposes through injected CSS, which breaks across versions.
- **Responsive tables and the comparison matrix** are central to the product.
  Streamlit's table widgets are not designed for a ranked TCO matrix with an
  excluded, visually de-ranked supplier.
- **Accessibility is not auditable at the component level.** Focus order,
  `aria-current`, labelled inputs and reduced-motion fallbacks are easier to
  guarantee in React than through generated widget DOM.
- **The design brief explicitly rejects a generic Streamlit dashboard look.**
  Recreating the current visual language inside Streamlit would be a fight
  against the framework, not a use of it.

## Planning estimate

For one senior full-stack engineer already familiar with the API, a faithful
Streamlit rebuild — not a reduced demo — is roughly **5–7 weeks**:

| Work | Estimate |
| --- | --- |
| Auth, session, role-aware shell and navigation | 3–4 days |
| Dashboard, working set and pipeline | 2–3 days |
| Six list screens with filters and empty states | 4–5 days |
| Request, RFQ, comparison, PO, invoice, supplier detail screens | 8–10 days |
| Request, invoice and supplier creation/edit flows | 5–7 days |
| Submit/approve/receive/match/post interactions and conflict handling | 3–4 days |
| Design tokens, typography and responsive CSS inside Streamlit | 4–5 days |
| Accessibility and responsive verification | 3–4 days |
| End-to-end test rewrite | 3–4 days |

That estimate buys a second UI with the same backend, a second set of UI bugs,
and no reuse of the verified Next.js work. It does not reduce backend
maintenance.

## Decision

Keep the Next.js frontend. Continue the redesign in the existing stack using the
Hallmark **Rail-Ledger** direction and the shared token layer.

A read-only Streamlit sidecar is **implemented** at
`apps/dashboard/app.py` for operations oversight. It reads the same API,
respects the same permissions, links record rows back to the workflow, and
never writes. Run it with:

```bash
../.venv/bin/streamlit run apps/dashboard/app.py --server.port 8501
```

## Consequences

- The verified UI, routing and end-to-end journey are preserved.
- One UI stack and one set of interaction tests remain.
- Python-only teams can still consume the API, but they should not expect
  Streamlit to reproduce this product surface.

## If a Python UI is a hard requirement

- **Delivered:** the read-only Streamlit sidecar is at
  `apps/dashboard/app.py`. It covers the live overview, record tables, ledger
  and audit trail without becoming a second transaction client.
- **If the whole UI must be Python:** choose a server-rendered framework with
  real routing and templates (Django + HTMX, or FastAPI + Jinja) rather than
  Streamlit. That is still a rebuild, but it can meet the interaction and
  accessibility bar.

A Streamlit rewrite would be a deliberate product reset, not a migration.
