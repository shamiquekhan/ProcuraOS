"use client";

import Link from "next/link";
import { useEffect, useState } from "react";

import { api, formatDate, sentence } from "@/lib/api";
import type { CsvColumn } from "@/lib/csv";
import type { PurchaseOrder, Supplier } from "@/lib/types";
import {
  Empty,
  ErrorBox,
  ExportButton,
  Loading,
  Money,
  PageHead,
  Stamp,
} from "@/components/ui";

export default function PurchaseOrdersPage() {
  const [orders, setOrders] = useState<PurchaseOrder[]>([]);
  const [suppliers, setSuppliers] = useState<Supplier[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    Promise.all([
      api<{ purchase_orders: PurchaseOrder[] }>("/purchase-orders"),
      api<{ suppliers: Supplier[] }>("/suppliers").catch(() => ({ suppliers: [] })),
    ])
      .then(([orderPayload, supplierPayload]) => {
        setOrders(orderPayload.purchase_orders);
        setSuppliers(supplierPayload.suppliers);
      })
      .catch((caught) => setError(caught instanceof Error ? caught.message : "Failed to load"))
      .finally(() => setLoading(false));
  }, []);

  const supplierName = (id: string) =>
    suppliers.find((supplier) => supplier.id === id)?.legal_name ?? id.slice(0, 8);

  const exportColumns: CsvColumn<PurchaseOrder>[] = [
    { header: "Order", value: (row) => row.po_number },
    { header: "Supplier", value: (row) => supplierName(row.supplier_id) },
    { header: "Status", value: (row) => sentence(row.status) },
    { header: "Expected delivery", value: (row) => row.expected_delivery },
    { header: "Terms", value: (row) => row.payment_terms },
    { header: "Currency", value: (row) => row.currency },
    { header: "Grand total", value: (row) => row.grand_total },
    { header: "Created", value: (row) => row.created_at },
  ];

  return (
    <>
      <PageHead
        eyebrow="Commitments"
        title="Purchase orders"
        sub="A purchase order is the company's commitment, created only from an award a human approved. Receipts are recorded against the same lines."
        actions={
          <ExportButton name="purchase-orders" columns={exportColumns} rows={orders} />
        }
      />

      <ErrorBox message={error} />

      {loading ? (
        <Loading />
      ) : (
        <div className="panel">
          <div className="panel-body flush">
            {orders.length === 0 ? (
              <Empty
                title="No purchase orders"
                action={
                  <Link className="btn btn-quiet" href="/awards">
                    Open award decisions
                  </Link>
                }
              >
                An approved award is the only route to a purchase order.
              </Empty>
            ) : (
              <table className="table table-orders">
                <thead>
                  <tr>
                    <th>Order</th>
                    <th>Status</th>
                    <th>Expected delivery</th>
                    <th>Terms</th>
                    <th className="right">Grand total</th>
                  </tr>
                </thead>
                <tbody>
                  {orders.map((order) => (
                    <tr key={order.id}>
                      <td>
                        <Link href={`/purchase-orders/${order.id}`}>{order.po_number}</Link>
                        <div className="small faint">
                          {supplierName(order.supplier_id)}
                        </div>
                      </td>
                      <td>
                        <Stamp status={order.status} />
                      </td>
                      <td>{formatDate(order.expected_delivery)}</td>
                      <td>{order.payment_terms ?? "—"}</td>
                      <td className="right">
                        <Money value={order.grand_total} currency={order.currency} />
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </div>
        </div>
      )}
    </>
  );
}
