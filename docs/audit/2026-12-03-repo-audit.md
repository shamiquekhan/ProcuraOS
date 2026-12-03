# Repository audit — 2026-12-03

**Scope:** the local `procuraos/` tree (backend, Next.js UI, Streamlit dashboard,
migrations, tests, scripts, docs). No git history existed at audit time. This was
a source/configuration/runtime review, not a penetration test or a third-party
infrastructure review.

**Verdict:** the domain model, state machines, tenant scoping, money handling and
ledger semantics are strong. The project is not yet safe to expose as a
production service: a vulnerable Next.js major version, incomplete auth
hardening, over-broad document access, destructive test tooling and missing
deployment controls are the blockers.

## Snapshot

- 140 source files; 92 Python, 29 TypeScript/TSX.
- 98 backend tests across 8 test files; **85% statement coverage** (4,085
  statements, 598 missed).
- Next.js 14 App Router; one 2,144-line global stylesheet; 21 routes.
- Streamlit dashboard: 2,854-line single file.
- One Alembic migration; migration chain creates a schema identical to the ORM.
- 50 API operations; OpenAPI docs are enabled by default.

## What is working well

- **Data integrity.** Exact `Decimal` money columns, optimistic `version`
  checks, separation-of-duties checks, a state-machine gate on every transition,
  duplicate-invoice normalisation and an idempotent posting path.
- **Tenant scoping.** Every domain read/write goes through organisation-scoped
  queries; an integration test proves another organisation receives 404/empty
  results.
- **Audit trail.** Every business mutation emits an audit event from the service
  layer, not the UI. Tokens and approvals are version-bound.
- **Search and CSV safety.** Search is permission-filtered per domain. CSV export
  quotes cells and blocks spreadsheet formula injection.
- **Configuration.** Production refuses the placeholder JWT secret and SQLite;
  passwords use PBKDF2-SHA256 at 260,000 rounds; JWT verification pins HS256.
- **UI craft.** The Next UI is TypeScript-strict, builds cleanly, uses a single
  token system, has visible focus states, passes the manual contrast checks
  (AA), and has no horizontal page overflow at 390/768/1024/1280.
- **Documentation.** `docs/reuse-register.md` is unusually honest about source
  provenance; `docs/features.md` records what is and is not implemented.

## Findings

### P0 — production blocker

**A1. Next.js critical advisories.**
`npm audit` reports 2 vulnerable packages: **Next.js 14.2.35 (critical)** and
**PostCSS (high)**. The advisory set includes RCE, request smuggling, cache
poisoning and DoS issues. The only listed fix is a breaking upgrade to
`next@16.5.0`. The app uses App Router dynamic pages and a browser-side API
client, so this is not safely dismissible. Mitigations short of an upgrade are
partial; the upgrade needs a dedicated migration branch (React 19, async
request APIs, lint/build changes) and a full regression run.

### P1 — must fix before external deployment

**A2. Access tokens in `localStorage`, no revocation.**
The bearer token is stored in `localStorage` and survives reload; logout only
clears the browser. The backend has a `RefreshSession` model, but nothing issues,
rotates or revokes a session. With no CSP (A4), any successful XSS becomes an
8-hour token theft. Recommendation: move the session behind an HttpOnly,
SameSite cookie/BFF or short-lived access token + rotating refresh token; wire
`RefreshSession` to logout and admin revocation; shorten the TTL.

**A3. No rate limiting or auth audit.**
`/auth/login`, `/auth/register` (when enabled) and `/search` have no throttling,
lockout or backoff. Login attempts are not audit events. Recommendation: per-IP
and per-account rate limits, exponential backoff, login success/failure audit
events, and alerting.

**A4. Security headers and CSP absent.**
The Next.js response carries no CSP, HSTS, `X-Content-Type-Options`,
`Referrer-Policy` or `X-Frame-Options`; it exposes `X-Powered-By: Next.js`.
`next.config.js` only sets `reactStrictMode`. Add a `headers()` policy,
`poweredByHeader: false`, and an API middleware for the same headers.

**A5. Document authorization is not tied to the parent record.**
Both document endpoints require only `RFQ_READ`. Any role with RFQ read can fetch
any document in the organisation if it knows the UUID, including invoice or
purchase-order documents; a receiving officer without RFQ read cannot fetch a
delivery note they may need. Recommendation: authorise by document kind and its
parent (RFQ/PO/invoice) and apply the parent's read permission.

**A6. Upload handling needs a real file boundary.**
Documents are stored with `scan_status=UNSCANNED`; there is no malware/AV scan.
Supported types are CSV/TSV/TXT/XLSX/PDF, but a malicious PDF is still served
back as an attachment. `original_filename` is written to a
`Content-Disposition` header without stripping quotes/CRLF. `max_pdf_pages` is
configured but the extractor hardcodes `200`. Recommendation: sanitise the
download filename, enforce the configured page cap, add an AV/quarantine step or
disable download until scanned, and add `Content-Security-Policy: sandbox`/safe
attachment handling.

**A7. Postgres test runner can wipe a non-test database.**
`tests/integration/conftest.py` drops and recreates every table in
`PROCURAOS_TEST_DATABASE_URL`. The docstring warns, but there is no technical
guard. A developer can point it at a live database by mistake (this happened
during this audit, requiring a reseed). Recommendation: require the database
name to end in `_test` or an explicit
`PROCURAOS_ALLOW_DESTRUCTIVE_TESTS=1`, and refuse otherwise.

**A8. No CI or committed frontend tests.**
The 98 backend tests are good, but there is no CI workflow, no ESLint
configuration, no frontend unit/E2E tests in the repository and no automated
accessibility check. The Playwright journeys used during development lived
outside the repo. Recommendation: CI for pytest (SQLite + Postgres), typecheck,
build, npm audit, ruff, and a small Playwright suite for login → request →
invoice.

### P2 — significant

**A9. Python dependency advisories.**
`pip-audit` reports `python-jose 3.5.0` (CVE-2026-85394) and `ecdsa 0.19.2`
(CVE-2024-23342), with no fix versions listed. The JWT decoder explicitly pins
`algorithms=["HS256"]`, which mitigates the specific python-jose key-confusion
description, and HS256 does not use the vulnerable ECDSA signing path. Still,
replace `python-jose` with `PyJWT` (or an OIDC provider) and remove `ecdsa` from
the production dependency set.

**A10. No pagination; dashboard over-fetching.**
Every list endpoint returns the full organisation collection. The shell fetches
requests, awards, purchase orders and invoices on every route change to compute
badges; global search scans each full list in Python and caps suppliers at 200.
At demo size this is fine; at a few thousand records it becomes latency and
memory pressure. Add cursor pagination, scoped count endpoints, and a dedicated
search index/query.

**A11. Synchronous document extraction.**
PDF/XLSX extraction runs inside the upload request. There is no worker/queue,
despite a `workers/` package. Large files block the request worker and the
configured PDF-page limit is not honoured. Move extraction to a background job
with status (`UNSCANNED → SCANNING → READY/QUARANTINED`) and a bounded worker.

**A12. Repository hygiene.**
At audit time there was no `.gitignore`, no root `README`, no `LICENSE`, no CI
and no `pyproject` packaging configuration. Python dependencies are range-pinned
(`>=`) with no lock file; the Node lockfile is present. Empty packages
(`approvals/`, `organizations/`, `receiving/`, `workers/`) and the unused
`RefreshSession` model add dead surface. `docs/threat-model.md` is referenced by
`core/sanitize.py` but does not exist. Recommendation: commit the new
`.gitignore`/README, choose and add a licence, add a Python lockfile, remove or
finish dead modules, and write the missing threat model.

**A13. Authentication UX gaps.**
`auth.tsx` sends unauthenticated users to `/login?next=…`, but the login page
always redirects to `/`, so deep links are lost. Page metadata is a single
static title for every route; tables have no captions. These are not security
issues, but they matter for a production app.

**A14. Static-analysis debt.**
`ruff check backend` reports 253 findings: 120 are the FastAPI `Depends(...)`
default-argument false positive (add a B008 per-file ignore), and the remainder
are 86 long lines, 22 unsorted imports, 17 unused imports, 3 ambiguous names, 2
loop-variable closures and 1 unused variable. `bandit` finds no medium/high
issues. A frontend lint config is absent.

### P3 — cleanup

- `invoices/service.py` assigns `outcome` and never uses it.
- `ledger/service.py` uses ambiguous variable `l`.
- `integrations/extraction.py` closes over the loop variable `row` (currently
  safe because `cell` is called immediately, but fragile).
- `suppliers/`, `quotations/` and invoice anomaly/service modules have the
  lowest coverage (37–71%).
- The Streamlit app is a 2,854-line single file; split it by page/view.
- No `robots.txt`, sitemap or per-route OpenGraph metadata.

## Verification performed

| Check | Result |
| --- | --- |
| `pytest` (SQLite) | 98 passed |
| `pytest` with Postgres test URL | 98 passed |
| Coverage | 85% statements |
| `npm run build` | passed |
| `tsc --noEmit` | passed |
| `pip check` | no broken requirements |
| `alembic upgrade head` + `alembic check` on clean Postgres | passed; no schema drift |
| `bandit -r backend` | 0 high, 0 medium, 3 low |
| `pip-audit` | 3 advisories in 2 packages (see A9) |
| `npm audit` | 2 vulnerable packages: Next critical, PostCSS high |
| Manual accessible-name scan | no unlabeled buttons/links/inputs on key pages |
| Runtime | workflow, API and Streamlit all returned 200 |

`alembic check` against the demo database says "not up to date" because the demo
seed uses `Base.metadata.create_all` instead of Alembic. That is a demo-path
difference, not schema drift: a clean `alembic upgrade head` produces the ORM
schema exactly.

## Changes made while auditing

These are narrow, safe fixes made during the audit, not feature work:

- Removed Python-3.12-only f-string syntax from `apps/dashboard/app.py`; the
  project declares Python 3.11+, and the Streamlit app now parses under 3.11.
- Disabled Streamlit usage telemetry in `apps/dashboard/.streamlit/config.toml`,
  removing an offline console error.
- Added `[build-system]` and setuptools package discovery, so
  `pip install -e .` works.
- Added `.gitignore` and a root `README.md`.

## Recommended order

1. **Upgrade Next.js** on a branch and rerun build/typecheck/Playwright; do not
   ship 14.2.35.
2. **Harden auth**: rate limits, login audit, server-side revocation, HttpOnly
   session or short-lived token + refresh, CSP/security headers.
3. **Fix document access and upload handling**: parent-object ACL, AV/quarantine,
   filename sanitisation, configured page cap.
4. **Guard destructive tests** and add CI (SQLite + Postgres, typecheck, build,
   audit, minimal E2E).
5. **Add pagination/search indexing** and move extraction to a worker.
6. **Remove dead code**, add a Python lockfile, choose a licence, write the
   threat model and split the Streamlit file.

## Residual risk statement

The workflow semantics and financial controls are stronger than the deployment
and identity perimeter. Until A1–A7 are addressed, treat the app as a
development/demo environment, not a multi-tenant production service.
