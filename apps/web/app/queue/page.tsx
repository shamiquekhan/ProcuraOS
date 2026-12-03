"use client";

import Link from "next/link";
import { useEffect, useMemo, useState } from "react";

import { api } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import type { Award, Invoice, PurchaseOrder, PurchaseRequest, Supplier } from "@/lib/types";
import {
  Empty,
  ErrorBox,
  Loading,
  PageHead,
  Panel,
  Stamp,
} from "@/components/ui";

type QueueItem = {
  next: string;
  href: string;
  title: string;
  subtitle: string;
  context: string;
  opened: string | null;
  status: string;
};

export default function QueuePage() {
  const { me, can } = useAuth();
  const [requests, setRequests] = useState<PurchaseRequest[]>([]);
  const [awards, setAwards] = useState<Award[]>([]);
  const [orders, setOrders] = useState<PurchaseOrder[]>([]);
  const [invoices, setInvoices] = useState<Invoice[]>([]);
  const [suppliers, setSuppliers] = useState<Supplier[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const canRequest = can("request:decide");
  const canAward = can("award:decide") && can("rfq:read");
  const canReceive = can("receipt:create") && can("po:read");
  const canInvoice = can("invoice:decide") || can("ledger:post");
  const hasQueue = canRequest || canAward || canReceive || canInvoice;

  useEffect(() => {
    if (!me || !hasQueue) {
      setLoading(false);
      return;
    }

    let cancelled = false;
    const tasks: Promise<unknown>[] = [
      canRequest ? api<{ requests: PurchaseRequest[] }>("/requests").then((p) => setRequests(p.requests)) : Promise.resolve(),
      canAward ? api<{ awards: Award[] }>("/awards").then((p) => setAwards(p.awards)) : Promise.resolve(),
      canReceive ? api<{ purchase_orders: PurchaseOrder[] }>("/purchase-orders").then((p) => setOrders(p.purchase_orders)) : Promise.resolve(),
      canInvoice ? api<{ invoices: Invoice[] }>("/invoices").then((p) => setInvoices(p.invoices)) : Promise.resolve(),
      can("supplier:read")
        ? api<{ suppliers: Supplier[] }>("/suppliers").then((p) => setSuppliers(p.suppliers))
        : Promise.resolve(),
    ];

    Promise.allSettled(tasks).then((results) => {
      if (cancelled) return;
      const failed = results.find((result) => result.status === "rejected");
      if (failed && failed.status === "rejected") {
        setError(
          failed.reason instanceof Error ? failed.reason.message : "Failed to load your queue",
        );
      }
      setLoading(false);
    });

    return () => {
      cancelled = true;
    };
  }, [me, canRequest, canAward, canReceive, canInvoice, hasQueue, can]);

  const supplierName = (id: string) =>
    suppliers.find((supplier) => supplier.id === id)?.legal_name ?? id.slice(0, 8);

  const items = useMemo(() => {
    if (!me) return [] as QueueItem[];
    const rows: QueueItem[] = [];

    if (canRequest) {
      for (const request of requests) {
        if (request.status !== "IN_REVIEW" || request.requester_id === me.user.id) continue;
        rows.push({
          next: "Approve request",
          href: `/requests/${request.id}`,
          title: request.title,
          subtitle: request.request_number,
          context: request.department ?? "No department",
          opened: request.created_at,
          status: request.status,
        });
      }
    }

    if (canAward) {
      for (const award of awards) {
        if (award.decision !== "PENDING") continue;
        rows.push({
          next: "Decide award",
          href: `/comparisons/${award.comparison_run_id}`,
          title: award.supplier_name ?? "Award decision",
          subtitle: `Comparison ${award.comparison_run_id.slice(0, 8)}`,
          context: "Award decision",
          opened: award.created_at,
          status: award.decision,
        });
      }
    }

    if (canReceive) {
      for (const order of orders) {
        if (!["ISSUED", "PARTIALLY_RECEIVED"].includes(order.status)) continue;
        rows.push({
          next: "Record receipt",
          href: `/purchase-orders/${order.id}`,
          title: order.po_number,
          subtitle: supplierName(order.supplier_id),
          context: "Purchase order",
          opened: order.created_at,
          status: order.status,
        });
      }
    }

    if (can("invoice:decide")) {
      for (const invoice of invoices) {
        if (!["MATCHED", "PENDING_APPROVAL"].includes(invoice.status)) continue;
        rows.push({
          next: "Approve invoice",
          href: `/invoices/${invoice.id}`,
          title: invoice.invoice_number,
          subtitle: supplierName(invoice.supplier_id),
          context: "Invoice",
          opened: invoice.created_at,
          status: invoice.status,
        });
      }
    }

    if (can("ledger:post")) {
      for (const invoice of invoices) {
        if (invoice.status !== "APPROVED") continue;
        rows.push({
          next: "Post invoice",
          href: `/invoices/${invoice.id}`,
          title: invoice.invoice_number,
          subtitle: supplierName(invoice.supplier_id),
          context: "Invoice",
          opened: invoice.created_at,
          status: invoice.status,
        });
      }
    }

    return rows.sort((a, b) => {
      const left = a.opened ? new Date(a.opened).getTime() : 0;
      const right = b.opened ? new Date(b.opened).getTime() : 0;
      return left - right;
    });
  }, [me, canRequest, canAward, canReceive, awards, orders, invoices, requests, suppliers]);

  return (
    <>
      <PageHead
        eyebrow="Work"
        title="Your queue"
        sub="Only the records your role can approve, receive or post. Oldest first."
        actions={
          <span className="small faint">
            {items.length} item{items.length === 1 ? "" : "s"}
          </span>
        }
      />

      <ErrorBox message={error} />

      {loading ? (
        <Loading label="Reading your queue…" />
      ) : !hasQueue ? (
        <Panel title="No queue for this role">
          <Empty title="Nothing to action">
            This role can read the record but does not hold an approval, receipt
            or posting permission. The organisation overview shows the wider
            desk.
          </Empty>
        </Panel>
      ) : items.length === 0 ? (
        <Panel>
          <Empty title="Your queue is clear">
            Nothing is waiting for you. New requests, awards, deliveries and
            invoices will appear here when your decision is the next step.
          </Empty>
        </Panel>
      ) : (
        <Panel
          title="Waiting on you"
          aside={<span className="small faint">Oldest first</span>}
          flush
        >
          <table className="table queue-table">
            <thead>
              <tr>
                <th>Next step</th>
                <th>Record</th>
                <th>Context</th>
                <th>Opened</th>
                <th>Status</th>
              </tr>
            </thead>
            <tbody>
              {items.map((item) => (
                <tr key={`${item.href}-${item.next}`}>
                  <td>{item.next}</td>
                  <td>
                    <Link href={item.href}>{item.title}</Link>
                    <div className="small faint">{item.subtitle}</div>
                  </td>
                  <td>{item.context}</td>
                  <td>{item.opened ? new Date(item.opened).toLocaleDateString("en-GB", {
                    day: "2-digit",
                    month: "short",
                    year: "numeric",
                  }) : "—"}</td>
                  <td>
                    <Stamp status={item.status} />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </Panel>
      )}
    </>
  );
}
