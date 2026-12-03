"use client";

import Link from "next/link";
import { useEffect, useState } from "react";

import { api, formatDateTime } from "@/lib/api";
import type { CsvColumn } from "@/lib/csv";
import type { Award } from "@/lib/types";
import {
  Empty,
  ErrorBox,
  ExportButton,
  Loading,
  PageHead,
  Stamp,
} from "@/components/ui";

export default function AwardsPage() {
  const [awards, setAwards] = useState<Award[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api<{ awards: Award[] }>("/awards")
      .then((payload) => setAwards(payload.awards))
      .catch((caught) => setError(caught instanceof Error ? caught.message : "Failed to load"))
      .finally(() => setLoading(false));
  }, []);

  const pending = awards.filter((award) => award.decision === "PENDING");

  const exportColumns: CsvColumn<Award>[] = [
    { header: "Supplier", value: (row) => row.supplier_name },
    { header: "Decision", value: (row) => row.decision },
    { header: "Version", value: (row) => row.version },
    { header: "Proposed", value: (row) => row.created_at },
    { header: "Decided", value: (row) => row.decided_at },
    { header: "Rationale", value: (row) => row.rationale },
    { header: "Decision reason", value: (row) => row.decision_reason },
    { header: "Comparison run", value: (row) => row.comparison_run_id },
  ];

  return (
    <>
      <PageHead
        eyebrow="Decisions"
        title="Award decisions"
        sub="A proposal is not an award. Each record names the proposer, the decision-maker, the exact comparison run and the reason."
        actions={<ExportButton name="awards" columns={exportColumns} rows={awards} />}
      />

      <ErrorBox message={error} />

      {!loading && pending.length > 0 ? (
        <div className="callout" style={{ marginBottom: 20 }}>
          <strong>{pending.length} award{pending.length === 1 ? "" : "s"} awaiting a decision.</strong>
          <span>
            Open the comparison to review the economic case. You cannot approve
            an award you proposed yourself.
          </span>
        </div>
      ) : null}

      {loading ? (
        <Loading />
      ) : (
        <div className="panel">
          <div className="panel-body flush">
            {awards.length === 0 ? (
              <Empty
                title="No award decisions yet"
                action={
                  <Link className="btn btn-quiet" href="/rfqs">
                    Open an RFQ
                  </Link>
                }
              >
                Awards begin with a completed comparison of validated quotes.
              </Empty>
            ) : (
              <table className="table table-awards">
                <thead>
                  <tr>
                    <th>Supplier</th>
                    <th>Decision</th>
                    <th>Proposed</th>
                    <th>Decided</th>
                    <th>Rationale</th>
                  </tr>
                </thead>
                <tbody>
                  {awards.map((award) => (
                    <tr key={award.id}>
                      <td>
                        <Link href={`/comparisons/${award.comparison_run_id}`}>
                          {award.supplier_name}
                        </Link>
                        <div className="small faint mono">
                          v{award.version} · {award.id.slice(0, 8)}
                        </div>
                      </td>
                      <td>
                        <Stamp status={award.decision} />
                      </td>
                      <td>{formatDateTime(award.created_at)}</td>
                      <td>{formatDateTime(award.decided_at)}</td>
                      <td className="small" style={{ maxWidth: 380 }}>
                        {award.rationale}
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
