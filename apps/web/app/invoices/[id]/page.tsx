"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useEffect, useState } from "react";

import { api, formatDate, formatDateTime, formatQuantity, matchLabel } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import type {
  Invoice,
  LedgerEntry,
  PurchaseOrder,
  Supplier,
} from "@/lib/types";
import {
  Breadcrumb,
  DataRow,
  ErrorBox,
  Field,
  Loading,
  Money,
  PageHead,
  Panel,
  Stamp,
} from "@/components/ui";

type Posting = { posting_reference: string; entries: LedgerEntry[] };

export default function InvoiceDetailPage() {
  const params = useParams<{ id: string }>();
  const { can } = useAuth();
  const [invoice, setInvoice] = useState<Invoice | null>(null);
  const [supplier, setSupplier] = useState<Supplier | null>(null);
  const [order, setOrder] = useState<PurchaseOrder | null>(null);
  const [entries, setEntries] = useState<LedgerEntry[]>([]);
  const [posting, setPosting] = useState<Posting | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [reason, setReason] = useState("");

  async function load() {
    try {
      const payload = await api<Invoice>(`/invoices/${params.id}`);
      setInvoice(payload);
      const [supplierPayload, orderPayload, ledgerPayload] = await Promise.all([
        api<Supplier>(`/suppliers/${payload.supplier_id}`).catch(() => null),
        payload.purchase_order_id
          ? api<PurchaseOrder>(`/purchase-orders/${payload.purchase_order_id}`).catch(() => null)
          : Promise.resolve(null),
        can("ledger:read")
          ? api<{ entries: LedgerEntry[] }>(`/ledger?invoice_id=${payload.id}`).catch(() => ({
              entries: [],
            }))
          : Promise.resolve({ entries: [] as LedgerEntry[] }),
      ]);
      setSupplier(supplierPayload);
      setOrder(orderPayload);
      setEntries(ledgerPayload.entries);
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

  async function act(label: string, path: string, body?: unknown) {
    setBusy(label);
    setError(null);
    try {
      const response = await api<unknown>(path, { method: "POST", body });
      if (label === "post") setPosting(response as Posting);
      await load();
      return true;
    } catch (caught) {
      setError(caught);
      return false;
    } finally {
      setBusy(null);
    }
  }

  if (loading) return <Loading label="Opening the invoice…" />;
  if (!invoice) {
    return (
      <>
        <ErrorBox message={error instanceof Error ? error.message : "Invoice not found."} />
        <Link className="btn btn-quiet" href="/invoices">
          Back to invoices
        </Link>
      </>
    );
  }

  const match = invoice.matches[0];
  const blocking = match?.variances.filter((variance) =>
    ["BLOCKING", "HIGH", "CRITICAL"].includes(variance.severity),
  );

  return (
    <>
      <Breadcrumb
        items={[{ label: "Invoices", href: "/invoices" }, { label: invoice.invoice_number }]}
      />
      <PageHead
        eyebrow={`Invoice · ${invoice.currency} · version ${invoice.version}`}
        title={invoice.invoice_number}
        sub={`${supplier?.legal_name ?? invoice.supplier_id} · dated ${formatDate(invoice.invoice_date)}${order ? ` · against ${order.po_number}` : " · no purchase order"}`}
        actions={
          <>
            <Stamp status={invoice.status} />
            {can("invoice:review") && invoice.status !== "POSTED" ? (
              <button
                className="btn"
                type="button"
                disabled={busy !== null}
                onClick={() => act("match", `/invoices/${invoice.id}/match`)}
              >
                {busy === "match" ? "Matching…" : match ? "Re-run match" : "Run match"}
              </button>
            ) : null}
            {invoice.status === "APPROVED" && can("ledger:post") ? (
              <button
                className="btn btn-primary"
                type="button"
                disabled={busy !== null}
                onClick={() => act("post", `/invoices/${invoice.id}/post`, {})}
              >
                {busy === "post" ? "Posting…" : "Post to ledger"}
              </button>
            ) : null}
          </>
        }
      />

      <ErrorBox message={error instanceof Error ? error.message : null} />

      <div className="detail-grid">
        <div className="stack">
          <Panel title="Invoice lines" flush>
            <table className="table invoice-lines">
              <thead>
                <tr>
                  <th>Description</th>
                  <th className="right">Quantity</th>
                  <th className="right">Unit price</th>
                  <th className="right">Tax</th>
                  <th className="right">Line total</th>
                </tr>
              </thead>
              <tbody>
                {invoice.lines.map((line) => (
                  <tr key={line.id}>
                    <td>
                      {line.description}
                      <div className="mobile-only small faint">
                        {formatQuantity(line.quantity)} ×{" "}
                        <Money value={line.unit_price} currency={invoice.currency} />
                        {line.tax_percent
                          ? ` · ${formatQuantity(line.tax_percent)}% tax`
                          : ""}
                      </div>
                    </td>
                    <td className="right num">{formatQuantity(line.quantity)}</td>
                    <td className="right">
                      <Money value={line.unit_price} currency={invoice.currency} />
                    </td>
                    <td className="right num">{line.tax_percent ? `${formatQuantity(line.tax_percent)}%` : "—"}</td>
                    <td className="right">
                      <Money value={line.line_total} currency={invoice.currency} />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
            <div className="totals-block">
              <div>
                <span>Subtotal</span>
                <Money value={invoice.subtotal} currency={invoice.currency} />
              </div>
              <div>
                <span>Tax</span>
                <Money value={invoice.tax_total} currency={invoice.currency} />
              </div>
              <div className="grand">
                <span>Total</span>
                <Money value={invoice.total} currency={invoice.currency} />
              </div>
            </div>
          </Panel>

          <Panel
            title="Match result"
            aside={match ? <Stamp status={match.outcome} /> : null}
          >
            {!match ? (
              <p className="small muted">
                This invoice has not been matched. Matching compares it to the
                order and the receipt, line by line, and records every finding.
              </p>
            ) : (
              <>
                <div className="match-head">
                  <div>
                    <strong>{matchLabel(match.match_type)}</strong>
                    <div className="small faint">{formatDateTime(match.created_at)}</div>
                  </div>
                  <Stamp status={match.outcome} />
                </div>
                {match.summary ? <p className="small muted">{match.summary}</p> : null}
                {match.variances.length === 0 ? (
                  <p className="small" style={{ color: "var(--color-accent)" }}>
                    No variances found. Every checked amount agrees within the
                    configured tolerance.
                  </p>
                ) : (
                  <table className="table variances">
                    <thead>
                      <tr>
                        <th>Severity</th>
                        <th>Finding</th>
                        <th>Expected</th>
                        <th>Actual</th>
                      </tr>
                    </thead>
                    <tbody>
                      {match.variances.map((variance, index) => (
                        <tr key={index}>
                          <td>
                            <Stamp status={variance.severity} />
                          </td>
                          <td>
                            <div>{variance.message}</div>
                            <div className="small faint mono">{variance.code}</div>
                          </td>
                          <td className="num">{variance.expected ?? "—"}</td>
                          <td className="num">{variance.actual ?? "—"}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                )}
                {blocking && blocking.length > 0 ? (
                  <p className="small" style={{ color: "var(--color-danger-deep)", marginTop: 10 }}>
                    Blocking findings must be resolved before approval. A clean
                    edit means registering a corrected invoice version, not
                    silencing the finding.
                  </p>
                ) : null}
              </>
            )}
          </Panel>

          {invoice.status === "MATCHED" && can("invoice:decide") ? (
            <Panel title="Approval decision">
              <p className="small muted" style={{ marginBottom: 12 }}>
                Approval is bound to this invoice version ({invoice.version}).
                Posting re-checks the binding, so an approval cannot silently
                cover a later edit.
              </p>
              <Field label="Reason">
                <textarea
                  className="input"
                  value={reason}
                  onChange={(event) => setReason(event.target.value)}
                  placeholder="Matched three ways; quantities and prices agree with PO and receipt."
                />
              </Field>
              <div className="btn-row" style={{ marginTop: 12 }}>
                <button
                  className="btn btn-primary"
                  type="button"
                  disabled={busy !== null || !reason.trim()}
                  onClick={() =>
                    act("approve", `/invoices/${invoice.id}/decision`, {
                      decision: "APPROVED",
                      reason: reason.trim(),
                      expected_version: invoice.version,
                    })
                  }
                >
                  {busy === "approve" ? "Recording…" : "Approve invoice"}
                </button>
                <button
                  className="btn btn-danger"
                  type="button"
                  disabled={busy !== null || !reason.trim()}
                  onClick={() =>
                    act("reject", `/invoices/${invoice.id}/decision`, {
                      decision: "REJECTED",
                      reason: reason.trim(),
                      expected_version: invoice.version,
                    })
                  }
                >
                  Reject
                </button>
              </div>
              <p className="small faint" style={{ marginTop: 8 }}>
                The person who created this invoice, or uploaded its document,
                cannot approve it. The API enforces that boundary.
              </p>
            </Panel>
          ) : null}

          {entries.length > 0 || posting ? (
            <Panel title="Ledger journal" flush>
              <table className="table">
                <thead>
                  <tr>
                    <th>Account</th>
                    <th>Description</th>
                    <th className="right">Debit</th>
                    <th className="right">Credit</th>
                  </tr>
                </thead>
                <tbody>
                  {(posting?.entries ?? entries).map((entry) => (
                    <tr key={entry.id}>
                      <td className="mono">{entry.account_code}</td>
                      <td>{entry.description}</td>
                      <td className="right">
                        {Number(entry.debit) > 0 ? (
                          <Money value={entry.debit} currency={entry.currency} />
                        ) : (
                          "—"
                        )}
                      </td>
                      <td className="right">
                        {Number(entry.credit) > 0 ? (
                          <Money value={entry.credit} currency={entry.currency} />
                        ) : (
                          "—"
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
              <p className="small faint" style={{ padding: "10px 14px" }}>
                Posting reference{" "}
                <span className="mono">
                  {posting?.posting_reference ?? entries[0]?.posting_reference}
                </span>
                . Retrying the post returns this same journal.
              </p>
            </Panel>
          ) : null}
        </div>

        <aside className="stack">
          <section className="side-note">
            <h3>Invoice record</h3>
            <dl className="kv">
              <DataRow label="Status">
                <Stamp status={invoice.status} />
              </DataRow>
              <DataRow label="Supplier">{supplier?.legal_name ?? "—"}</DataRow>
              <DataRow label="Purchase order">
                {order ? (
                  <Link href={`/purchase-orders/${order.id}`} style={{ textDecoration: "underline" }}>
                    {order.po_number}
                  </Link>
                ) : (
                  "—"
                )}
              </DataRow>
              <DataRow label="Invoice date">{formatDate(invoice.invoice_date)}</DataRow>
              <DataRow label="Due date">{formatDate(invoice.due_date)}</DataRow>
              <DataRow label="Created by">{invoice.created_by.slice(0, 8)}</DataRow>
              <DataRow label="Posted">{formatDateTime(invoice.posted_at)}</DataRow>
            </dl>
          </section>

          <section className="side-note">
            <h3>The posting gate</h3>
            <p>
              An approved match is not a payment instruction. Posting requires a
              valid approval whose object version equals the invoice version at
              the moment of posting.
            </p>
            <p className="small faint">
              The journal balances debits and credits in the invoice currency.
              Repeating the request cannot produce a second journal.
            </p>
          </section>

          <section className="side-note">
            <h3>Supplier</h3>
            {supplier ? (
              <>
                <p>{supplier.legal_name}</p>
                <Link className="btn btn-sm btn-quiet" href={`/suppliers/${supplier.id}`}>
                  Open supplier evidence
                </Link>
              </>
            ) : (
              <p className="small faint">Supplier record unavailable.</p>
            )}
          </section>
        </aside>
      </div>
    </>
  );
}
