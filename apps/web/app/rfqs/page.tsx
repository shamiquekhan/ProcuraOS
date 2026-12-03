"use client";

import Link from "next/link";
import { useEffect, useMemo, useState } from "react";

import { api, formatDateTime } from "@/lib/api";
import type { CsvColumn } from "@/lib/csv";
import type { RFQ } from "@/lib/types";
import {
  Empty,
  ErrorBox,
  ExportButton,
  Loading,
  PageHead,
  Stamp,
} from "@/components/ui";

export default function RfqListPage() {
  const [rfqs, setRfqs] = useState<RFQ[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [filter, setFilter] = useState("");

  useEffect(() => {
    api<{ rfqs: RFQ[] }>("/rfqs")
      .then((payload) => setRfqs(payload.rfqs))
      .catch((caught) => setError(caught instanceof Error ? caught.message : "Failed to load"))
      .finally(() => setLoading(false));
  }, []);

  const visible = useMemo(
    () => (filter ? rfqs.filter((rfq) => rfq.status === filter) : rfqs),
    [rfqs, filter],
  );

  const statuses = useMemo(
    () => Array.from(new Set(rfqs.map((rfq) => rfq.status))),
    [rfqs],
  );

  const exportColumns: CsvColumn<RFQ>[] = [
    { header: "RFQ", value: (row) => row.rfq_number },
    { header: "Status", value: (row) => row.status },
    { header: "Deadline", value: (row) => row.response_deadline },
    { header: "Currency", value: (row) => row.currency },
    { header: "Invited", value: (row) => row.invitations.length },
    { header: "Created", value: (row) => row.created_at },
  ];

  return (
    <>
      <PageHead
        eyebrow="Sourcing"
        title="Requests for quotation"
        sub="An RFQ fixes what each invited supplier is quoting against. Offers are recorded as evidence, not as a winner."
        actions={<ExportButton name="rfqs" columns={exportColumns} rows={visible} />}
      />

      <ErrorBox message={error} />

      <div className="filter-bar">
        <div className="segmented" role="tablist" aria-label="Filter by status">
          <button
            type="button"
            className={filter === "" ? "active" : undefined}
            onClick={() => setFilter("")}
          >
            All <span>{rfqs.length}</span>
          </button>
          {statuses.map((status) => (
            <button
              key={status}
              type="button"
              className={filter === status ? "active" : undefined}
              onClick={() => setFilter(status)}
            >
              {status.charAt(0) + status.slice(1).toLowerCase()}
              <span>{rfqs.filter((rfq) => rfq.status === status).length}</span>
            </button>
          ))}
        </div>
      </div>

      {loading ? (
        <Loading />
      ) : (
        <div className="panel">
          <div className="panel-body flush">
            {visible.length === 0 ? (
              <Empty
                title={rfqs.length === 0 ? "No RFQs yet" : "Nothing in this state"}
                action={
                  rfqs.length === 0 ? (
                    <Link className="btn btn-primary" href="/requests">
                      Open an approved request
                    </Link>
                  ) : null
                }
              >
                {rfqs.length === 0
                  ? "RFQs are created from an approved request after supplier discovery."
                  : "Try another status."}
              </Empty>
            ) : (
              <table className="table table-rfqs">
                <thead>
                  <tr>
                    <th>RFQ</th>
                    <th>Deadline</th>
                    <th>Invited</th>
                    <th>Status</th>
                    <th>Created</th>
                  </tr>
                </thead>
                <tbody>
                  {visible.map((rfq) => (
                    <tr key={rfq.id}>
                      <td>
                        <Link href={`/rfqs/${rfq.id}`}>{rfq.rfq_number}</Link>
                        <div className="small faint">
                          {rfq.specification_snapshot?.title ?? rfq.request_id.slice(0, 8)}
                        </div>
                      </td>
                      <td>{formatDateTime(rfq.response_deadline)}</td>
                      <td className="num">{rfq.invitations.length}</td>
                      <td>
                        <Stamp status={rfq.status} />
                      </td>
                      <td>{formatDateTime(rfq.created_at)}</td>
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
