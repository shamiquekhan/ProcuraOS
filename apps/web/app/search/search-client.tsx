"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";

import { api, formatDate, formatMoney } from "@/lib/api";
import { Empty, ErrorBox, Loading, PageHead, Panel, Stamp } from "@/components/ui";

type SearchResult = {
  type: "request" | "supplier" | "rfq" | "award" | "purchase_order" | "invoice";
  id: string;
  title: string;
  subtitle: string | null;
  status: string | null;
  created_at: string | null;
  amount: string | null;
  currency: string | null;
};

const TYPE_LABEL: Record<SearchResult["type"], string> = {
  request: "Request",
  supplier: "Supplier",
  rfq: "RFQ",
  award: "Award",
  purchase_order: "Purchase order",
  invoice: "Invoice",
};

function hrefFor(result: SearchResult): string {
  switch (result.type) {
    case "request":
      return `/requests/${result.id}`;
    case "supplier":
      return `/suppliers/${result.id}`;
    case "rfq":
      return `/rfqs/${result.id}`;
    case "award":
      return `/comparisons/${result.id}`;
    case "purchase_order":
      return `/purchase-orders/${result.id}`;
    case "invoice":
      return `/invoices/${result.id}`;
    default:
      return "/";
  }
}

export default function SearchClient({ initialQuery }: { initialQuery: string }) {
  const router = useRouter();
  const [query, setQuery] = useState(initialQuery);
  const [submitted, setSubmitted] = useState(initialQuery);
  const [results, setResults] = useState<SearchResult[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    setQuery(initialQuery);
    setSubmitted(initialQuery);
  }, [initialQuery]);

  useEffect(() => {
    const term = submitted.trim();
    if (term.length < 2) {
      setResults([]);
      setError(null);
      setLoading(false);
      return;
    }

    let cancelled = false;
    setLoading(true);
    setError(null);
    api<{ results: SearchResult[] }>(`/search?q=${encodeURIComponent(term)}`)
      .then((payload) => {
        if (!cancelled) setResults(payload.results);
      })
      .catch((caught) => {
        if (!cancelled) {
          setError(caught instanceof Error ? caught.message : "Search failed");
          setResults([]);
        }
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });

    return () => {
      cancelled = true;
    };
  }, [submitted]);

  function submit(event: React.FormEvent) {
    event.preventDefault();
    const term = query.trim();
    if (term.length < 2) {
      setSubmitted("");
      return;
    }
    router.push(`/search?q=${encodeURIComponent(term)}`);
  }

  const term = submitted.trim();
  const grouped = results.reduce<Record<string, number>>((acc, row) => {
    acc[row.type] = (acc[row.type] ?? 0) + 1;
    return acc;
  }, {});

  return (
    <>
      <PageHead
        eyebrow="Lookup"
        title="Search"
        sub="Find a request, supplier, RFQ, award, order or invoice. Results never cross the organisation or your permissions."
      />

      <form className="filter-bar" onSubmit={submit} role="search">
        <input
          className="input search"
          value={query}
          onChange={(event) => setQuery(event.target.value)}
          placeholder="Search by number, title, supplier or department"
          aria-label="Search the procurement record"
          autoFocus
        />
        <button className="btn btn-primary" type="submit">
          Search
        </button>
      </form>

      <ErrorBox message={error} />

      {loading ? (
        <Loading label="Reading matching records…" />
      ) : term.length < 2 ? (
        <Panel title="Start with two characters">
          <Empty title="Search the record">
            A request number, a supplier name, an invoice number or a department is
            enough. Results appear in one list, newest first.
          </Empty>
        </Panel>
      ) : results.length === 0 ? (
        <Panel title="No matches">
          <Empty title="Nothing matches">
            No record you can read contains “{term}”. Try a shorter term or a
            different number.
          </Empty>
        </Panel>
      ) : (
        <Panel
          title={`${results.length} result${results.length === 1 ? "" : "s"}`}
          aside={
            <span className="small faint">
              {Object.entries(grouped)
                .map(([type, count]) => `${count} ${TYPE_LABEL[type as SearchResult["type"]].toLowerCase()}`)
                .join(" · ")}
            </span>
          }
          flush
        >
          <table className="table">
            <thead>
              <tr>
                <th>Type</th>
                <th>Record</th>
                <th>Detail</th>
                <th>Status</th>
              </tr>
            </thead>
            <tbody>
              {results.map((result) => (
                <tr key={`${result.type}-${result.id}`}>
                  <td className="small">{TYPE_LABEL[result.type]}</td>
                  <td>
                    <Link href={hrefFor(result)}>{result.title}</Link>
                    {result.subtitle ? (
                      <div className="small faint">{result.subtitle}</div>
                    ) : null}
                  </td>
                  <td className="small">
                    {result.created_at ? formatDate(result.created_at) : "—"}
                    {result.amount ? (
                      <div className="small faint">
                        {formatMoney(result.amount, result.currency ?? "USD")}
                      </div>
                    ) : null}
                  </td>
                  <td>
                    <Stamp status={result.status} />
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
