# ProcuraOS

Procurement intelligence for the full record: request, source, compare, approve,
order, receive, reconcile. Humans decide; the ledger remembers.

ProcuraOS is a modular monolith: a FastAPI + SQLAlchemy backend, a Next.js 14
workflow frontend, and a read-only Streamlit operations dashboard. Money is
stored as exact decimals, approvals are version-bound, and posting is
idempotent.

## Repository layout

```
backend/procuraos/       FastAPI app, domain modules, models, migrations support
backend/migrations/      Alembic migrations
apps/web/                Next.js App Router workflow UI
apps/dashboard/          Read-only Streamlit dashboard
tests/                   Unit and integration tests
scripts/seed_demo.py     Deterministic demo organisation
docs/                    Decisions, features, reuse register, audit
```

## Run locally

Requires Python 3.11+, Node.js 18+, and either SQLite (default, dev only) or
PostgreSQL.

```bash
python -m venv .venv
source .venv/bin/activate
pip install -e ".[dev,dashboard,pdf,excel]"

# Schema + demo data. For SQLite, seed_demo creates the schema.
python scripts/seed_demo.py

# API
uvicorn procuraos.main:app --port 8000

# Workflow UI
cd apps/web
npm install
npm run dev
```

The workflow runs at <http://localhost:3000>. The read-only dashboard runs
separately:

```bash
streamlit run apps/dashboard/app.py --server.port 8501
```

For PostgreSQL, set `PROCURAOS_DATABASE_URL`, run
`alembic upgrade head`, then seed the demo. `PROCURAOS_ENVIRONMENT=prod`
refuses the development JWT secret and SQLite.

## Demo accounts

All demo accounts use `DemoPass123!`:

| Email | Role |
| --- | --- |
| `buyer@demo.procuraos.dev` | Procurement officer |
| `requester@demo.procuraos.dev` | Requester |
| `approver@demo.procuraos.dev` | Approver |
| `receiver@demo.procuraos.dev` | Receiving officer |
| `finance@demo.procuraos.dev` | Finance reviewer |
| `auditor@demo.procuraos.dev` | Auditor |
| `admin@demo.procuraos.dev` | Organisation administrator |

## Tests

```bash
pytest
PROCURAOS_TEST_DATABASE_URL="postgresql+psycopg://user:pass@localhost/procuraos_test" pytest

cd apps/web
npm run typecheck
npm run build
```

The current test suite has 98 backend tests, 85% statement coverage, and runs on
both SQLite and PostgreSQL. The Postgres test database is dropped and recreated
for every test; never point it at data you want to keep.

## Status

This is a demo/reference implementation, not a production deployment. The audit in
`docs/audit/2026-12-03-repo-audit.md` lists the remaining blockers: the Next.js
version needs a major security upgrade, authentication needs rate limiting and
server-side revocation, document access needs a parent-object policy, and the
deployment needs security headers and CI.

See [docs/features.md](docs/features.md) for the delivered features and the next
candidates.
