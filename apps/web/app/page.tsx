"use client";

import Link from "next/link";
import { useEffect, useState } from "react";

import { api, formatDate, formatMoney, sentence } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import type {
  Award,
  Invoice,
  PurchaseOrder,
  PurchaseRequest,
  RFQ,
} from "@/lib/types";
import { Empty, ErrorBox, Loading, Money, Stamp } from "@/components/ui";

type WorkItem = {
  kind: string;
  title: string;
  meta: string;
  href: string;
  status: string;
};

export default function DashboardPage() {
  const { me, can } = useAuth();
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [requests, setRequests] = useState<PurchaseRequest[]>([]);
  const [rfqs, setRfqs] = useState<RFQ[]>([]);
  const [awards, setAwards] = useState<Award[]>([]);
  const [orders, setOrders] = useState<PurchaseOrder[]>([]);
  const [invoices, setInvoices] = useState<Invoice[]>([]);

  useEffect(() => {
    let cancelled = false;
    async function load() {
      const [r, f, a, p, i] = await Promise.allSettled([
        can("request:read")
          ? api<{ requests: PurchaseRequest[] }>("/requests")
          : Promise.resolve({ requests: [] }),
        can("rfq:read") ? api<{ rfqs: RFQ[] }>("/rfqs") : Promise.resolve({ rfqs: [] }),
        can("comparison:read")
          ? api<{ awards: Award[] }>("/awards")
          : Promise.resolve({ awards: [] }),
        can("po:read")
          ? api<{ purchase_orders: PurchaseOrder[] }>("/purchase-orders")
          : Promise.resolve({ purchase_orders: [] }),
        can("invoice:read")
          ? api<{ invoices: Invoice[] }>("/invoices")
          : Promise.resolve({ invoices: [] }),
      ]);
      if (cancelled) return;
      if (r.status === "fulfilled") setRequests(r.value.requests);
      if (f.status === "fulfilled") setRfqs(f.value.rfqs);
      if (a.status === "fulfilled") setAwards(a.value.awards);
      if (p.status === "fulfilled") setOrders(p.value.purchase_orders);
      if (i.status === "fulfilled") setInvoices(i.value.invoices);
      const failures = [r, f, a, p, i].filter((x) => x.status === "rejected");
      setError(
        failures.length === 5
          ? "The API is not reachable. Start it on port 8000 and reload."
          : null,
      );
      setLoading(false);
    }
    load();
    return () => {
      cancelled = true;
    };
  }, []);

  const inReview = requests.filter((r) => r.status === "IN_REVIEW").length;
  const sourcing = requests.filter((r) =>
    ["APPROVED", "SOURCING"].includes(r.status),
  ).length;
  const openRfqs = rfqs.filter((r) => r.status === "OPEN").length;
  const awardsPending = awards.filter((a) => a.decision === "PENDING").length;
  const ordersInFlight = orders.filter((p) =>
    ["APPROVED", "ISSUED", "PARTIALLY_RECEIVED"].includes(p.status),
  ).length;
  const invoicesToSettle = invoices.filter((i) =>
    ["MATCHED", "APPROVED"].includes(i.status),
  ).length;

  const work: WorkItem[] = [
    ...requests
      .filter((r) => r.status === "IN_REVIEW")
      .map((r) => ({
        kind: "Request",
        title: r.title,
        meta: `${r.request_number} · ${formatMoney(r.total_estimate, r.currency)} estimate`,
        href: `/requests/${r.id}`,
        status: "Needs approval",
      })),
    ...awards
      .filter((a) => a.decision === "PENDING")
      .map((a) => ({
        kind: "Award",
        title: a.supplier_name ?? "Supplier award",
        meta: `${(a.rationale ?? "").slice(0, 90)}${(a.rationale ?? "").length > 90 ? "…" : ""}`,
        href: `/comparisons/${a.comparison_run_id}`,
        status: "Needs decision",
      })),
    ...invoices
      .filter((i) => i.status === "MATCHED")
      .map((i) => ({
        kind: "Invoice",
        title: i.invoice_number,
        meta: `${formatMoney(i.total, i.currency)} · matched, awaiting a decision`,
        href: `/invoices/${i.id}`,
        status: "Needs approval",
      })),
    ...invoices
      .filter((i) => i.status === "APPROVED")
      .map((i) => ({
        kind: "Invoice",
        title: i.invoice_number,
        meta: `${formatMoney(i.total, i.currency)} · approved, awaiting posting`,
        href: `/invoices/${i.id}`,
        status: "Ready to post",
      })),
    ...orders
      .filter((p) => ["ISSUED", "PARTIALLY_RECEIVED"].includes(p.status))
      .map((p) => ({
        kind: "Order",
        title: p.po_number,
        meta: `${formatMoney(p.grand_total, p.currency)} · ${sentence(p.status)}`,
        href: `/purchase-orders/${p.id}`,
        status: "Receipt due",
      })),
  ].slice(0, 8);

  const recent = [...requests]
    .sort((a, b) => b.created_at.localeCompare(a.created_at))
    .slice(0, 5);

  const hour = new Date().getHours();
  const greeting = hour < 12 ? "Good morning" : hour < 18 ? "Good afternoon" : "Good evening";

  return (
    <>
      <div className="clock-line">
        <div>
          <div className="eyebrow">Operations desk</div>
          <h1 className="greeting">
            {greeting}, <em>{(me?.user.display_name ?? "there").split(" ")[0]}</em>.
          </h1>
        </div>
        <div className="today">{formatDate(new Date().toISOString())}</div>
      </div>

      <ErrorBox message={error} />

      <div className="pipeline" aria-label="Procurement pipeline">
        <Link href="/requests" className="pipe-stage" data-busy={inReview > 0}>
          <span className="pipe-head">
            <span className="pipe-step">01 · Request</span>
            <span className="pipe-count">{inReview}</span>
          </span>
          <span className="pipe-label">Awaiting a decision</span>
        </Link>
        <Link href="/rfqs" className="pipe-stage" data-busy={(openRfqs || sourcing) > 0}>
          <span className="pipe-head">
            <span className="pipe-step">02 · Source</span>
            <span className="pipe-count">{openRfqs || sourcing}</span>
          </span>
          <span className="pipe-label">
            {openRfqs ? "RFQs open for quotes" : "Ready to source"}
          </span>
        </Link>
        <Link href="/awards" className="pipe-stage" data-busy={awardsPending > 0}>
          <span className="pipe-head">
            <span className="pipe-step">03 · Award</span>
            <span className="pipe-count">{awardsPending}</span>
          </span>
          <span className="pipe-label">Awaiting an approver</span>
        </Link>
        <Link href="/purchase-orders" className="pipe-stage" data-busy={ordersInFlight > 0}>
          <span className="pipe-head">
            <span className="pipe-step">04 · Receive</span>
            <span className="pipe-count">{ordersInFlight}</span>
          </span>
          <span className="pipe-label">Orders in delivery</span>
        </Link>
        <Link href="/invoices" className="pipe-stage" data-busy={invoicesToSettle > 0}>
          <span className="pipe-head">
            <span className="pipe-step">05 · Settle</span>
            <span className="pipe-count">{invoicesToSettle}</span>
          </span>
          <span className="pipe-label">Approve or post</span>
        </Link>
      </div>

      {loading ? (
        <Loading label="Assembling the working set…" />
      ) : (
        <div className="dash-grid">
          <div className="stack">
            <section className="panel">
              <header className="panel-head">
                <h2>Your working set</h2>
                <span className="small faint">Oldest decisions first</span>
              </header>
              <div className="panel-body">
                {work.length === 0 ? (
                  <Empty
                    title="The desk is clear"
                    action={
                      <Link className="btn btn-quiet" href="/requests/new">
                        Raise a request
                      </Link>
                    }
                  >
                    Nothing is waiting for a human. New requests, matched
                    invoices and proposed awards will appear here.
                  </Empty>
                ) : (
                  work.map((item, index) => (
                    <div className="work-item" key={`${item.kind}-${item.href}-${index}`}>
                      <div className="work-kind">{item.kind}</div>
                      <div>
                        <Link href={item.href}>
                          <strong>{item.title}</strong>
                        </Link>
                        <div className="meta">{item.meta}</div>
                      </div>
                      <span className="stamp warn">{item.status}</span>
                    </div>
                  ))
                )}
              </div>
            </section>

            <section className="panel">
              <header className="panel-head">
                <h2>Recent requests</h2>
                <Link className="link-more small" href="/requests">
                  All requests →
                </Link>
              </header>
              <div className="panel-body flush">
                {recent.length === 0 ? (
                  <Empty
                    title="No requests yet"
                    action={
                      <Link className="btn btn-primary" href="/requests/new">
                        Raise the first request
                      </Link>
                    }
                  >
                    A request is the only door into procurement. It carries the
                    budget, the specification and the hard constraints.
                  </Empty>
                ) : (
                  <table className="table table-recent">
                    <thead>
                      <tr>
                        <th>Request</th>
                        <th>Department</th>
                        <th>Required by</th>
                        <th className="right">Estimate</th>
                        <th>Status</th>
                      </tr>
                    </thead>
                    <tbody>
                      {recent.map((request) => (
                        <tr key={request.id}>
                          <td>
                            <Link href={`/requests/${request.id}`}>
                              {request.title}
                            </Link>
                            <div className="small faint mono">{request.request_number}</div>
                          </td>
                          <td>{request.department ?? "—"}</td>
                          <td>{formatDate(request.required_by)}</td>
                          <td className="right">
                            <Money
                              value={request.total_estimate}
                              currency={request.currency}
                            />
                          </td>
                          <td>
                            <Stamp status={request.status} />
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                )}
              </div>
            </section>
          </div>

          <aside className="stack">
            <section className="side-note">
              <h3>How this system decides</h3>
              <p>
                The order is deliberate. Price never rescues a supplier that
                fails a hard constraint, and no model gets a vote on an award.
              </p>
              <ul className="rule-list">
                <li>
                  <span className="tick">01</span>
                  <span>Mandatory requirements filter the field — unknown is not a pass.</span>
                </li>
                <li>
                  <span className="tick">02</span>
                  <span>Total cost of ownership compares what the company actually pays.</span>
                </li>
                <li>
                  <span className="tick">03</span>
                  <span>One person proposes an award; a different person decides it.</span>
                </li>
                <li>
                  <span className="tick">04</span>
                  <span>An invoice cannot post without a version-bound human approval.</span>
                </li>
                <li>
                  <span className="tick">05</span>
                  <span>Posting is idempotent; retries return the same journal.</span>
                </li>
              </ul>
            </section>

            <section className="side-note">
              <h3>Start here</h3>
              <p>
                The full path is request → shortlist → RFQ → comparison →
                award → order → receipt → invoice → ledger.
              </p>
              <div className="btn-row">
                <Link className="btn btn-sm" href="/requests/new">
                  Raise a request
                </Link>
                <Link className="btn btn-sm btn-quiet" href="/suppliers">
                  Supplier directory
                </Link>
              </div>
            </section>
          </aside>
        </div>
      )}
    </>
  );
}
