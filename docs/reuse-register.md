# Reuse register

Source-level audit of the repositories considered for ProcuraOS. Written
before any code was copied. **No module is copied wholesale**; each entry states
the treatment.

Audit date: 2026-12-02. All commits are the shallow-clone HEAD of `main`.

## Core sources

### 1. Suproc Local Agentic Search System

| Field | Value |
|---|---|
| Repository | `shamiquekhan/Suproc-Local-Agentic-Search-System` |
| Commit | `e251ec6100b6839e0e8554898d3ba6490d0d9825` |
| Licence | MIT (repo has no `LICENSE` file; `README.md` declares MIT) — **verify with owner** |
| Python | 3.10+ (uses `X | None` syntax, `from __future__`) |
| LOC | 2,627 across `agent/`, `cli.py`, `dashboard.py` |

**Verified capability.** Nine-node agent loop (`agent/loop.py`), LLM-backed
requirement parser with a deterministic regex fallback (`agent/parser.py`),
five-dimension scoring with per-dimension evidence (`agent/tools.py::calculate_match_score`),
deterministic hard-constraint filtering (`agent/tools.py::filter_by_constraints`),
a nine-check validator (`agent/validator.py`), prompt-injection scrubbing on free
text (`_sanitise_text`, `_sanitise_input`), and a mandatory
`approval_status="AWAITING_APPROVAL"` terminal state (`FinalResponse`).

**Persistence.** Direct `sqlite3` with raw SQL, schema implied by the seed script
(`scripts/seed_database.py`). Domain entities: `entities`, `professionals`,
`interactions`.

**Reuse decision — adapted, not copied.**

| Source | Treatment | Target |
|---|---|---|
| `filter_by_constraints` semantics | **Reimplemented** against canonical ORM models. The rule "a hard-constraint failure is a filter, never a score deduction" is the valuable part. | `modules/sourcing/eligibility.py` |
| `calculate_match_score` | **Reimplemented**. Source scoring has two real defects: it caps `constraint_compliance` at 25 and then *deducts* for the same failures already filtered out, so it double-counts; and `rating/review_count` uses synthetic demo data. | `modules/comparison/scoring.py` (score applies only to *eligible* quotes) |
| `validate_recommendations` checks | **Ported as rules.** `not_found`, `duplicate`, `unknown_capacity`, `unknown_delivery` are kept because "unknown is a failure, not a pass" is correct. | `modules/sourcing/eligibility.py` |
| `_sanitise_text` / `_sanitise_input` | **Kept as defence-in-depth**, but *demoted*: redaction of `"ignore previous"` is not a security boundary. Real boundary is that document text never reaches a tool-permission path. | `core/sanitize.py` |
| `ParsedRequirement` schema | **Adapted** into `RequirementDraft` without `entity_type` (procurement buys goods/services, not "professionals"). | `modules/requisitions/schemas.py` |
| `AWAITING_APPROVAL` | **Kept as product principle**, expressed as a real state machine. | `modules/core state machines` |

**Not reused.** `cli.py`, `dashboard.py` (Streamlit), `faker`-seeded demo data,
Ollama coupling (`MODEL = "qwen3:4b"` hardcoded in `parser.py`), the
`opportunity`/`professional` entity types, and the 100-point additive score
(§9.2 of the guide requires configurable weights evaluated only over eligible
offers).

### 2. Quote Comparison Agent

| Field | Value |
|---|---|
| Repository | `shamiquekhan/Quote-Comparison-Agent` |
| Commit | `51ed8d4318158539249ca89ddc6c24607bc74877` |
| Licence | MIT (`LICENSE`, © 2026 Shamique Khan) |
| Python | 3.10+ |
| LOC | 2,025 across `src/quote_agent/`, `app/main.py` |

**Verified capability.** Parser fallback chain `docling → pymupdf4llm → PyMuPDF →
raw` (`ingestion_agent.py`), Excel/CSV via pandas→markdown, LLM extraction with a
demo-mode fallback (`extraction_agent.py`), unit/payment-term normalization
(`normalization_agent.py`), and TCO + weighted recommendation
(`comparison_agent.py`).

**Defects found (these are why it is adapted, not imported).**

1. `models/quote.py` uses `float` for every monetary field. Unacceptable for
   ledger-bound arithmetic.
2. `calculate_tco` divides `quote.freight_cost` by line count — an arbitrary
   allocation that silently misprices freight.
3. `calculate_tco` applies `tax_rate` to the line *and* includes tax in
   financing base, and the early-pay discount subtracts from TCO. Mixing
   recoverable tax into economic cost is exactly what §9.1 warns against.
4. `compute_recommendation` min-max normalizes price across *all* quotes
   including ineligible ones, so one cheap non-compliant quote compresses the
   price scores of compliant ones.
5. `build_comparison_matrix` matches lines by `description[:30]` — fragile.
6. `normalize_quote` defaults a missing `delivery_days` to `14`. A missing value
   silently becomes a real one, violating "do not decide a missing value is
   zero".
7. `compute_recommendation` returns `{}` and `build_comparison_matrix` returns
   an empty DataFrame on no input instead of raising a domain error.

**Reuse decision — adapted.**

| Source | Treatment | Target |
|---|---|---|
| `UNIT_MAP`, `normalize_unit` | **Ported nearly verbatim** (it is a sound lookup table), widened with procurement UoMs. | `modules/quotations/normalization.py` |
| `parse_payment_terms` | **Ported**, regex semantics preserved, output is a typed model. | `modules/quotations/normalization.py` |
| Parser fallback chain | **Ported behind an interface** with size/page/ratio limits added (§10.3). No `tempfile` leftovers; no arbitrary URL fetch. | `integrations/extraction/parsers.py` |
| `delivery_score`, `payment_score` | **Ported**, but as pure functions taking `Decimal` and an explicit policy. | `modules/comparison/scoring.py` |
| TCO model | **Rewritten** as a line-item cost ledger with explicit inclusion flags and `Decimal` rounding. | `modules/comparison/tco.py` |
| Demo data, Streamlit app, Chroma RAG, exporters | **Not reused.** | — |

### 3. ClearLedger AI

| Field | Value |
|---|---|
| Repository | `shamiquekhan/ClearLedger-AI---Financial-Operations-Agent` |
| Commit | `e4684292b3392e625c5e0a4c8b0db94fcf66d653` |
| Licence | MIT (`LICENSE`, © 2026 Shamique Khan) |
| Python | 3.10+ |
| LOC | 3,087 across `src/`, `ui/` |

**Verified capability.** LangGraph pipeline
`extract → validate → categorize → detect_anomalies → {write_ledger |
queue_for_review}`; deterministic field and arithmetic validation; duplicate
detection (exact vendor+number, plus fuzzy vendor+total within ±3 days);
z-score outlier detection against approved history; bank-account-hash change
detection; approval queue with `pending/approved/rejected`.

**Defects found.**

1. `Invoice` and `LineItem` use `float`. Money must be `Decimal`.
2. `validation.py` mixes "missing field" and "subtotal mismatch" into one
   `missing_fields` list, so a mismatch is reported as a missing value.
3. Arithmetic tolerance is a hardcoded `< 0.05` — not per-currency, not configurable.
4. `check_round_number` flags `total % 100 == 0`, so `$0` and any cent-precise
   total ≥ 100 with zero cents is flagged. It is a weak signal presented at
   `severity="low"` but with `confidence=0.60` — enough to be noisy.
5. `check_outlier` requires ≥3 prior approved invoices and `stdev > 0`; with a
   single repeated amount it silently never fires. Fine, but must be documented
   as "insufficient history" rather than "no anomaly".
6. `check_vendor_bank` treats a `None` stored hash as "no previous record" and
   does **not** flag the first-ever bank detail — the highest-risk moment.
7. `ledger.run` writes with `status='approved'` and has no idempotency key; a
   retried node double-posts.
8. `graph.py` routes to `write_ledger` based on anomaly severity, meaning an
   invoice with *no* human approval can reach the ledger if validation and
   anomaly checks are clean. This is the single most dangerous behaviour in the
   three repos.

**Reuse decision — adapted.**

| Source | Treatment | Target |
|---|---|---|
| Validation check list | **Ported as structured exceptions** (one object per failure with `expected`, `actual`, `tolerance`, `source`). Arithmetic rewritten in `Decimal`. | `modules/invoices/validation.py` |
| Duplicate detection (exact + fuzzy) | **Ported**, backed by a DB uniqueness constraint on `(organization_id, supplier_id, normalized_invoice_number)` plus a content-hash check. | `modules/invoices/matching.py` |
| Outlier z-score | **Ported** with an explicit `insufficient_history` outcome instead of silent pass. | `modules/invoices/anomaly.py` |
| Bank-change detection | **Extended**: first-seen bank detail is flagged when a supplier already has a bank record on file; changes always require review. | `modules/suppliers/bank.py` |
| LangGraph shape | **Kept as an explicit state machine**, not a graph library. Fewer moving parts; the branching is small. | `modules/invoices/pipeline.py` |
| `write_ledger` | **Replaced.** Posting requires an `Approval` row bound to an object version, and is idempotent on `(invoice_id, posting_reference)`. | `modules/ledger/service.py` |
| Streamlit UI, RAG chat, Gemini/Groq extraction | **Not reused.** | — |

## Pattern sources (no code copied)

| Repository | What was borrowed | What was not |
|---|---|---|
| `Lead-Gen-Qualification-Agent` (`7b438476`) | The evidence-first qualification *pattern*: visible rejected candidates, explicit `PARTIAL` outcome, independence of the verifier from the proposer. | Its Google-Places/SerpAPI lead application, its single-file `lqa_agent.py` structure, and its verifier-reuses-proposer-list shortcut (README documents this limitation itself). |
| `PriceLumi` (collaborator-owned) | Design reference only: backend-only checkout boundary, quote freshness, explicit approval gate. | All code. Not MIT-verified for our use, different domain (electronics retail), not an owned repo. **Owner permission required before any reuse.** |
| `ai-agent-skills` (`e625dfc8`) | Used at development time for security/runbook review. | Not a runtime dependency. |

## Licence summary

| Repo | `LICENSE` file | Declared | Action |
|---|---|---|---|
| Suproc | **absent** | README says MIT | Add a `LICENSE` to that repo, or record written owner consent before porting. Owner is the same person, so this is a formality but must be recorded. |
| Quote Comparison Agent | MIT | MIT | Attribution preserved in `NOTICE`. |
| ClearLedger AI | MIT | MIT | Attribution preserved in `NOTICE`. |
| Lead-Gen-Qualification-Agent | **absent** | none found | Pattern only, no code. No licence obligation. |
| ai-agent-skills | MIT | MIT | Dev tooling only. |
| PriceLumi | unknown | unknown | **No reuse of any kind** until verified. |

Third-party obligations carried into ProcuraOS by *ported* work: none. The
ported code is pure Python stdlib + `pydantic`, both already dependencies.
**PyMuPDF4LLM is AGPL-3.0** — it is an *optional* runtime parser and will not be
imported by default; see `integrations/extraction/parsers.py` for the guard.

## Baseline test status

Recorded in `docs/baseline-tests.md`. No source module was modified before the
baseline was captured.
