# ProcuraOS ops dashboard (Streamlit)

A read-only operational view of the same live data as the ProcuraOS workflow
app. It answers one question: what is waiting for a human, and what has already
been committed or posted.

It is deliberately **not** a second transaction client. Approvals, receipts,
matching and posting stay in the Next.js workflow, where the separation-of-
duties rules and version checks live. Every record link opens the workflow.

## Run it

From `procuraos/`, with the workflow API running on `:8000`:

```bash
../.venv/bin/pip install -r apps/dashboard/requirements.txt
../.venv/bin/streamlit run apps/dashboard/app.py --server.port 8501
```

Open <http://localhost:8501>. The demo seed accounts all use
`DemoPass123!`:

| Account | Role |
| --- | --- |
| `buyer@demo.procuraos.dev` | Procurement officer |
| `approver@demo.procuraos.dev` | Approver |
| `finance@demo.procuraos.dev` | Finance reviewer |
| `auditor@demo.procuraos.dev` | Auditor |

If the API or workflow runs somewhere else:

```bash
PROCURAOS_API_URL="http://localhost:8000/api/v1" \
PROCURAOS_APP_URL="http://localhost:3000" \
../.venv/bin/streamlit run apps/dashboard/app.py
```

## Streamlit Cloud

Set the main file path to `apps/dashboard/app.py`. Cloud installs the root
`requirements.txt`.

With no `PROCURAOS_API_URL` and no ProcuraOS API on `localhost:8000`, the app
starts the **real API in-process** with a disposable SQLite database and the
normal demo seed. The rail says **Bundled demo · read-only**; record links are
plain text unless an app URL is configured.

To use a deployed API, add Streamlit secrets:

```toml
PROCURAOS_API_URL = "https://api.example.com/api/v1"
PROCURAOS_APP_URL = "https://app.example.com"
```

A configured but unreachable API is reported as an error; the app does not
silently switch to demo data.

## What it shows

- **Overview** — live KPI strip, the five-stage pipeline, the oldest work waiting
  for a human, recent requests and open commitments by supplier.
- **Requests, RFQs, awards, purchase orders, invoices, suppliers** — filterable
  read-only tables with real status and evidence.
- **Ledger** (finance/auditor) — trial balance and journal entries, when
  postings exist.
- **Audit trail** (approver/auditor/admin) — the latest service-layer events.

Navigation is permission-aware. Entries the signed-in role cannot read are not
requested from the API; the dashboard does not render fake zeroes for them. If
an endpoint fails, the page says so instead of inventing data.

## Design

The dashboard reuses the Rail-Ledger palette and type system from
`apps/web/app/tokens.css`: charcoal rail, warm ivory paper, muted green for
decisions, serif display headings, flat ruled tables. The CSS lives in
`app.py` and starts with the Hallmark stamp. There is one dark navigation
surface, one primary action style, and no chart that is not backed by a real
query.

## Requirements

- Python 3.11+
- `streamlit>=1.40`
- `httpx>=0.27`
- A running ProcuraOS API with seeded data (`scripts/seed_demo.py`)
