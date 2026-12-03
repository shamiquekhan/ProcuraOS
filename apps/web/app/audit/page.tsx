"use client";

import { useEffect, useMemo, useState } from "react";

import { api, formatDateTime } from "@/lib/api";
import type { CsvColumn } from "@/lib/csv";
import type { AuditEvent } from "@/lib/types";
import {
  Empty,
  ErrorBox,
  ExportButton,
  Loading,
  PageHead,
  Panel,
} from "@/components/ui";

export default function AuditPage() {
  const [events, setEvents] = useState<AuditEvent[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [query, setQuery] = useState("");

  useEffect(() => {
    api<{ events: AuditEvent[] }>("/audit?limit=200")
      .then((payload) => setEvents(payload.events))
      .catch((caught) => setError(caught instanceof Error ? caught.message : "Failed to load"))
      .finally(() => setLoading(false));
  }, []);

  const exportColumns: CsvColumn<AuditEvent>[] = [
    { header: "Occurred", value: (row) => row.occurred_at },
    { header: "Actor", value: (row) => row.actor_email },
    { header: "Action", value: (row) => row.action },
    { header: "Object type", value: (row) => row.object_type },
    { header: "Object id", value: (row) => row.object_id },
    { header: "Before version", value: (row) => row.before_version },
    { header: "After version", value: (row) => row.after_version },
  ];

  const visible = useMemo(() => {
    const needle = query.trim().toLowerCase();
    if (!needle) return events;
    return events.filter((event) =>
      [event.action, event.object_type, event.actor_email ?? "", event.object_id ?? ""]
        .join(" ")
        .toLowerCase()
        .includes(needle),
    );
  }, [events, query]);

  return (
    <>
      <PageHead
        eyebrow="Governance"
        title="Audit trail"
        sub="The record of who did what, to which object, at which version. It is written by the service layer, not by the UI, so a different client cannot omit it."
        actions={<ExportButton name="audit" columns={exportColumns} rows={visible} />}
      />

      <ErrorBox message={error} />

      <div className="filter-bar">
        <input
          className="input search"
          placeholder="Filter by action, object or actor"
          value={query}
          onChange={(event) => setQuery(event.target.value)}
          aria-label="Search audit events"
        />
        <span className="small faint">{visible.length} events</span>
      </div>

      {loading ? (
        <Loading />
      ) : (
        <Panel flush>
          {visible.length === 0 ? (
            <Empty title="No matching events" />
          ) : (
            <div className="audit-list">
              {visible.map((event) => (
                <article className="audit-row" key={event.id}>
                  <div className="audit-when">
                    {formatDateTime(event.occurred_at)}
                  </div>
                  <div className="audit-body">
                    <div>
                      <strong>{event.action}</strong>
                      <span className="small faint">
                        {" "}
                        · {event.object_type}
                        {event.object_id ? ` · ${event.object_id.slice(0, 8)}` : ""}
                      </span>
                    </div>
                    <div className="small faint">{event.actor_email ?? "system"}</div>
                    {Object.keys(event.metadata ?? {}).length > 0 ? (
                      <details className="audit-meta">
                        <summary className="small">Metadata</summary>
                        <pre>{JSON.stringify(event.metadata, null, 2)}</pre>
                      </details>
                    ) : null}
                  </div>
                  <div className="audit-version">
                    {event.before_version !== null || event.after_version !== null ? (
                      <span className="mono small">
                        v{event.before_version ?? "—"} → v{event.after_version ?? "—"}
                      </span>
                    ) : null}
                  </div>
                </article>
              ))}
            </div>
          )}
        </Panel>
      )}
    </>
  );
}
