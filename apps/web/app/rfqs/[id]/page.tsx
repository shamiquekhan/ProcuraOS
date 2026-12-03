"use client";

import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useEffect, useMemo, useState } from "react";

import { api, formatDate, formatDateTime, formatMoney, formatQuantity, sentence } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import type {
  Award,
  ComparisonRun,
  PurchaseRequest,
  Quote,
  RFQ,
} from "@/lib/types";
import {
  Breadcrumb,
  DataRow,
  Empty,
  ErrorBox,
  Field,
  Loading,
  Money,
  PageHead,
  Panel,
  Stamp,
} from "@/components/ui";

function quoteTotal(quote: Quote): number {
  const lines = quote.lines.reduce((sum, line) => sum + Number(line.line_total), 0);
  const costs = quote.costs
    .filter((cost) => !cost.is_recoverable)
    .reduce((sum, cost) => sum + Number(cost.amount), 0);
  return lines + costs;
}

export default function RfqDetailPage() {
  const params = useParams<{ id: string }>();
  const router = useRouter();
  const { can } = useAuth();
  const [rfq, setRfq] = useState<RFQ | null>(null);
  const [request, setRequest] = useState<PurchaseRequest | null>(null);
  const [quotes, setQuotes] = useState<Quote[]>([]);
  const [runs, setRuns] = useState<ComparisonRun[]>([]);
  const [awards, setAwards] = useState<Award[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [supplierId, setSupplierId] = useState("");
  const [prices, setPrices] = useState<Record<string, string>>({});
  const [taxPercent, setTaxPercent] = useState("10");
  const [form, setForm] = useState({
    quote_number: "",
    payment_terms: "Net 30",
    incoterm: "DAP",
    delivery_days: "7",
    warranty_months: "24",
    freight: "0",
    valid_until: "",
  });
  const [reviewNotes, setReviewNotes] = useState("");

  async function load() {
    try {
      const payload = await api<RFQ>(`/rfqs/${params.id}`);
      setRfq(payload);
      const [quotesPayload, runsPayload, awardsPayload, requestPayload] =
        await Promise.all([
          api<{ quotes: Quote[] }>(`/rfqs/${params.id}/quotes`),
          api<{ comparisons: ComparisonRun[] }>(`/rfqs/${params.id}/comparisons`),
          api<{ awards: Award[] }>(`/awards?rfq_id=${params.id}`),
          api<PurchaseRequest>(`/requests/${payload.request_id}`).catch(() => null),
        ]);
      setQuotes(quotesPayload.quotes);
      setRuns(runsPayload.comparisons);
      setAwards(awardsPayload.awards);
      setRequest(requestPayload);
      if (!supplierId && payload.invitations.length > 0) {
        setSupplierId(payload.invitations[0].supplier_id);
      }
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

  const latestQuotes = useMemo(() => {
    const latest = new Map<string, Quote>();
    for (const quote of quotes) {
      const current = latest.get(quote.supplier_id);
      if (!current || quote.version > current.version) latest.set(quote.supplier_id, quote);
    }
    return Array.from(latest.values());
  }, [quotes]);

  const validated = quotes.filter((quote) => quote.status === "VALIDATED");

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

  async function registerQuote(event: React.FormEvent) {
    event.preventDefault();
    if (!rfq || !request) return;
    setBusy("quote");
    setError(null);
    try {
      const lines = request.lines.map((line) => ({
        description: line.description,
        quantity: line.quantity,
        unit: line.unit,
        unit_price: prices[line.id] ?? "0",
        request_line_id: line.id,
        tax_percent: taxPercent || null,
        lead_time_days: form.delivery_days ? Number(form.delivery_days) : null,
        meets_specification: true,
      }));

      if (lines.some((line) => line.unit_price === "" || Number(line.unit_price) < 0)) {
        throw new Error("Enter a unit price for every line.");
      }

      const costs =
        Number(form.freight) > 0
          ? [
              {
                cost_type: "FREIGHT",
                amount: form.freight,
                is_recoverable: false,
              },
            ]
          : [];

      await api(`/rfqs/${rfq.id}/quotes`, {
        method: "POST",
        body: {
          supplier_id: supplierId,
          currency: rfq.currency,
          quote_number: form.quote_number.trim() || null,
          quote_date: new Date().toISOString().slice(0, 10),
          valid_until: form.valid_until || null,
          payment_terms: form.payment_terms.trim() || null,
          incoterm: form.incoterm.trim() || null,
          delivery_days: form.delivery_days ? Number(form.delivery_days) : null,
          warranty_months: form.warranty_months ? Number(form.warranty_months) : null,
          lines,
          costs,
          extraction_confidence: 1,
        },
      });
      setPrices({});
      setForm((current) => ({
        ...current,
        quote_number: "",
        freight: "0",
      }));
      await load();
    } catch (caught) {
      setError(caught);
    } finally {
      setBusy(null);
    }
  }

  async function runComparison() {
    if (!rfq) return;
    setBusy("compare");
    setError(null);
    try {
      const run = await api<ComparisonRun>(`/rfqs/${rfq.id}/comparisons`, {
        method: "POST",
        body: {},
      });
      router.push(`/comparisons/${run.id}`);
    } catch (caught) {
      setError(caught);
      setBusy(null);
    }
  }

  if (loading) return <Loading label="Opening the RFQ…" />;
  if (!rfq) {
    return (
      <>
        <ErrorBox message={error instanceof Error ? error.message : "RFQ not found."} />
        <Link className="btn btn-quiet" href="/rfqs">
          Back to RFQs
        </Link>
      </>
    );
  }

  const canQuote = can("quote:upload");
  const canReview = can("quote:review");
  const canCompare = can("comparison:run");
  const open = ["OPEN", "CLOSED", "EVALUATION"].includes(rfq.status);
  const lines = request?.lines ?? [];

  return (
    <>
      <Breadcrumb
        items={[
          { label: "RFQs", href: "/rfqs" },
          { label: rfq.rfq_number },
        ]}
      />
      <PageHead
        eyebrow={`${rfq.rfq_number} · ${rfq.currency}`}
        title={rfq.specification_snapshot?.title ?? "Request for quotation"}
        sub={`Quotes due ${formatDateTime(rfq.response_deadline)} · ${rfq.invitations.length} suppliers invited`}
        actions={
          <>
            <Stamp status={rfq.status} />
            {rfq.status === "DRAFT" && can("rfq:create") ? (
              <button
                className="btn btn-primary"
                type="button"
                disabled={busy !== null}
                onClick={() => act("open", `/rfqs/${rfq.id}/open`)}
              >
                {busy === "open" ? "Opening…" : "Open for quotes"}
              </button>
            ) : null}
            {rfq.status === "OPEN" && can("rfq:create") ? (
              <button
                className="btn"
                type="button"
                disabled={busy !== null}
                onClick={() => act("close", `/rfqs/${rfq.id}/close`)}
              >
                {busy === "close" ? "Closing…" : "Close quotes"}
              </button>
            ) : null}
            {open && canCompare && validated.length > 0 ? (
              <button
                className="btn btn-primary"
                type="button"
                disabled={busy !== null}
                onClick={runComparison}
              >
                {busy === "compare" ? "Comparing…" : "Run comparison"}
              </button>
            ) : null}
          </>
        }
      />

      <ErrorBox message={error instanceof Error ? error.message : null} />

      <div className="detail-grid">
        <div className="stack">
          <Panel title="Invited suppliers" flush>
            <table className="table rfq-suppliers">
              <thead>
                <tr>
                  <th>Supplier</th>
                  <th>Invited</th>
                  <th>Responded</th>
                  <th>Status</th>
                </tr>
              </thead>
              <tbody>
                {rfq.invitations.map((invitation) => (
                  <tr key={invitation.supplier_id}>
                    <td>
                      <Link href={`/suppliers/${invitation.supplier_id}`}>
                        {invitation.supplier_name ?? invitation.supplier_id}
                      </Link>
                    </td>
                    <td>{formatDateTime(invitation.invited_at)}</td>
                    <td>{formatDateTime(invitation.responded_at)}</td>
                    <td>
                      <Stamp status={invitation.status} />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </Panel>

          <Panel
            title="Quotations"
            aside={<span className="small faint">{latestQuotes.length} supplier versions</span>}
          >
            {latestQuotes.length === 0 ? (
              <p className="small muted">
                No quotes recorded. Enter one below or upload the supplier&apos;s
                document.
              </p>
            ) : (
              <div className="quote-stack">
                {latestQuotes.map((quote) => (
                  <article className="quote-card" key={quote.id}>
                    <div className="quote-head">
                      <div>
                        <h3>{quote.supplier_name ?? quote.supplier_id}</h3>
                        <div className="small faint">
                          {quote.quote_number ?? "No quote number"} · version {quote.version}
                          {quote.payment_terms ? ` · ${quote.payment_terms}` : ""}
                          {quote.delivery_days !== null
                            ? ` · ${quote.delivery_days} day delivery`
                            : ""}
                          {quote.warranty_months !== null
                            ? ` · ${quote.warranty_months} month warranty`
                            : ""}
                        </div>
                      </div>
                      <div style={{ textAlign: "right" }}>
                        <div className="amount" style={{ fontSize: 18 }}>
                          {formatMoney(quoteTotal(quote), quote.currency)}
                        </div>
                        <Stamp status={quote.status} />
                      </div>
                    </div>
                    <table className="table quote-lines">
                      <thead>
                        <tr>
                          <th>Line</th>
                          <th className="right">Qty</th>
                          <th className="right">Unit price</th>
                          <th className="right">Tax</th>
                          <th className="right">Total</th>
                        </tr>
                      </thead>
                      <tbody>
                        {quote.lines.map((line) => (
                          <tr key={line.id}>
                            <td>{line.description}</td>
                            <td className="right num">
                              {formatQuantity(line.quantity)} {line.unit}
                            </td>
                            <td className="right">
                              <Money value={line.unit_price} currency={quote.currency} />
                            </td>
                            <td className="right num">
                              {line.tax_percent
                                ? `${formatQuantity(line.tax_percent)}%`
                                : "—"}
                            </td>
                            <td className="right">
                              <Money value={line.line_total} currency={quote.currency} />
                            </td>
                          </tr>
                        ))}
                        {quote.costs.map((cost) => (
                          <tr key={cost.id}>
                            <td className="small muted" colSpan={4}>
                              {sentence(cost.cost_type)}
                              {cost.is_recoverable ? " (recoverable)" : ""}
                            </td>
                            <td className="right">
                              <Money value={cost.amount} currency={quote.currency} />
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                    {quote.status === "RECEIVED" && canReview ? (
                      <div className="quote-foot">
                        <input
                          className="input"
                          placeholder="Review note (optional)"
                          value={reviewNotes}
                          onChange={(event) => setReviewNotes(event.target.value)}
                          aria-label="Review note"
                        />
                        <button
                          className="btn btn-sm btn-primary"
                          type="button"
                          disabled={busy !== null}
                          onClick={() =>
                            act("validate", `/quotes/${quote.id}/validate`, {
                              notes: reviewNotes.trim() || null,
                            })
                          }
                        >
                          {busy === "validate" ? "Validating…" : "Validate quote"}
                        </button>
                      </div>
                    ) : null}
                  </article>
                ))}
              </div>
            )}
          </Panel>

          {canQuote && open ? (
            <Panel title="Record a quote">
              <form onSubmit={registerQuote}>
                <div className="form-grid">
                  <Field label="Supplier">
                    <select
                      className="input"
                      value={supplierId}
                      onChange={(event) => setSupplierId(event.target.value)}
                      required
                    >
                      {rfq.invitations.map((invitation) => (
                        <option key={invitation.supplier_id} value={invitation.supplier_id}>
                          {invitation.supplier_name ?? invitation.supplier_id}
                        </option>
                      ))}
                    </select>
                  </Field>
                  <Field label="Quote number">
                    <input
                      className="input"
                      value={form.quote_number}
                      onChange={(event) =>
                        setForm((current) => ({ ...current, quote_number: event.target.value }))
                      }
                      placeholder="ALPHA-2026-001"
                    />
                  </Field>
                  <Field label="Payment terms">
                    <input
                      className="input"
                      value={form.payment_terms}
                      onChange={(event) =>
                        setForm((current) => ({ ...current, payment_terms: event.target.value }))
                      }
                      placeholder="Net 30"
                    />
                  </Field>
                  <Field label="Incoterm">
                    <input
                      className="input"
                      value={form.incoterm}
                      onChange={(event) =>
                        setForm((current) => ({ ...current, incoterm: event.target.value }))
                      }
                      placeholder="DAP"
                    />
                  </Field>
                  <Field label="Delivery days">
                    <input
                      className="input"
                      type="number"
                      min="0"
                      value={form.delivery_days}
                      onChange={(event) =>
                        setForm((current) => ({ ...current, delivery_days: event.target.value }))
                      }
                    />
                  </Field>
                  <Field label="Warranty months">
                    <input
                      className="input"
                      type="number"
                      min="0"
                      value={form.warranty_months}
                      onChange={(event) =>
                        setForm((current) => ({
                          ...current,
                          warranty_months: event.target.value,
                        }))
                      }
                    />
                  </Field>
                  <Field label="Freight amount" hint="Non-recoverable, quoted separately.">
                    <input
                      className="input"
                      type="number"
                      min="0"
                      step="0.01"
                      value={form.freight}
                      onChange={(event) =>
                        setForm((current) => ({ ...current, freight: event.target.value }))
                      }
                    />
                  </Field>
                  <Field label="Tax percent" hint="Applied to each line; recoverable by default.">
                    <input
                      className="input"
                      type="number"
                      min="0"
                      max="100"
                      step="0.01"
                      value={taxPercent}
                      onChange={(event) => setTaxPercent(event.target.value)}
                    />
                  </Field>
                  <Field label="Valid until">
                    <input
                      className="input"
                      type="date"
                      value={form.valid_until}
                      onChange={(event) =>
                        setForm((current) => ({ ...current, valid_until: event.target.value }))
                      }
                    />
                  </Field>
                </div>

                <h3 className="section-title" style={{ marginTop: 20, fontSize: 17 }}>
                  Line prices
                </h3>
                {lines.length === 0 ? (
                  <p className="small muted">
                    The source request is unavailable; quote lines cannot be mapped.
                  </p>
                ) : (
                  lines.map((line) => (
                    <div className="price-row" key={line.id}>
                      <div>
                        <strong style={{ fontWeight: 500 }}>{line.description}</strong>
                        <div className="small faint">
                          {formatQuantity(line.quantity)} {line.unit}
                        </div>
                      </div>
                      <input
                        className="input"
                        type="number"
                        min="0"
                        step="0.01"
                        required
                        placeholder="Unit price"
                        value={prices[line.id] ?? ""}
                        onChange={(event) =>
                          setPrices((current) => ({
                            ...current,
                            [line.id]: event.target.value,
                          }))
                        }
                        aria-label={`Unit price for ${line.description}`}
                      />
                    </div>
                  ))
                )}

                <div className="actions-end">
                  <button
                    className="btn btn-primary"
                    type="submit"
                    disabled={busy !== null || lines.length === 0}
                  >
                    {busy === "quote" ? "Recording…" : "Record quote"}
                  </button>
                </div>
              </form>
            </Panel>
          ) : null}

          <Panel title="Comparisons">
            {runs.length === 0 ? (
              <p className="small muted">
                No comparison has been run. Validate at least one quote, then run
                the comparison to see the ranked economic result.
              </p>
            ) : (
              <table className="table rfq-comparisons">
                <thead>
                  <tr>
                    <th>Run</th>
                    <th>Policy version</th>
                    <th>Created</th>
                    <th>Status</th>
                  </tr>
                </thead>
                <tbody>
                  {runs.map((run) => (
                    <tr key={run.id}>
                      <td>
                        <Link href={`/comparisons/${run.id}`}>
                          {run.id.slice(0, 8)}
                        </Link>
                      </td>
                      <td>{run.policy_version}</td>
                      <td>{formatDateTime(run.created_at)}</td>
                      <td>
                        <Stamp status={run.status} />
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </Panel>

          {awards.length > 0 ? (
            <Panel title="Award decisions" flush>
              <table className="table rfq-awards">
                <thead>
                  <tr>
                    <th>Supplier</th>
                    <th>Decision</th>
                    <th>Proposed</th>
                    <th>Decided</th>
                  </tr>
                </thead>
                <tbody>
                  {awards.map((award) => (
                    <tr key={award.id}>
                      <td>
                        <Link href={`/comparisons/${award.comparison_run_id}`}>
                          {award.supplier_name}
                        </Link>
                      </td>
                      <td>
                        <Stamp status={award.decision} />
                      </td>
                      <td>{formatDateTime(award.created_at)}</td>
                      <td>{formatDateTime(award.decided_at)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </Panel>
          ) : null}
        </div>

        <aside className="stack">
          <section className="side-note">
            <h3>RFQ record</h3>
            <dl className="kv">
              <DataRow label="Number">{rfq.rfq_number}</DataRow>
              <DataRow label="Status">
                <Stamp status={rfq.status} />
              </DataRow>
              <DataRow label="Version">{rfq.version}</DataRow>
              <DataRow label="Deadline">{formatDateTime(rfq.response_deadline)}</DataRow>
              <DataRow label="Currency">{rfq.currency}</DataRow>
              <DataRow label="Documents">
                {rfq.required_documents.length > 0
                  ? rfq.required_documents.join(", ")
                  : "—"}
              </DataRow>
              <DataRow label="Request">
                <Link href={`/requests/${rfq.request_id}`} style={{ textDecoration: "underline" }}>
                  Open source request
                </Link>
              </DataRow>
            </dl>
          </section>

          <section className="side-note">
            <h3>From offer to award</h3>
            <p>
              The comparison only includes validated quotes. Validation is a
              human review step: it says the numbers were read correctly, not
              that the supplier should win.
            </p>
            {validated.length > 0 && canCompare ? (
              <button
                className="btn btn-sm btn-primary"
                type="button"
                disabled={busy !== null}
                onClick={runComparison}
              >
                {busy === "compare" ? "Comparing…" : "Compare validated quotes"}
              </button>
            ) : (
              <p className="small faint">
                {validated.length === 0
                  ? "No validated quotes yet."
                  : "Your role can read the comparison but not run it."}
              </p>
            )}
          </section>
        </aside>
      </div>
    </>
  );
}
