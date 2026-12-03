"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useEffect, useState } from "react";

import { api, formatDate, formatDateTime, formatQuantity } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import type { Award, PurchaseOrder, Supplier } from "@/lib/types";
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

export default function PurchaseOrderDetailPage() {
  const params = useParams<{ id: string }>();
  const { can } = useAuth();
  const [order, setOrder] = useState<PurchaseOrder | null>(null);
  const [supplier, setSupplier] = useState<Supplier | null>(null);
  const [award, setAward] = useState<Award | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [quantities, setQuantities] = useState<Record<string, string>>({});
  const [location, setLocation] = useState("");
  const [notes, setNotes] = useState("");

  async function load() {
    try {
      const payload = await api<PurchaseOrder>(`/purchase-orders/${params.id}`);
      setOrder(payload);
      const [supplierPayload, awardPayload] = await Promise.all([
        api<Supplier>(`/suppliers/${payload.supplier_id}`).catch(() => null),
        api<Award>(`/awards/${payload.award_decision_id}`).catch(() => null),
      ]);
      setSupplier(supplierPayload);
      setAward(awardPayload);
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

  if (loading) return <Loading label="Opening the purchase order…" />;
  if (!order) {
    return (
      <>
        <ErrorBox message={error instanceof Error ? error.message : "Purchase order not found."} />
        <Link className="btn btn-quiet" href="/purchase-orders">
          Back to purchase orders
        </Link>
      </>
    );
  }

  const receipts = order.receipts ?? [];
  const receivedByLine = new Map<string, number>();
  for (const receipt of receipts) {
    for (const line of receipt.lines) {
      receivedByLine.set(
        line.purchase_order_line_id,
        (receivedByLine.get(line.purchase_order_line_id) ?? 0) + Number(line.quantity_received),
      );
    }
  }

  const canReceive = can("receipt:create") &&
    ["ISSUED", "PARTIALLY_RECEIVED"].includes(order.status);

  async function recordReceipt(event: React.FormEvent) {
    event.preventDefault();
    if (!order) return;
    const lines = order.lines
      .map((line) => ({
        purchase_order_line_id: line.id,
        quantity_received: quantities[line.id] ?? "0",
      }))
      .filter((line) => Number(line.quantity_received) > 0);
    if (lines.length === 0) {
      setError(new Error("Enter a received quantity on at least one line."));
      return;
    }
    const ok = await act("receipt", `/purchase-orders/${order.id}/receipts`, {
      lines,
      location: location.trim() || null,
      condition_notes: notes.trim() || null,
      received_at: new Date().toISOString(),
    });
    if (ok) {
      setQuantities({});
      setNotes("");
    }
  }

  return (
    <>
      <Breadcrumb
        items={[
          { label: "Purchase orders", href: "/purchase-orders" },
          { label: order.po_number },
        ]}
      />
      <PageHead
        eyebrow={`Purchase order · ${order.currency}`}
        title={supplier?.legal_name ?? order.po_number}
        sub={`${order.po_number} · ${order.lines.length} line${order.lines.length === 1 ? "" : "s"} · expected ${formatDate(order.expected_delivery)}`}
        actions={
          <>
            <Stamp status={order.status} />
            {order.status === "APPROVED" && can("po:create") ? (
              <button
                className="btn btn-primary"
                type="button"
                disabled={busy !== null}
                onClick={() => act("issue", `/purchase-orders/${order.id}/issue`)}
              >
                {busy === "issue" ? "Issuing…" : "Issue to supplier"}
              </button>
            ) : null}
            {["FULLY_RECEIVED", "PARTIALLY_RECEIVED"].includes(order.status) &&
            can("invoice:upload") ? (
              <Link className="btn" href="/invoices/new">
                Register invoice
              </Link>
            ) : null}
          </>
        }
      />

      <ErrorBox message={error instanceof Error ? error.message : null} />

      <div className="detail-grid">
        <div className="stack">
          <Panel title="Order lines" flush>
            <table className="table po-lines">
              <thead>
                <tr>
                  <th>Line</th>
                  <th className="right">Received</th>
                  <th className="right">Outstanding</th>
                  <th className="right">Unit price</th>
                  <th className="right">Tax</th>
                  <th className="right">Total</th>
                </tr>
              </thead>
              <tbody>
                {order.lines.map((line) => {
                  const received = receivedByLine.get(line.id) ?? 0;
                  const outstanding = Math.max(Number(line.quantity_ordered) - received, 0);
                  return (
                    <tr key={line.id}>
                      <td>
                        {line.description}
                        <div className="small faint">
                          {formatQuantity(line.quantity_ordered)} {line.unit} ordered
                        </div>
                        <div className="mobile-only small faint">
                          {formatQuantity(received)} received · {formatQuantity(outstanding)} outstanding
                          <br />
                          <Money value={line.unit_price} currency={order.currency} /> each
                          {line.tax_percent ? ` · ${formatQuantity(line.tax_percent)}% tax` : ""}
                        </div>
                      </td>
                      <td className="right num">{formatQuantity(received)}</td>
                      <td className="right num">{formatQuantity(outstanding)}</td>
                      <td className="right">
                        <Money value={line.unit_price} currency={order.currency} />
                      </td>
                      <td className="right num">
                        {line.tax_percent ? `${formatQuantity(line.tax_percent)}%` : "—"}
                      </td>
                      <td className="right">
                        <Money value={line.line_total} currency={order.currency} />
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
            <div className="totals-block">
              <div>
                <span>Subtotal</span>
                <Money value={order.subtotal} currency={order.currency} />
              </div>
              <div>
                <span>Tax</span>
                <Money value={order.tax_total} currency={order.currency} />
              </div>
              <div>
                <span>Shipping</span>
                <Money value={order.shipping_total} currency={order.currency} />
              </div>
              <div className="grand">
                <span>Grand total</span>
                <Money value={order.grand_total} currency={order.currency} />
              </div>
            </div>
          </Panel>

          {canReceive ? (
            <Panel title="Record a goods receipt">
              <form onSubmit={recordReceipt}>
                <p className="small muted" style={{ marginBottom: 12 }}>
                  Receiving is recorded per line. Over-receipt is refused unless
                  the receiver explicitly allows it.
                </p>
                <div className="receipt-grid">
                  {order.lines.map((line) => {
                    const received = receivedByLine.get(line.id) ?? 0;
                    const outstanding = Math.max(
                      Number(line.quantity_ordered) - received,
                      0,
                    );
                    return (
                      <div className="receipt-line" key={line.id}>
                        <div>
                          <strong style={{ fontWeight: 500 }}>{line.description}</strong>
                          <div className="small faint">
                            {outstanding} {line.unit} outstanding
                          </div>
                        </div>
                        <input
                          className="input"
                          type="number"
                          min="0"
                          max={outstanding}
                          step="any"
                          placeholder="0"
                          value={quantities[line.id] ?? ""}
                          onChange={(event) =>
                            setQuantities((current) => ({
                              ...current,
                              [line.id]: event.target.value,
                            }))
                          }
                          aria-label={`Received quantity for ${line.description}`}
                        />
                      </div>
                    );
                  })}
                </div>
                <div className="form-grid" style={{ marginTop: 14 }}>
                  <Field label="Location">
                    <input
                      className="input"
                      value={location}
                      onChange={(event) => setLocation(event.target.value)}
                      placeholder="Berlin HQ, Warehouse A"
                    />
                  </Field>
                  <Field label="Condition notes">
                    <input
                      className="input"
                      value={notes}
                      onChange={(event) => setNotes(event.target.value)}
                      placeholder="Packaging intact"
                    />
                  </Field>
                </div>
                <div className="actions-end">
                  <button className="btn btn-primary" type="submit" disabled={busy !== null}>
                    {busy === "receipt" ? "Recording…" : "Record receipt"}
                  </button>
                </div>
              </form>
            </Panel>
          ) : null}

          <Panel title="Receipt history">
            {receipts.length === 0 ? (
              <p className="small muted">Nothing received yet.</p>
            ) : (
              <div className="receipt-stack">
                {receipts.map((receipt) => (
                  <div className="receipt-record" key={receipt.id}>
                    <div className="receipt-head">
                      <strong>{receipt.receipt_number}</strong>
                      <span className="small faint">
                        {formatDateTime(receipt.received_at)} · {receipt.location ?? "No location"}
                      </span>
                    </div>
                    {receipt.lines.map((line) => {
                      const poLine = order.lines.find(
                        (candidate) => candidate.id === line.purchase_order_line_id,
                      );
                      return (
                        <div className="small" key={line.id}>
                          {poLine?.description ?? line.purchase_order_line_id}: {formatQuantity(line.quantity_received)}
                          {Number(line.quantity_rejected) > 0
                            ? ` · rejected ${line.quantity_rejected}`
                            : ""}
                        </div>
                      );
                    })}
                    {receipt.condition_notes ? (
                      <p className="small faint">{receipt.condition_notes}</p>
                    ) : null}
                  </div>
                ))}
              </div>
            )}
          </Panel>
        </div>

        <aside className="stack">
          <section className="side-note">
            <h3>Commercial terms</h3>
            <dl className="kv">
              <DataRow label="Status">
                <Stamp status={order.status} />
              </DataRow>
              <DataRow label="Supplier">
                {supplier ? (
                  <Link href={`/suppliers/${supplier.id}`} style={{ textDecoration: "underline" }}>
                    {supplier.legal_name}
                  </Link>
                ) : (
                  "—"
                )}
              </DataRow>
              <DataRow label="Payment">{order.payment_terms ?? "—"}</DataRow>
              <DataRow label="Delivery">{order.delivery_terms ?? "—"}</DataRow>
              <DataRow label="Expected">{formatDate(order.expected_delivery)}</DataRow>
              <DataRow label="Issued">{formatDateTime(order.issued_at)}</DataRow>
              <DataRow label="Version">{order.version}</DataRow>
            </dl>
          </section>

          <section className="side-note">
            <h3>Why this order exists</h3>
            <p>
              It was created from an approved award, not typed from scratch. The
              award carries the comparison run; the PO copies the commercial
              terms at that moment.
            </p>
            {award ? (
              <Link
                className="btn btn-sm btn-quiet"
                href={`/comparisons/${award.comparison_run_id}`}
              >
                Open the comparison
              </Link>
            ) : null}
          </section>

          <section className="side-note">
            <h3>Terms snapshot</h3>
            <p>
              The commercial terms copied onto this order at issue, kept as the
              evidence behind the totals.
            </p>
            <details className="snapshot-details">
              <summary className="small">View the frozen terms</summary>
              <pre className="snapshot">
                {JSON.stringify(order.terms_snapshot, null, 2)}
              </pre>
            </details>
          </section>
        </aside>
      </div>
    </>
  );
}
