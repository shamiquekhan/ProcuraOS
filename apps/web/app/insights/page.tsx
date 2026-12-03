"use client";

import { useEffect, useMemo, useState } from "react";

import { api, formatMoney, sentence } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import type { Award, Invoice, PurchaseOrder, Supplier } from "@/lib/types";
import {
  Empty,
  ErrorBox,
  Loading,
  PageHead,
  Panel,
} from "@/components/ui";

const OPEN_PO = new Set([
  "APPROVED",
  "ISSUED",
  "ACKNOWLEDGED",
  "PARTIALLY_RECEIVED",
  "FULLY_RECEIVED",
]);

function dayDiff(start: string | null, end: string | null): number | null {
  if (!start || !end) return null;
  const left = new Date(start).getTime();
  const right = new Date(end).getTime();
  if (Number.isNaN(left) || Number.isNaN(right)) return null;
  return Math.max(0, (right - left) / 86_400_000);
}

function average(values: number[]): number | null {
  if (values.length === 0) return null;
  return values.reduce((sum, value) => sum + value, 0) / values.length;
}

function totalsByCurrency<T>(
  rows: T[],
  amount: (row: T) => string | null,
  currency: (row: T) => string,
): Record<string, number> {
  const totals: Record<string, number> = {};
  for (const row of rows) {
    const value = Number(amount(row) ?? 0);
    if (!Number.isFinite(value)) continue;
    const code = currency(row);
    totals[code] = (totals[code] ?? 0) + value;
  }
  return totals;
}

function totalLabel(totals: Record<string, number>): string {
  const entries = Object.entries(totals);
  if (entries.length === 0) return "—";
  return entries
    .sort(([left], [right]) => left.localeCompare(right))
    .map(([currency, amount]) => formatMoney(String(amount), currency))
    .join(" + ");
}

export default function InsightsPage() {
  const { can } = useAuth();
  const [orders, setOrders] = useState<PurchaseOrder[]>([]);
  const [invoices, setInvoices] = useState<Invoice[]>([]);
  const [awards, setAwards] = useState<Award[]>([]);
  const [suppliers, setSuppliers] = useState<Supplier[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    Promise.all([
      api<{ purchase_orders: PurchaseOrder[] }>("/purchase-orders"),
      api<{ invoices: Invoice[] }>("/invoices"),
      api<{ awards: Award[] }>("/awards").catch(() => ({ awards: [] })),
      api<{ suppliers: Supplier[] }>("/suppliers").catch(() => ({ suppliers: [] })),
    ])
      .then(([orderPayload, invoicePayload, awardPayload, supplierPayload]) => {
        setOrders(orderPayload.purchase_orders);
        setInvoices(invoicePayload.invoices);
        setAwards(awardPayload.awards);
        setSuppliers(supplierPayload.suppliers);
      })
      .catch((caught) =>
        setError(caught instanceof Error ? caught.message : "Failed to load insights"),
      )
      .finally(() => setLoading(false));
  }, []);

  const supplierName = (id: string) =>
    suppliers.find((supplier) => supplier.id === id)?.legal_name ?? id.slice(0, 8);

  const insight = useMemo(() => {
    const openOrders = orders.filter((order) => OPEN_PO.has(order.status));
    const posted = invoices.filter((invoice) => invoice.status === "POSTED");

    const committed = totalsByCurrency(
      openOrders,
      (order) => order.grand_total,
      (order) => order.currency,
    );
    const spent = totalsByCurrency(
      posted,
      (invoice) => invoice.total,
      (invoice) => invoice.currency,
    );

    const supplierTotals = new Map<
      string,
      { name: string; currency: string; value: number }
    >();
    for (const order of openOrders) {
      const name = supplierName(order.supplier_id);
      const key = `${name}|${order.currency}`;
      const current = supplierTotals.get(key) ?? {
        name,
        currency: order.currency,
        value: 0,
      };
      current.value += Number(order.grand_total);
      supplierTotals.set(key, current);
    }
    const supplierCurrencies = new Map<string, Set<string>>();
    for (const row of supplierTotals.values()) {
      const set = supplierCurrencies.get(row.name) ?? new Set<string>();
      set.add(row.currency);
      supplierCurrencies.set(row.name, set);
    }
    const supplierRows = [...supplierTotals.values()]
      .sort((left, right) => right.value - left.value)
      .slice(0, 6)
      .map((row) => ({
        label:
          (supplierCurrencies.get(row.name)?.size ?? 1) > 1
            ? `${row.name} (${row.currency})`
            : row.name,
        amount: formatMoney(String(row.value), row.currency),
        value: row.value,
      }));

    const outcomes = new Map<string, number>();
    for (const invoice of invoices) {
      const outcome = invoice.matches[0]?.outcome
        ? sentence(invoice.matches[0].outcome)
        : "Not matched";
      outcomes.set(outcome, (outcomes.get(outcome) ?? 0) + 1);
    }
    const outcomeRows = [...outcomes.entries()]
      .sort(([, left], [, right]) => right - left)
      .map(([label, count]) => ({ label, count }));

    const now = new Date();
    const months = Array.from({ length: 6 }, (_, index) => {
      const date = new Date(
        Date.UTC(now.getUTCFullYear(), now.getUTCMonth() - index, 1),
      );
      return {
        key: date.toISOString().slice(0, 7),
        label: date.toLocaleDateString("en-GB", { month: "short" }),
      };
    }).reverse();
    const monthCounts = new Map(months.map((month) => [month.key, 0]));
    for (const invoice of posted) {
      const stamp = invoice.posted_at ?? invoice.created_at;
      const key = new Date(stamp).toISOString().slice(0, 7);
      if (monthCounts.has(key)) {
        monthCounts.set(key, (monthCounts.get(key) ?? 0) + 1);
      }
    }
    const monthRows = months.map((month) => ({
      label: month.label,
      value: monthCounts.get(month.key) ?? 0,
    }));

    const awardById = new Map(awards.map((award) => [award.id, award]));
    const awardToOrder = orders
      .map((order) => {
        const award = awardById.get(order.award_decision_id);
        return dayDiff(award?.created_at ?? null, order.issued_at ?? order.created_at);
      })
      .filter((value): value is number => value !== null);
    const invoiceToPost = posted
      .map((invoice) => dayDiff(invoice.created_at, invoice.posted_at))
      .filter((value): value is number => value !== null);

    const exceptions = invoices.filter(
      (invoice) =>
        invoice.status === "EXCEPTION" ||
        invoice.matches[0]?.outcome === "EXCEPTION",
    ).length;

    return {
      openOrders,
      committed: totalLabel(committed),
      spent: totalLabel(spent),
      supplierRows,
      outcomeRows,
      monthRows,
      awardToOrder: average(awardToOrder),
      awardToOrderCount: awardToOrder.length,
      invoiceToPost: average(invoiceToPost),
      invoiceToPostCount: invoiceToPost.length,
      exceptions,
    };
  }, [orders, invoices, awards, suppliers]);

  const supplierMax = Math.max(0, ...insight.supplierRows.map((row) => row.value));
  const outcomeMax = Math.max(0, ...insight.outcomeRows.map((row) => row.count));
  const monthMax = Math.max(0, ...insight.monthRows.map((row) => row.value));

  if (!can("analytics:read")) {
    return (
      <Panel title="Not available to this role">
        <Empty title="You cannot read analytics">
          Your role can read workflow records but not the spend analysis.
        </Empty>
      </Panel>
    );
  }

  return (
    <>
      <PageHead
        eyebrow="Analysis"
        title="Spend and cycle"
        sub="Live from orders, invoices and awards. Only completed steps are measured; nothing here is a forecast."
      />

      <ErrorBox message={error} />

      {loading ? (
        <Loading label="Reading the record…" />
      ) : (
        <>
          <div className="insight-kpis">
            <div className="insight-kpi">
              <span className="insight-label">Open commitments</span>
              <span className="insight-value">{insight.committed}</span>
              <span className="insight-note">
                {insight.openOrders.length} order
                {insight.openOrders.length === 1 ? "" : "s"} not closed
              </span>
            </div>
            <div className="insight-kpi">
              <span className="insight-label">Posted</span>
              <span className="insight-value">{insight.spent}</span>
              <span className="insight-note">Invoices posted to the ledger</span>
            </div>
            <div className="insight-kpi">
              <span className="insight-label">Award to order</span>
              <span className="insight-value">
                {insight.awardToOrder === null
                  ? "—"
                  : `${insight.awardToOrder.toFixed(1)} d`}
              </span>
              <span className="insight-note">
                {insight.awardToOrderCount} order
                {insight.awardToOrderCount === 1 ? "" : "s"} measured
              </span>
            </div>
            <div className="insight-kpi">
              <span className="insight-label">Match exceptions</span>
              <span className="insight-value">{insight.exceptions}</span>
              <span className="insight-note">
                Invoices with a blocking variance
              </span>
            </div>
          </div>

          <div className="insight-grid">
            <Panel title="Committed by supplier">
              {insight.supplierRows.length === 0 ? (
                <Empty title="No open commitments">
                  Issued purchase orders appear here with the amount still
                  committed.
                </Empty>
              ) : (
                <div className="insight-bars">
                  {insight.supplierRows.map((row) => (
                    <div className="insight-bar-row" key={row.label}>
                      <div>
                        <span className="insight-bar-label">{row.label}</span>
                        <span className="insight-bar-track">
                          <span
                            className="insight-bar-fill"
                            style={{ width: `${(row.value / supplierMax) * 100}%` }}
                          />
                        </span>
                      </div>
                      <span className="insight-bar-value">{row.amount}</span>
                    </div>
                  ))}
                </div>
              )}
            </Panel>

            <Panel title="Invoice outcomes">
              {insight.outcomeRows.length === 0 ? (
                <Empty title="No invoices yet">
                  Match outcomes appear here once an invoice has been registered.
                </Empty>
              ) : (
                <div className="insight-bars">
                  {insight.outcomeRows.map((row) => (
                    <div className="insight-bar-row" key={row.label}>
                      <div>
                        <span className="insight-bar-label">{row.label}</span>
                        <span className="insight-bar-track">
                          <span
                            className="insight-bar-fill"
                            style={{ width: `${(row.count / outcomeMax) * 100}%` }}
                          />
                        </span>
                      </div>
                      <span className="insight-bar-value">{row.count}</span>
                    </div>
                  ))}
                </div>
              )}
            </Panel>

            <Panel title="Invoices posted by month">
              {insight.monthRows.every((row) => row.value === 0) ? (
                <Empty title="No postings in the last six months">
                  Postings appear here once an invoice has been approved and
                  posted.
                </Empty>
              ) : (
                <div className="insight-bars">
                  {insight.monthRows.map((row) => (
                    <div className="insight-bar-row" key={row.label}>
                      <div>
                        <span className="insight-bar-label">{row.label}</span>
                        <span className="insight-bar-track">
                          <span
                            className="insight-bar-fill"
                            style={{ width: `${monthMax ? (row.value / monthMax) * 100 : 0}%` }}
                          />
                        </span>
                      </div>
                      <span className="insight-bar-value">{row.value}</span>
                    </div>
                  ))}
                </div>
              )}
            </Panel>

            <Panel title="Cycle time">
              <div className="insight-cycle">
                <div>
                  <span className="insight-label">Award to order</span>
                  <span className="insight-value">
                    {insight.awardToOrder === null
                      ? "—"
                      : `${insight.awardToOrder.toFixed(1)} days`}
                  </span>
                  <span className="insight-note">
                    {insight.awardToOrderCount} order
                    {insight.awardToOrderCount === 1 ? "" : "s"}
                  </span>
                </div>
                <div>
                  <span className="insight-label">Invoice to post</span>
                  <span className="insight-value">
                    {insight.invoiceToPost === null
                      ? "—"
                      : `${insight.invoiceToPost.toFixed(1)} days`}
                  </span>
                  <span className="insight-note">
                    {insight.invoiceToPostCount} invoice
                    {insight.invoiceToPostCount === 1 ? "" : "s"}
                  </span>
                </div>
              </div>
              <p className="small muted" style={{ marginTop: 16 }}>
                Draft and rejected records are excluded. A missing date is not
                treated as zero.
              </p>
            </Panel>
          </div>
        </>
      )}
    </>
  );
}
