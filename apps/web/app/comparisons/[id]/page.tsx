"use client";

import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useEffect, useMemo, useState } from "react";

import { api, formatDateTime, formatMoney, sentence } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import type {
  Award,
  ComparisonResult,
  ComparisonRun,
  PurchaseOrder,
} from "@/lib/types";
import {
  Breadcrumb,
  Empty,
  ErrorBox,
  Field,
  Loading,
  Money,
  PageHead,
  Panel,
  Stamp,
} from "@/components/ui";

const COST_ROWS: { key: string; label: string; memo?: boolean; deduct?: boolean }[] = [
  { key: "net_merchandise", label: "Net merchandise" },
  { key: "freight", label: "Freight" },
  { key: "insurance", label: "Insurance" },
  { key: "duties", label: "Duties" },
  { key: "handling", label: "Handling" },
  { key: "warranty", label: "Warranty" },
  { key: "non_recoverable_tax", label: "Non-recoverable tax" },
  { key: "recoverable_tax", label: "Recoverable tax (memo)", memo: true },
  { key: "early_payment_discount", label: "Early-payment discount", deduct: true },
  { key: "financing_benefit", label: "Financing benefit (deducted)", deduct: true },
  { key: "prepayment_cost", label: "Prepayment cost" },
  { key: "landed_cost", label: "Landed cost" },
  { key: "tco", label: "Total cost of ownership" },
];

const SCORE_ROWS: { key: string; label: string }[] = [
  { key: "tco", label: "Price / TCO" },
  { key: "delivery", label: "Delivery" },
  { key: "payment_terms", label: "Payment terms" },
  { key: "warranty", label: "Warranty" },
  { key: "coverage", label: "Line coverage" },
  { key: "evidence", label: "Evidence" },
];

export default function ComparisonWorkspacePage() {
  const params = useParams<{ id: string }>();
  const router = useRouter();
  const { can } = useAuth();
  const [run, setRun] = useState<ComparisonRun | null>(null);
  const [awards, setAwards] = useState<Award[]>([]);
  const [orders, setOrders] = useState<PurchaseOrder[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [supplierId, setSupplierId] = useState("");
  const [rationale, setRationale] = useState("");
  const [deviations, setDeviations] = useState("");
  const [decisionReason, setDecisionReason] = useState("");

  async function load() {
    try {
      const payload = await api<ComparisonRun>(`/comparisons/${params.id}`);
      setRun(payload);
      const [awardsPayload, ordersPayload] = await Promise.all([
        api<{ awards: Award[] }>(`/awards?rfq_id=${payload.rfq_id}`),
        api<{ purchase_orders: PurchaseOrder[] }>("/purchase-orders").catch(() => ({
          purchase_orders: [],
        })),
      ]);
      setAwards(awardsPayload.awards.filter((a) => a.comparison_run_id === payload.id));
      setOrders(ordersPayload.purchase_orders);
      const top = [...(payload.results ?? [])]
        .filter((result) => result.eligibility === "ELIGIBLE")
        .sort((a, b) => (a.rank ?? 99) - (b.rank ?? 99))[0];
      if (!supplierId && top) setSupplierId(top.supplier_id);
      setError(null);
    } catch (caught) {
      setError(caught);
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [params.id]);

  const results = useMemo(() => {
    return [...(run?.results ?? [])].sort((a, b) => {
      if (a.rank === null && b.rank === null) return (a.supplier_name ?? "").localeCompare(b.supplier_name ?? "");
      if (a.rank === null) return 1;
      if (b.rank === null) return -1;
      return a.rank - b.rank;
    });
  }, [run]);

  const eligible = results.filter((result) => result.eligibility === "ELIGIBLE");
  const excluded = results.filter((result) => result.eligibility !== "ELIGIBLE");
  const winner = [...eligible].sort((a, b) => (a.rank ?? 99) - (b.rank ?? 99))[0];
  const weights =
    (run?.policy_snapshot as { scoring?: { weights?: Record<string, string> } })?.scoring
      ?.weights ?? {};

  async function act(label: string, path: string, body?: unknown) {
    setBusy(label);
    setError(null);
    try {
      await api(path, { method: "POST", body });
      await load();
      return true;
    } catch (caught) {
      setError(caught);
      return false;
    } finally {
      setBusy(null);
    }
  }

  async function propose(event: React.FormEvent) {
    event.preventDefault();
    if (!run || !supplierId) return;
    setBusy("propose");
    setError(null);
    try {
      await api(`/comparisons/${run.id}/awards`, {
        method: "POST",
        body: {
          supplier_id: supplierId,
          rationale: rationale.trim(),
          deviations: deviations
            .split("\n")
            .map((row) => row.trim())
            .filter(Boolean),
        },
      });
      setRationale("");
      setDeviations("");
      await load();
    } catch (caught) {
      setError(caught);
    } finally {
      setBusy(null);
    }
  }

  async function createOrder(award: Award) {
    setBusy(`po-${award.id}`);
    setError(null);
    try {
      const po = await api<PurchaseOrder>("/purchase-orders", {
        method: "POST",
        body: { award_id: award.id },
      });
      router.push(`/purchase-orders/${po.id}`);
    } catch (caught) {
      setError(caught);
      setBusy(null);
    }
  }

  if (loading) return <Loading label="Recomputing the economic picture…" />;
  if (!run) {
    return (
      <>
        <ErrorBox message={error instanceof Error ? error.message : "Comparison not found."} />
        <Link className="btn btn-quiet" href="/rfqs">
          Back to RFQs
        </Link>
      </>
    );
  }

  return (
    <>
      <Breadcrumb
        items={[
          { label: "RFQs", href: "/rfqs" },
          { label: "RFQ", href: `/rfqs/${run.rfq_id}` },
          { label: "Comparison" },
        ]}
      />
      <PageHead
        eyebrow={`Comparison · run ${run.id.slice(0, 8)} · policy ${run.policy_version}`}
        title={
          winner ? (
            <>
              <em style={{ fontStyle: "italic", color: "var(--color-accent)" }}>
                {winner.supplier_name}
              </em>{" "}
              leads on total cost.
            </>
          ) : (
            "No eligible supplier to award."
          )
        }
        sub={`Evaluated ${results.length} quote${results.length === 1 ? "" : "s"} against policy ${run.policy_version}, frozen at ${formatDateTime(run.created_at)}. Eligibility is a filter; rank is economics.`}
        actions={
          <>
            <Stamp status={run.status} />
            <Link className="btn btn-quiet" href={`/rfqs/${run.rfq_id}`}>
              Source RFQ
            </Link>
          </>
        }
      />

      <ErrorBox message={error instanceof Error ? error.message : null} />

      <div className="scorestrip">
        {results.map((result) => (
          <article
            className={`score-card ${
              result.rank === 1
                ? "winner"
                : result.eligibility !== "ELIGIBLE"
                  ? "excluded"
                  : ""
            }`}
            key={result.id}
          >
            <div className="rank">
              {result.rank ? `Rank ${result.rank}` : result.eligibility === "INELIGIBLE" ? "Excluded" : "Unranked"}
            </div>
            <h2 className="name">{result.supplier_name}</h2>
            {result.eligibility === "ELIGIBLE" ? (
              <>
                <div className="scoreline">
                  <span className="score">{Number(result.weighted_score ?? 0).toFixed(0)}</span>
                  <span className="of">/ 100 weighted</span>
                </div>
                <div className="price">
                  TCO <Money value={result.tco} currency={result.currency} />
                </div>
              </>
            ) : (
              <>
                <Stamp status={result.eligibility} />
                <div className="strike">
                  {(result.exclusions[0]?.detail ?? "Not eligible for award.")}
                </div>
              </>
            )}
          </article>
        ))}
      </div>

      <section className="matrix-wrap">
        <table className="matrix">
          <thead>
            <tr>
              <th>Cost component</th>
              {results.map((result) => (
                <th key={result.id}>{result.supplier_name}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            <tr className="group-row">
              <td colSpan={results.length + 1}>
                Economic cost · all values in {results[0]?.currency ?? "quote currency"}
              </td>
            </tr>
            {COST_ROWS.map((row) => (
              <tr key={row.key}>
                <td>
                  {row.label}
                  {row.memo ? <span className="small faint"> · not in TCO</span> : null}
                </td>
                {results.map((result) => {
                  const value = result.cost_breakdown?.[row.key as keyof typeof result.cost_breakdown] as
                    | string
                    | null
                    | undefined;
                  return (
                    <td
                      key={result.id}
                      className={result.eligibility !== "ELIGIBLE" ? "ineligible" : undefined}
                    >
                      {value ? (
                        row.deduct ? (
                          <span className="amount">
                            −{formatMoney(value, result.currency)}
                          </span>
                        ) : (
                          <Money value={value} currency={result.currency} />
                        )
                      ) : (
                        <span className="faint">—</span>
                      )}
                    </td>
                  );
                })}
              </tr>
            ))}
            <tr className="total-row">
              <td>Rank</td>
              {results.map((result) => (
                <td key={result.id}>{result.rank ? `#${result.rank}` : "—"}</td>
              ))}
            </tr>

            <tr className="group-row">
              <td colSpan={results.length + 1}>
                Weighted score · components renormalised over available inputs
              </td>
            </tr>
            {SCORE_ROWS.map((row) => (
              <tr key={row.key}>
                <td>
                  {row.label}
                  {weights[row.key] ? (
                    <span className="small faint"> · weight {Number(weights[row.key])}</span>
                  ) : null}
                </td>
                {results.map((result) => {
                  const value = result.score_components?.[row.key];
                  const numeric = value === null || value === undefined ? null : Number(value);
                  return (
                    <td key={result.id}>
                      {numeric === null || Number.isNaN(numeric) ? (
                        <span className="faint">excluded</span>
                      ) : (
                        <div className="score-cell">
                          <span className="num">{numeric.toFixed(1)}</span>
                          <span className="bar">
                            <span style={{ width: `${Math.max(0, Math.min(100, numeric))}%` }} />
                          </span>
                        </div>
                      )}
                    </td>
                  );
                })}
              </tr>
            ))}
            <tr className="total-row">
              <td>Weighted total</td>
              {results.map((result) => (
                <td key={result.id}>
                  {result.weighted_score
                    ? `${Number(result.weighted_score).toFixed(2)} / 100`
                    : "—"}
                </td>
              ))}
            </tr>

            <tr className="group-row">
              <td colSpan={results.length + 1}>Completeness</td>
            </tr>
            <tr>
              <td>Request lines covered</td>
              {results.map((result) => (
                <td key={result.id}>
                  {result.completeness.covered_lines} / {result.completeness.total_lines}
                </td>
              ))}
            </tr>
            <tr>
              <td>Missing inputs</td>
              {results.map((result) => (
                <td key={result.id} className="small">
                  {result.completeness.missing_inputs.length > 0
                    ? result.completeness.missing_inputs.map((item) => (
                        <div key={item}>{sentence(item)}</div>
                      ))
                    : "None"}
                </td>
              ))}
            </tr>
          </tbody>
        </table>
      </section>

      <div className="detail-grid">
        <div className="stack">

          {excluded.length > 0 ? (
            <Panel title="Why suppliers were excluded">
              <div className="exclusion-list">
                {excluded.map((result) => (
                  <div key={result.id} className="exclusion">
                    <div className="exclusion-head">
                      <h3>{result.supplier_name}</h3>
                      <Stamp status={result.eligibility} />
                    </div>
                    {result.exclusions.length === 0 ? (
                      <p className="small muted">
                        The quote could not be evaluated at all (cost inputs
                        missing). It is not ranked.
                      </p>
                    ) : (
                      result.exclusions.map((exclusion, index) => (
                        <div className="reason" key={index}>
                          <b>{sentence(exclusion.requirement)}</b> ·{" "}
                          {exclusion.verdict.toLowerCase()} · {exclusion.detail}
                        </div>
                      ))
                    )}
                  </div>
                ))}
              </div>
              <p className="small faint" style={{ marginTop: 12 }}>
                Excluded suppliers stay in the record. Removing them would make
                the decision look easier than it was.
              </p>
            </Panel>
          ) : null}

          <Panel title="Award">
            {awards.length === 0 ? (
              !can("award:propose") ? (
                <p className="small muted">
                  You can read this comparison but not propose an award. A
                  procurement officer proposes; an approver decides.
                </p>
              ) : eligible.length === 0 ? (
                <Empty title="No eligible supplier">
                  No award can be proposed from this run. Reopen the RFQ, collect
                  compliant quotes and compare again.
                </Empty>
              ) : (
                <form onSubmit={propose} className="award-form">
                  <div className="award-panel">
                    <h3>Propose an award</h3>
                    <p>
                      The proposal is a named act, bound to this comparison run
                      and the winning quote version. A different person must
                      approve it.
                    </p>
                    <Field label="Supplier">
                      <select
                        className="input"
                        value={supplierId}
                        onChange={(event) => setSupplierId(event.target.value)}
                        required
                      >
                        {eligible.map((result) => (
                          <option key={result.supplier_id} value={result.supplier_id}>
                            {result.supplier_name}
                            {result.rank ? ` · rank ${result.rank}` : ""} · TCO{" "}
                            {formatMoney(result.tco, result.currency)}
                          </option>
                        ))}
                      </select>
                    </Field>
                    <Field label="Rationale" hint="Why this award is the right commercial decision.">
                      <textarea
                        className="input"
                        value={rationale}
                        onChange={(event) => setRationale(event.target.value)}
                        required
                        placeholder="Best TCO among eligible suppliers, shortest compliant lead time, and the only offer that covers every request line."
                      />
                    </Field>
                    <Field label="Deviations" hint="One per line. Anything the approver should know.">
                      <textarea
                        className="input"
                        value={deviations}
                        onChange={(event) => setDeviations(event.target.value)}
                        placeholder="Delivery is 2 days later than the requested date."
                      />
                    </Field>
                    <div className="actions-end">
                      <button
                        className="btn btn-primary"
                        type="submit"
                        disabled={busy !== null || !rationale.trim()}
                      >
                        {busy === "propose" ? "Recording proposal…" : "Propose award"}
                      </button>
                    </div>
                  </div>
                </form>
              )
            ) : (
              <div className="award-stack">
                {awards.map((award) => {
                  const po = orders.find((order) => order.award_decision_id === award.id);
                  return (
                    <article className="award-record" key={award.id}>
                      <div className="award-head">
                        <div>
                          <h3>{award.supplier_name}</h3>
                          <div className="small faint">
                            Proposed {formatDateTime(award.created_at)} · version {award.version}
                          </div>
                        </div>
                        <Stamp status={award.decision} />
                      </div>
                      <p className="award-rationale">{award.rationale}</p>
                      {award.deviations.length > 0 ? (
                        <ul className="plain-list">
                          {award.deviations.map((deviation, index) => (
                            <li key={index}>{deviation}</li>
                          ))}
                        </ul>
                      ) : null}

                      {award.decision === "PENDING" && can("award:decide") ? (
                        <div className="decision-box">
                          <Field label="Decision reason" hint="Recorded permanently.">
                            <textarea
                              className="input"
                              value={decisionReason}
                              onChange={(event) => setDecisionReason(event.target.value)}
                              placeholder="Independent review complete: price, lead time and warranty confirmed against the RFQ."
                            />
                          </Field>
                          <div className="btn-row" style={{ marginTop: 10 }}>
                            <button
                              className="btn btn-primary"
                              type="button"
                              disabled={busy !== null || !decisionReason.trim()}
                              onClick={() =>
                                act(`decide-${award.id}`, `/awards/${award.id}/decision`, {
                                  decision: "APPROVED",
                                  reason: decisionReason.trim(),
                                  expected_version: award.version,
                                })
                              }
                            >
                              {busy === `decide-${award.id}`
                                ? "Recording…"
                                : "Approve award"}
                            </button>
                            <button
                              className="btn btn-danger"
                              type="button"
                              disabled={busy !== null || !decisionReason.trim()}
                              onClick={() =>
                                act(`reject-${award.id}`, `/awards/${award.id}/decision`, {
                                  decision: "REJECTED",
                                  reason: decisionReason.trim(),
                                  expected_version: award.version,
                                })
                              }
                            >
                              Reject
                            </button>
                          </div>
                          <p className="small faint" style={{ marginTop: 8 }}>
                            Separation of duties applies: the person who proposed
                            this award cannot approve it. The API rejects it even
                            if the button is visible.
                          </p>
                        </div>
                      ) : null}

                      {award.decision === "PENDING" && !can("award:decide") ? (
                        <p className="small faint">
                          Waiting for an approver who is not the proposer.
                        </p>
                      ) : null}

                      {award.decision === "APPROVED" ? (
                        <div className="decision-box approved">
                          <p className="small">
                            <b>Approved</b> {formatDateTime(award.decided_at)}.{" "}
                            {award.decision_reason}
                          </p>
                          {po ? (
                            <Link className="btn btn-sm" href={`/purchase-orders/${po.id}`}>
                              Open purchase order {po.po_number}
                            </Link>
                          ) : can("po:create") ? (
                            <button
                              className="btn btn-sm btn-primary"
                              type="button"
                              disabled={busy !== null}
                              onClick={() => createOrder(award)}
                            >
                              {busy === `po-${award.id}`
                                ? "Creating order…"
                                : "Create purchase order"}
                            </button>
                          ) : (
                            <p className="small faint">
                              An approved award is ready for a procurement officer
                              to raise the purchase order.
                            </p>
                          )}
                        </div>
                      ) : null}

                      {award.decision === "REJECTED" ? (
                        <p className="small muted">
                          Rejected: {award.decision_reason}
                        </p>
                      ) : null}
                    </article>
                  );
                })}
              </div>
            )}
          </Panel>
        </div>

        <aside className="stack">
          <section className="side-note">
            <h3>Policy at evaluation</h3>
            <p>
              The comparison froze its policy and quote versions. Recomputing
              later cannot silently change this decision.
            </p>
            <dl className="kv">
              <dt>Policy</dt>
              <dd className="mono">{run.policy_version}</dd>
              <dt>Scoring weights</dt>
              <dd>
                {Object.keys(weights).length === 0
                  ? "—"
                  : Object.entries(weights).map(([key, value]) => (
                      <div key={key} className="small">
                        {sentence(key)} · {value}
                      </div>
                    ))}
              </dd>
              <dt>Quote versions</dt>
              <dd className="small">
                {(run.quote_version_snapshot as { version?: number }[] | undefined)
                  ?.map((row) => `v${row.version}`)
                  .join(", ") || "—"}
              </dd>
            </dl>
          </section>

          <section className="side-note">
            <h3>Read the result correctly</h3>
            <p>
              TCO is what the company pays over time, not the number on the
              first page of the quote. Recoverable tax is shown as a memo and
              excluded from economic cost. Deferred payment reduces TCO because
              the company keeps the cash longer; prepayment adds a financing
              cost.
            </p>
            <p className="small faint">
              A missing input is named, not filled with a default. It can make a
              result incomplete or lower its evidence score — never silently
              better.
            </p>
          </section>
        </aside>
      </div>
    </>
  );
}
