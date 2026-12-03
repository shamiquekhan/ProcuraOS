"use client";

import Link from "next/link";
import { useEffect, useState } from "react";

import { api, formatDate, matchLabel } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import type { CsvColumn } from "@/lib/csv";
import type { Invoice, Supplier } from "@/lib/types";
import {
  Empty,
  ErrorBox,
  ExportButton,
  Loading,
  Money,
  PageHead,
  Stamp,
} from "@/components/ui";

export default function InvoicesPage() {
  const { can } = useAuth();
  const [invoices, setInvoices] = useState<Invoice[]>([]);
  const [suppliers, setSuppliers] = useState<Supplier[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    Promise.all([
      api<{ invoices: Invoice[] }>("/invoices"),
      api<{ suppliers: Supplier[] }>("/suppliers").catch(() => ({ suppliers: [] })),
    ])
      .then(([invoicePayload, supplierPayload]) => {
        setInvoices(invoicePayload.invoices);
        setSuppliers(supplierPayload.suppliers);
      })
      .catch((caught) => setError(caught instanceof Error ? caught.message : "Failed to load"))
      .finally(() => setLoading(false));
  }, []);

  const supplierName = (id: string) =>
    suppliers.find((supplier) => supplier.id === id)?.legal_name ?? id.slice(0, 8);

  const exportColumns: CsvColumn<Invoice>[] = [
    { header: "Invoice", value: (row) => row.invoice_number },
    { header: "Supplier", value: (row) => supplierName(row.supplier_id) },
    { header: "Status", value: (row) => row.status },
    { header: "Invoice date", value: (row) => row.invoice_date },
    { header: "Due date", value: (row) => row.due_date },
    { header: "Currency", value: (row) => row.currency },
    { header: "Subtotal", value: (row) => row.subtotal },
    { header: "Tax", value: (row) => row.tax_total },
    { header: "Total", value: (row) => row.total },
    {
      header: "Match",
      value: (row) => (row.matches[0] ? matchLabel(row.matches[0].match_type) : "Not matched"),
    },
  ];

  return (
    <>
      <PageHead
        eyebrow="Payables"
        title="Invoices"
        sub="An invoice is a claim against a commitment. It is matched to the order and the receipt before a human approves it, and only then can it reach the ledger."
        actions={
          <>
            <ExportButton name="invoices" columns={exportColumns} rows={invoices} />
            {can("invoice:upload") ? (
              <Link className="btn btn-primary" href="/invoices/new">
                Register invoice
              </Link>
            ) : null}
          </>
        }
      />

      <ErrorBox message={error} />

      {loading ? (
        <Loading />
      ) : (
        <div className="panel">
          <div className="panel-body flush">
            {invoices.length === 0 ? (
              <Empty
                title="No invoices"
                action={
                  can("invoice:upload") ? (
                    <Link className="btn btn-primary" href="/invoices/new">
                      Register the first invoice
                    </Link>
                  ) : null
                }
              >
                Invoices arrive after goods do. Matching compares them to the
                order and the receipt, line by line.
              </Empty>
            ) : (
              <table className="table table-invoices">
                <thead>
                  <tr>
                    <th>Invoice</th>
                    <th>Supplier</th>
                    <th>Status</th>
                    <th>Date</th>
                    <th>Due</th>
                    <th className="right">Total</th>
                  </tr>
                </thead>
                <tbody>
                  {invoices.map((invoice) => (
                    <tr key={invoice.id}>
                      <td>
                        <Link href={`/invoices/${invoice.id}`}>{invoice.invoice_number}</Link>
                        <div className="small faint">
                          {invoice.matches.length > 0
                            ? matchLabel(invoice.matches[0].match_type)
                            : "Not matched"}
                        </div>
                      </td>
                      <td>{supplierName(invoice.supplier_id)}</td>
                      <td>
                        <Stamp status={invoice.status} />
                      </td>
                      <td>{formatDate(invoice.invoice_date)}</td>
                      <td>{formatDate(invoice.due_date)}</td>
                      <td className="right">
                        <Money value={invoice.total} currency={invoice.currency} />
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
