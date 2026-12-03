"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useMemo, useState } from "react";

import { ApiError, api, formatMoney, sentence } from "@/lib/api";
import type { Invoice, PurchaseOrder, Supplier } from "@/lib/types";
import {
  Breadcrumb,
  ErrorBox,
  ErrorMessage,
  Field,
  Loading,
  PageHead,
  Panel,
} from "@/components/ui";

type LineDraft = {
  key: string;
  description: string;
  quantity: string;
  unit_price: string;
  tax_percent: string;
  purchase_order_line_id: string | null;
  unit: string;
};

function today(): string {
  return new Date().toISOString().slice(0, 10);
}

export default function NewInvoicePage() {
  const router = useRouter();
  const [suppliers, setSuppliers] = useState<Supplier[]>([]);
  const [orders, setOrders] = useState<PurchaseOrder[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  const [supplierId, setSupplierId] = useState("");
  const [orderId, setOrderId] = useState("");
  const [currency, setCurrency] = useState("USD");
  const [invoiceNumber, setInvoiceNumber] = useState("");
  const [invoiceDate, setInvoiceDate] = useState(today());
  const [dueDate, setDueDate] = useState("");
  const [lines, setLines] = useState<LineDraft[]>([
    {
      key: "manual-1",
      description: "",
      quantity: "1",
      unit_price: "",
      tax_percent: "0",
      purchase_order_line_id: null,
      unit: "pcs",
    },
  ]);

  useEffect(() => {
    Promise.all([
      api<{ suppliers: Supplier[] }>("/suppliers").catch(() => ({ suppliers: [] })),
      api<{ purchase_orders: PurchaseOrder[] }>("/purchase-orders").catch(() => ({
        purchase_orders: [],
      })),
    ])
      .then(([supplierPayload, orderPayload]) => {
        setSuppliers(supplierPayload.suppliers);
        setOrders(orderPayload.purchase_orders);
        if (supplierPayload.suppliers[0]) {
          setSupplierId(supplierPayload.suppliers[0].id);
        }
      })
      .catch((caught) => setError(caught))
      .finally(() => setLoading(false));
  }, []);

  const selectedOrder = useMemo(
    () => orders.find((order) => order.id === orderId) ?? null,
    [orders, orderId],
  );

  const totals = useMemo(() => {
    let subtotal = 0;
    let tax = 0;
    for (const line of lines) {
      const extended = Number(line.quantity || 0) * Number(line.unit_price || 0);
      if (!Number.isFinite(extended)) continue;
      subtotal += extended;
      tax += extended * (Number(line.tax_percent || 0) / 100);
    }
    return {
      subtotal: subtotal.toFixed(2),
      tax: tax.toFixed(2),
      total: (subtotal + tax).toFixed(2),
    };
  }, [lines]);

  function chooseOrder(id: string) {
    setOrderId(id);
    const order = orders.find((candidate) => candidate.id === id);
    if (!order) {
      setLines([
        {
          key: "manual-1",
          description: "",
          quantity: "1",
          unit_price: "",
          tax_percent: "0",
          purchase_order_line_id: null,
          unit: "pcs",
        },
      ]);
      return;
    }
    setSupplierId(order.supplier_id);
    setCurrency(order.currency);
    setLines(
      order.lines.map((line) => ({
        key: line.id,
        description: line.description,
        quantity: line.quantity_ordered,
        unit_price: line.unit_price,
        tax_percent: line.tax_percent ?? "0",
        purchase_order_line_id: line.id,
        unit: line.unit,
      })),
    );
  }

  function updateLine(key: string, patch: Partial<LineDraft>) {
    setLines((current) =>
      current.map((line) => (line.key === key ? { ...line, ...patch } : line)),
    );
  }

  async function submit(event: React.FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      if (!supplierId) throw new Error("Choose a supplier.");
      if (lines.some((line) => !line.description.trim() || Number(line.quantity) <= 0)) {
        throw new Error("Every invoice line needs a description and a positive quantity.");
      }

      const invoice = await api<Invoice>("/invoices", {
        method: "POST",
        body: {
          supplier_id: supplierId,
          purchase_order_id: orderId || null,
          invoice_number: invoiceNumber.trim(),
          invoice_date: invoiceDate,
          due_date: dueDate || null,
          currency: currency.toUpperCase(),
          subtotal: totals.subtotal,
          tax_total: totals.tax,
          total: totals.total,
          extraction_confidence: 1,
          lines: lines.map((line) => ({
            description: line.description.trim(),
            quantity: line.quantity,
            unit_price: line.unit_price || "0",
            tax_percent: line.tax_percent || null,
            line_total: (Number(line.quantity || 0) * Number(line.unit_price || 0)).toFixed(2),
            purchase_order_line_id: line.purchase_order_line_id,
          })),
        },
      });
      router.push(`/invoices/${invoice.id}`);
    } catch (caught) {
      if (caught instanceof ApiError) setError(caught);
      else setError(caught);
      setBusy(false);
    }
  }

  if (loading) return <Loading label="Loading suppliers and open orders…" />;

  return (
    <>
      <Breadcrumb
        items={[{ label: "Invoices", href: "/invoices" }, { label: "Register" }]}
      />
      <PageHead
        eyebrow="Invoice capture"
        title="Register an invoice."
        sub="The numbers are checked against the purchase order and the goods receipt. Duplicate invoice numbers are blocked before matching starts."
      />

      <ErrorBox message={error instanceof Error ? error.message : null} />

      <form onSubmit={submit}>
        <div className="detail-grid">
          <div className="stack">
            <Panel title="Invoice header">
              <div className="form-grid">
                <Field label="Purchase order" hint="Linking an order enables a three-way match." span>
                  <select
                    className="input"
                    value={orderId}
                    onChange={(event) => chooseOrder(event.target.value)}
                  >
                    <option value="">No purchase order (two-way match)</option>
                    {orders.map((order) => (
                      <option key={order.id} value={order.id}>
                        {order.po_number} · {formatMoney(order.grand_total, order.currency)} ·{" "}
                        {sentence(order.status)}
                      </option>
                    ))}
                  </select>
                </Field>
                <Field label="Supplier">
                  <select
                    className="input"
                    value={supplierId}
                    onChange={(event) => setSupplierId(event.target.value)}
                    required
                  >
                    <option value="">Choose a supplier</option>
                    {suppliers.map((supplier) => (
                      <option key={supplier.id} value={supplier.id}>
                        {supplier.legal_name}
                      </option>
                    ))}
                  </select>
                </Field>
                <Field label="Invoice number" hint="Normalised duplicates are rejected.">
                  <input
                    className="input"
                    value={invoiceNumber}
                    onChange={(event) => setInvoiceNumber(event.target.value)}
                    required
                    placeholder="ALPHA-2026-001"
                  />
                </Field>
                <Field label="Invoice date">
                  <input
                    className="input"
                    type="date"
                    value={invoiceDate}
                    onChange={(event) => setInvoiceDate(event.target.value)}
                    required
                  />
                </Field>
                <Field label="Due date">
                  <input
                    className="input"
                    type="date"
                    value={dueDate}
                    onChange={(event) => setDueDate(event.target.value)}
                  />
                </Field>
                <Field label="Currency">
                  <input
                    className="input"
                    value={currency}
                    onChange={(event) => setCurrency(event.target.value)}
                    maxLength={3}
                    minLength={3}
                    required
                  />
                </Field>
              </div>
            </Panel>

            <Panel
              title="Invoice lines"
              aside={
                selectedOrder ? (
                  <span className="small faint">From {selectedOrder.po_number}</span>
                ) : (
                  <span className="small faint">Manual capture</span>
                )
              }
            >
              {lines.map((line, index) => (
                <div className="invoice-line" key={line.key}>
                  <span className="req-index">{String(index + 1).padStart(2, "0")}</span>
                  <label className="line-field line-desc">
                    <span className="line-label">Description</span>
                    <input
                      className="input"
                      value={line.description}
                      onChange={(event) =>
                        updateLine(line.key, { description: event.target.value })
                      }
                      placeholder="Description"
                      required
                      aria-label="Line description"
                    />
                  </label>
                  <label className="line-field line-qty">
                    <span className="line-label">Qty</span>
                    <input
                      className="input"
                      type="number"
                      min="0.0001"
                      step="any"
                      value={line.quantity}
                      onChange={(event) =>
                        updateLine(line.key, { quantity: event.target.value })
                      }
                      aria-label="Quantity"
                      required
                    />
                  </label>
                  <label className="line-field line-unit">
                    <span className="line-label">Unit price</span>
                    <input
                      className="input"
                      type="number"
                      min="0"
                      step="0.01"
                      value={line.unit_price}
                      onChange={(event) =>
                        updateLine(line.key, { unit_price: event.target.value })
                      }
                      placeholder="0.00"
                      aria-label="Unit price"
                      required
                    />
                  </label>
                  <label className="line-field line-tax">
                    <span className="line-label">Tax %</span>
                    <input
                      className="input"
                      type="number"
                      min="0"
                      max="100"
                      step="0.01"
                      value={line.tax_percent}
                      onChange={(event) =>
                        updateLine(line.key, { tax_percent: event.target.value })
                      }
                      aria-label="Tax percent"
                    />
                  </label>
                  <div className="line-total">
                    <span className="line-label">Line total</span>
                    <span className="amount small">
                      {formatMoney(
                        Number(line.quantity || 0) * Number(line.unit_price || 0),
                        currency,
                      )}
                    </span>
                  </div>
                </div>
              ))}

              {!selectedOrder ? (
                <button
                  className="btn btn-sm btn-quiet"
                  type="button"
                  style={{ marginTop: 10 }}
                  onClick={() =>
                    setLines((current) => [
                      ...current,
                      {
                        key: `manual-${current.length + 1}`,
                        description: "",
                        quantity: "1",
                        unit_price: "",
                        tax_percent: "0",
                        purchase_order_line_id: null,
                        unit: "pcs",
                      },
                    ])
                  }
                >
                  Add line
                </button>
              ) : null}

              <div className="totals-block" style={{ marginTop: 18 }}>
                <div>
                  <span>Subtotal</span>
                  <span className="amount">{formatMoney(totals.subtotal, currency)}</span>
                </div>
                <div>
                  <span>Tax</span>
                  <span className="amount">{formatMoney(totals.tax, currency)}</span>
                </div>
                <div className="grand">
                  <span>Total</span>
                  <span className="amount">{formatMoney(totals.total, currency)}</span>
                </div>
              </div>
            </Panel>
          </div>

          <aside className="stack">
            <section className="side-note">
              <h3>What matching checks</h3>
              <ul className="rule-list">
                <li>
                  <span className="tick">01</span>
                  <span>Invoice arithmetic: lines, subtotal, tax and total must agree.</span>
                </li>
                <li>
                  <span className="tick">02</span>
                  <span>Quantities and prices against the purchase order.</span>
                </li>
                <li>
                  <span className="tick">03</span>
                  <span>Received quantities, when a receipt exists.</span>
                </li>
                <li>
                  <span className="tick">04</span>
                  <span>Duplicate invoice numbers and unusual bank changes.</span>
                </li>
              </ul>
            </section>

            <div className="btn-row" style={{ justifyContent: "flex-end" }}>
              <Link className="btn btn-quiet" href="/invoices">
                Cancel
              </Link>
              <button className="btn btn-primary" type="submit" disabled={busy}>
                {busy ? "Registering…" : "Register invoice"}
              </button>
            </div>
          </aside>
        </div>
      </form>
    </>
  );
}
