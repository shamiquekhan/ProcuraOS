"use client";

import Link from "next/link";
import { useEffect, useMemo, useState } from "react";

import { api, formatDate, sentence } from "@/lib/api";
import type { CsvColumn } from "@/lib/csv";
import type { PurchaseRequest } from "@/lib/types";
import {
  Empty,
  ErrorBox,
  ExportButton,
  Loading,
  Money,
  PageHead,
  Stamp,
} from "@/components/ui";

const REQUEST_EXPORT: CsvColumn<PurchaseRequest>[] = [
  { header: "Request", value: (row) => row.request_number },
  { header: "Title", value: (row) => row.title },
  { header: "Status", value: (row) => sentence(row.status) },
  { header: "Department", value: (row) => row.department },
  { header: "Required by", value: (row) => row.required_by },
  { header: "Currency", value: (row) => row.currency },
  { header: "Estimate", value: (row) => row.total_estimate },
  { header: "Lines", value: (row) => row.lines.length },
  { header: "Justification", value: (row) => row.justification },
];

const FILTERS = [
  { label: "All", value: "" },
  { label: "Draft", value: "DRAFT" },
  { label: "In review", value: "IN_REVIEW" },
  { label: "Approved", value: "APPROVED" },
  { label: "Sourcing", value: "SOURCING" },
  { label: "Ordered", value: "ORDERED" },
];

export default function RequestsPage() {
  const [requests, setRequests] = useState<PurchaseRequest[]>([]);
  const [filter, setFilter] = useState("");
  const [query, setQuery] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api<{ requests: PurchaseRequest[] }>("/requests")
      .then((payload) => setRequests(payload.requests))
      .catch((caught) => setError(caught instanceof Error ? caught.message : "Failed to load"))
      .finally(() => setLoading(false));
  }, []);

  const visible = useMemo(() => {
    const needle = query.trim().toLowerCase();
    return requests.filter((request) => {
      if (filter && request.status !== filter) return false;
      if (!needle) return true;
      return (
        request.title.toLowerCase().includes(needle) ||
        request.request_number.toLowerCase().includes(needle) ||
        (request.department ?? "").toLowerCase().includes(needle)
      );
    });
  }, [requests, filter, query]);

  return (
    <>
      <PageHead
        eyebrow="Demand"
        title="Purchase requests"
        sub="Every purchase starts as a stated need with a budget, a specification and the constraints a supplier must actually meet."
        actions={
          <>
            <ExportButton
              name="requests"
              columns={REQUEST_EXPORT}
              rows={visible}
            />
            <Link className="btn btn-primary" href="/requests/new">
              Raise a request
            </Link>
          </>
        }
      />

      <ErrorBox message={error} />

      <div className="filter-bar">
        <div className="segmented" role="tablist" aria-label="Filter by status">
          {FILTERS.map((item) => (
            <button
              key={item.value || "all"}
              type="button"
              className={filter === item.value ? "active" : undefined}
              onClick={() => setFilter(item.value)}
            >
              {item.label}
              <span>
                {item.value
                  ? requests.filter((r) => r.status === item.value).length
                  : requests.length}
              </span>
            </button>
          ))}
        </div>
        <input
          className="input search"
          placeholder="Search title, number or department"
          value={query}
          onChange={(event) => setQuery(event.target.value)}
          aria-label="Search requests"
        />
      </div>

      {loading ? (
        <Loading />
      ) : (
        <div className="panel">
          <div className="panel-body flush">
            {visible.length === 0 ? (
              <Empty
                title={requests.length === 0 ? "No requests yet" : "Nothing matches"}
                action={
                  requests.length === 0 ? (
                    <Link className="btn btn-primary" href="/requests/new">
                      Raise the first request
                    </Link>
                  ) : null
                }
              >
                {requests.length === 0
                  ? "Start with the need, not the supplier. The request carries the mandate to buy."
                  : "Try a different status filter or search term."}
              </Empty>
            ) : (
              <table className="table table-requests">
                <thead>
                  <tr>
                    <th>Request</th>
                    <th>Status</th>
                    <th>Department</th>
                    <th>Required by</th>
                    <th className="right">Estimate</th>
                    <th className="right">Lines</th>
                  </tr>
                </thead>
                <tbody>
                  {visible.map((request) => (
                    <tr key={request.id}>
                      <td>
                        <Link href={`/requests/${request.id}`}>{request.title}</Link>
                        <div className="small faint mono">{request.request_number}</div>
                      </td>
                      <td>
                        <Stamp status={request.status} />
                      </td>
                      <td>{request.department ?? "—"}</td>
                      <td>{formatDate(request.required_by)}</td>
                      <td className="right">
                        <Money value={request.total_estimate} currency={request.currency} />
                      </td>
                      <td className="right num">{request.lines.length}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </div>
        </div>
      )}

      <p className="small faint" style={{ marginTop: 14 }}>
        {visible.length} of {requests.length} requests · {sentence("status")} shows where
        the record sits, not what someone last clicked.
      </p>
    </>
  );
}
