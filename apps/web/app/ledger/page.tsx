"use client";

import Link from "next/link";
import { useEffect, useMemo, useState } from "react";

import { api, formatDateTime } from "@/lib/api";
import type { CsvColumn } from "@/lib/csv";
import type { LedgerEntry } from "@/lib/types";
import {
  Empty,
  ErrorBox,
  ExportButton,
  Loading,
  Money,
  PageHead,
  Panel,
} from "@/components/ui";

type TrialRow = {
  account_code: string;
  currency: string;
  debit: string;
  credit: string;
  balance: string;
};

export default function LedgerPage() {
  const [entries, setEntries] = useState<LedgerEntry[]>([]);
  const [trial, setTrial] = useState<TrialRow[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    Promise.all([
      api<{ entries: LedgerEntry[] }>("/ledger"),
      api<{ accounts: TrialRow[] }>("/ledger/trial-balance"),
    ])
      .then(([entryPayload, trialPayload]) => {
        setEntries(entryPayload.entries);
        setTrial(trialPayload.accounts);
      })
      .catch((caught) => setError(caught instanceof Error ? caught.message : "Failed to load"))
      .finally(() => setLoading(false));
  }, []);

  const trialColumns: CsvColumn<TrialRow>[] = [
    { header: "Account", value: (row) => row.account_code },
    { header: "Currency", value: (row) => row.currency },
    { header: "Debit", value: (row) => row.debit },
    { header: "Credit", value: (row) => row.credit },
    { header: "Balance", value: (row) => row.balance },
  ];

  const entryColumns: CsvColumn<LedgerEntry>[] = [
    { header: "Posted", value: (row) => row.posted_at },
    { header: "Reference", value: (row) => row.posting_reference },
    { header: "Account", value: (row) => row.account_code },
    { header: "Description", value: (row) => row.description },
    { header: "Debit", value: (row) => row.debit },
    { header: "Credit", value: (row) => row.credit },
    { header: "Currency", value: (row) => row.currency },
    { header: "Invoice id", value: (row) => row.invoice_id },
  ];

  const totals = useMemo(() => {
    const debit = entries.reduce((sum, entry) => sum + Number(entry.debit), 0);
    const credit = entries.reduce((sum, entry) => sum + Number(entry.credit), 0);
    return { debit, credit };
  }, [entries]);

  return (
    <>
      <PageHead
        eyebrow="Books"
        title="General ledger"
        sub="Only approved invoices reach this page. Each posting is immutable, balanced and idempotent; a retry returns the same journal instead of adding another."
        actions={
          <>
            <ExportButton name="trial-balance" columns={trialColumns} rows={trial} />
            <ExportButton name="ledger" columns={entryColumns} rows={entries} />
          </>
        }
      />

      <ErrorBox message={error} />

      {loading ? (
        <Loading />
      ) : (
        <div className="stack">
          <Panel
            title="Trial balance"
            aside={
              <span className="small faint">
                {entries.length} journal line{entries.length === 1 ? "" : "s"}
              </span>
            }
          >
            {trial.length === 0 ? (
              <Empty title="No postings yet">
                Approve and post an invoice to open the ledger. Debits and
                credits will be shown here by account.
              </Empty>
            ) : (
              <table className="table">
                <thead>
                  <tr>
                    <th>Account</th>
                    <th>Currency</th>
                    <th className="right">Debit</th>
                    <th className="right">Credit</th>
                    <th className="right">Balance</th>
                  </tr>
                </thead>
                <tbody>
                  {trial.map((row) => (
                    <tr key={`${row.account_code}-${row.currency}`}>
                      <td className="mono">{row.account_code}</td>
                      <td>{row.currency}</td>
                      <td className="right">
                        <Money value={row.debit} currency={row.currency} />
                      </td>
                      <td className="right">
                        <Money value={row.credit} currency={row.currency} />
                      </td>
                      <td className="right">
                        <Money value={row.balance} currency={row.currency} />
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
            {trial.length > 0 ? (
              <p className="small faint" style={{ marginTop: 10 }}>
                A negative balance in the payable account (2000) is the amount
                owed to suppliers. Debits equal credits across the journal.
              </p>
            ) : null}
          </Panel>

          <Panel title="Journal entries" flush>
            {entries.length === 0 ? (
              <Empty title="The journal is empty" />
            ) : (
              <table className="table">
                <thead>
                  <tr>
                    <th>Posted</th>
                    <th>Reference</th>
                    <th>Account</th>
                    <th>Description</th>
                    <th className="right">Debit</th>
                    <th className="right">Credit</th>
                    <th>Invoice</th>
                  </tr>
                </thead>
                <tbody>
                  {entries.map((entry) => (
                    <tr key={entry.id}>
                      <td>{formatDateTime(entry.posted_at)}</td>
                      <td className="mono small">{entry.posting_reference}</td>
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
                      <td>
                        <Link href={`/invoices/${entry.invoice_id}`} className="small">
                          Open
                        </Link>
                      </td>
                    </tr>
                  ))}
                </tbody>
                <tfoot>
                  <tr>
                    <td colSpan={4} className="right">
                      Journal total
                    </td>
                    <td className="right">
                      <Money value={totals.debit.toFixed(2)} />
                    </td>
                    <td className="right">
                      <Money value={totals.credit.toFixed(2)} />
                    </td>
                    <td />
                  </tr>
                </tfoot>
              </table>
            )}
          </Panel>
        </div>
      )}
    </>
  );
}
