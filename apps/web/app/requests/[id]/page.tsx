"use client";

import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useEffect, useMemo, useState } from "react";

import { ApiError, api, formatDate, formatDateTime, formatMoney, formatQuantity, sentence } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import type {
  Discovery,
  PurchaseRequest,
  RFQ,
} from "@/lib/types";
import {
  Breadcrumb,
  DataRow,
  Empty,
  ErrorBox,
  ErrorMessage,
  Field,
  Loading,
  Money,
  PageHead,
  Panel,
  Stamp,
  Verdict,
} from "@/components/ui";

type Requirement = { kind?: string; value?: unknown; label?: string };

export default function RequestDetailPage() {
  const params = useParams<{ id: string }>();
  const router = useRouter();
  const { can, me } = useAuth();
  const [request, setRequest] = useState<PurchaseRequest | null>(null);
  const [rfqs, setRfqs] = useState<RFQ[]>([]);
  const [discovery, setDiscovery] = useState<Discovery | null>(null);
  const [selected, setSelected] = useState<string[]>([]);
  const [deadline, setDeadline] = useState(defaultDeadline());
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let cancelled = false;
    async function load() {
      try {
        const payload = await api<PurchaseRequest>(`/requests/${params.id}`);
        if (cancelled) return;
        setRequest(payload);
        const rfqPayload = await api<{ rfqs: RFQ[] }>(
          `/rfqs?request_id=${params.id}`,
        );
        if (!cancelled) setRfqs(rfqPayload.rfqs);
      } catch (caught) {
        if (!cancelled) setError(caught);
      } finally {
        if (!cancelled) setLoading(false);
      }
    }
    load();
    return () => {
      cancelled = true;
    };
  }, [params.id]);

  const requirements = useMemo(() => {
    const rows: Requirement[] = [];
    for (const line of request?.lines ?? []) {
      for (const requirement of line.mandatory_requirements ?? []) {
        rows.push(requirement as Requirement);
      }
    }
    return rows;
  }, [request]);

  async function refresh() {
    const payload = await api<PurchaseRequest>(`/requests/${params.id}`);
    setRequest(payload);
    const rfqPayload = await api<{ rfqs: RFQ[] }>(`/rfqs?request_id=${params.id}`);
    setRfqs(rfqPayload.rfqs);
  }

  async function act(
    label: string,
    path: string,
    body?: unknown,
    method = "POST",
  ) {
    setBusy(label);
    setError(null);
    try {
      await api(path, { method, body });
      await refresh();
      return true;
    } catch (caught) {
      setError(caught);
      return false;
    } finally {
      setBusy(null);
    }
  }

  async function discover() {
    setBusy("discover");
    setError(null);
    try {
      const payload = await api<Discovery>(
        `/requests/${params.id}/discover`,
        { method: "POST" },
      );
      setDiscovery(payload);
      setSelected(payload.eligible.map((candidate) => candidate.supplier_id));
    } catch (caught) {
      setError(caught);
    } finally {
      setBusy(null);
    }
  }

  async function createRfq() {
    if (!request || selected.length === 0) return;
    setBusy("rfq");
    setError(null);
    try {
      const rfq = await api<RFQ>("/rfqs", {
        method: "POST",
        body: {
          request_id: request.id,
          supplier_ids: selected,
          response_deadline: new Date(deadline).toISOString(),
          required_documents: ["Signed quote"],
        },
      });
      router.push(`/rfqs/${rfq.id}`);
    } catch (caught) {
      setError(caught);
      setBusy(null);
    }
  }

  if (loading) return <Loading label="Opening the request…" />;
  if (!request) {
    return (
      <>
        <ErrorBox
          message={error instanceof Error ? error.message : "Request not found."}
        />
        <Link className="btn btn-quiet" href="/requests">
          Back to requests
        </Link>
      </>
    );
  }

  const canDecide =
    request.status === "IN_REVIEW" && can("request:decide") && me;
  const canSource =
    ["APPROVED", "SOURCING"].includes(request.status) &&
    can("supplier:search") &&
    rfqs.length === 0;

  return (
    <>
      <Breadcrumb
        items={[{ label: "Requests", href: "/requests" }, { label: request.request_number }]}
      />
      <PageHead
        eyebrow={`${request.request_number} · version ${request.version}`}
        title={request.title}
        sub={request.justification ?? "No justification recorded."}
        actions={
          <>
            <Stamp status={request.status} />
            {request.status === "DRAFT" && can("request:submit") ? (
              <button
                className="btn btn-primary"
                type="button"
                disabled={busy !== null}
                onClick={() => act("submit", `/requests/${request.id}/submit`)}
              >
                {busy === "submit" ? "Submitting…" : "Submit for approval"}
              </button>
            ) : null}
          </>
        }
      />

      <ErrorBox message={error instanceof Error ? error.message : null} />

      <div className="detail-grid">
        <div className="stack">
          {request.status === "IN_REVIEW" && canDecide ? (
            <Panel title="Decision">
              <p className="small muted" style={{ marginBottom: 12 }}>
                You are recorded as the decision-maker. The requester cannot
                approve their own request, and the reason becomes part of the
                permanent record.
              </p>
              <Field label="Reason">
                <textarea
                  className="input"
                  value={reason}
                  onChange={(event) => setReason(event.target.value)}
                  placeholder="Approved against the 2026 IT refresh budget."
                />
              </Field>
              <div className="btn-row" style={{ marginTop: 12 }}>
                <button
                  className="btn btn-primary"
                  type="button"
                  disabled={busy !== null || reason.trim() === ""}
                  onClick={() =>
                    act("approve", `/requests/${request.id}/decision`, {
                      decision: "APPROVED",
                      reason: reason.trim(),
                      expected_version: request.version,
                    })
                  }
                >
                  {busy === "approve" ? "Recording…" : "Approve request"}
                </button>
                <button
                  className="btn btn-danger"
                  type="button"
                  disabled={busy !== null || reason.trim() === ""}
                  onClick={() =>
                    act("reject", `/requests/${request.id}/decision`, {
                      decision: "REJECTED",
                      reason: reason.trim(),
                      expected_version: request.version,
                    })
                  }
                >
                  {busy === "reject" ? "Recording…" : "Reject"}
                </button>
              </div>
              {me?.user.id === request.requester_id ? (
                <p className="small" style={{ marginTop: 10, color: "var(--color-warning)" }}>
                  You raised this request; separation of duties means you cannot
                  decide it yourself.
                </p>
              ) : null}
            </Panel>
          ) : null}

          <Panel title="What is being bought">
            {request.lines.map((line) => (
              <div className="line-card" key={line.id}>
                <div className="topline">
                  <span className="desc">{line.description}</span>
                  <span className="num small muted">
                    {formatQuantity(line.quantity)} {line.unit}
                    {line.target_unit_price
                      ? ` · target ${formatMoney(line.target_unit_price, request.currency)}`
                      : ""}
                  </span>
                </div>
                {line.specification ? (
                  <p className="spec">{line.specification}</p>
                ) : null}
                <div className="constraints">
                  {(line.mandatory_requirements as Requirement[]).map(
                    (requirement, index) => (
                      <span className="tag" key={index}>
                        <b style={{ fontWeight: 600, marginRight: 5 }}>
                          {sentence(String(requirement.kind))}
                        </b>
                        {requirement.label ?? String(requirement.value)}
                      </span>
                    ),
                  )}
                </div>
              </div>
            ))}
            <dl className="kv" style={{ marginTop: 18 }}>
              <DataRow label="Department">{request.department ?? "—"}</DataRow>
              <DataRow label="Cost centre">{request.cost_center ?? "—"}</DataRow>
              <DataRow label="Required by">{formatDate(request.required_by)}</DataRow>
              <DataRow label="Deliver to">{request.delivery_location ?? "—"}</DataRow>
              <DataRow label="Estimate">
                <Money value={request.total_estimate} currency={request.currency} />
              </DataRow>
              <DataRow label="Submitted">{formatDateTime(request.submitted_at)}</DataRow>
              <DataRow label="Approved">{formatDateTime(request.approved_at)}</DataRow>
            </dl>
          </Panel>

          {canSource ? (
            <Panel
              title="Shortlist suppliers"
              aside={
                <button
                  className="btn btn-sm btn-primary"
                  type="button"
                  onClick={discover}
                  disabled={busy !== null}
                >
                  {busy === "discover" ? "Evaluating…" : "Run discovery"}
                </button>
              }
            >
              <p className="small muted" style={{ marginBottom: 14 }}>
                Every active supplier is tested against the request&apos;s hard
                constraints. Eligible suppliers are a shortlist, not a ranking —
                prices do not exist yet.
              </p>

              {!discovery ? (
                <div className="callout">
                  <strong>Constraints become filters.</strong>
                  <span>
                    {requirements.length} requirement
                    {requirements.length === 1 ? "" : "s"} will be checked against
                    recorded evidence. A missing fact is reported as unknown, not
                    assumed.
                  </span>
                </div>
              ) : (
                <>
                  <div className="discovery-grid">
                    <div>
                      <h3 className="section-title" style={{ fontSize: 17 }}>
                        Eligible · {discovery.eligible.length}
                      </h3>
                      {discovery.eligible.length === 0 ? (
                        <p className="small muted">No supplier cleared every constraint.</p>
                      ) : (
                        discovery.eligible.map((candidate) => (
                          <label className="candidate" key={candidate.supplier_id}>
                            <div className="candidate-top">
                              <div>
                                <h4>{candidate.legal_name}</h4>
                                <div className="small faint">
                                  {[candidate.country, candidate.region]
                                    .filter(Boolean)
                                    .join(" · ") || "Location unknown"}
                                  {candidate.lead_time_days !== null
                                    ? ` · ${candidate.lead_time_days} day lead`
                                    : ""}
                                </div>
                              </div>
                              <input
                                type="checkbox"
                                checked={selected.includes(candidate.supplier_id)}
                                onChange={(event) =>
                                  setSelected((current) =>
                                    event.target.checked
                                      ? [...current, candidate.supplier_id]
                                      : current.filter((id) => id !== candidate.supplier_id),
                                  )
                                }
                                aria-label={`Invite ${candidate.legal_name}`}
                              />
                            </div>
                            {candidate.outcomes.map((outcome, index) => (
                              <div className="small faint" key={index} style={{ marginTop: 5 }}>
                                <Verdict verdict={outcome.verdict} />{" "}
                                {sentence(outcome.requirement)}: {outcome.detail}
                              </div>
                            ))}
                          </label>
                        ))
                      )}
                    </div>
                    <div>
                      <h3 className="section-title" style={{ fontSize: 17 }}>
                        Excluded · {discovery.excluded.length}
                      </h3>
                      {discovery.excluded.length === 0 ? (
                        <p className="small muted">No supplier was excluded.</p>
                      ) : (
                        discovery.excluded.map((candidate) => (
                          <div className="candidate excluded" key={candidate.supplier_id}>
                            <div className="candidate-top">
                              <div>
                                <h4>{candidate.legal_name}</h4>
                                <div className="small faint">
                                  {[candidate.country, candidate.region]
                                    .filter(Boolean)
                                    .join(" · ") || "Location unknown"}
                                </div>
                              </div>
                            </div>
                            {(candidate.exclusions ?? candidate.outcomes).map(
                              (outcome, index) => (
                                <div
                                  className={`reason ${
                                    outcome.verdict === "UNKNOWN" ? "unknown" : ""
                                  }`}
                                  key={index}
                                >
                                  <b>{sentence(outcome.requirement)}</b> ·{" "}
                                  {outcome.verdict.toLowerCase()} · {outcome.detail}
                                </div>
                              ),
                            )}
                          </div>
                        ))
                      )}
                    </div>
                  </div>

                  {discovery.eligible.length > 0 ? (
                    <div className="rfq-launch">
                      <Field
                        label="Quote deadline"
                        hint="Timezone-aware; stored in UTC."
                      >
                        <input
                          className="input"
                          type="datetime-local"
                          value={deadline}
                          onChange={(event) => setDeadline(event.target.value)}
                        />
                      </Field>
                      <div>
                        <p className="small muted" style={{ marginBottom: 8 }}>
                          {selected.length} of {discovery.eligible.length} eligible
                          suppliers selected.
                        </p>
                        <button
                          className="btn btn-primary"
                          type="button"
                          disabled={busy !== null || selected.length === 0}
                          onClick={createRfq}
                        >
                          {busy === "rfq" ? "Creating RFQ…" : "Create RFQ"}
                        </button>
                      </div>
                    </div>
                  ) : null}
                </>
              )}
            </Panel>
          ) : null}

          {rfqs.length > 0 ? (
            <Panel title="RFQs for this request" flush>
              <table className="table request-rfqs">
                <thead>
                  <tr>
                    <th>RFQ</th>
                    <th>Deadline</th>
                    <th>Invited</th>
                    <th>Status</th>
                  </tr>
                </thead>
                <tbody>
                  {rfqs.map((rfq) => (
                    <tr key={rfq.id}>
                      <td>
                        <Link href={`/rfqs/${rfq.id}`}>{rfq.rfq_number}</Link>
                      </td>
                      <td>{formatDateTime(rfq.response_deadline)}</td>
                      <td className="num">{rfq.invitations.length}</td>
                      <td>
                        <Stamp status={rfq.status} />
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </Panel>
          ) : null}
        </div>

        <aside className="stack">
          <section className="side-note">
            <h3>Record</h3>
            <dl className="kv">
              <DataRow label="Number">{request.request_number}</DataRow>
              <DataRow label="Status">
                <Stamp status={request.status} />
              </DataRow>
              <DataRow label="Version">{request.version}</DataRow>
              <DataRow label="Currency">{request.currency}</DataRow>
              <DataRow label="Created">{formatDateTime(request.created_at)}</DataRow>
            </dl>
          </section>

          <section className="side-note">
            <h3>Hard constraints</h3>
            <ul className="rule-list">
              {requirements.length === 0 ? (
                <li>None recorded. Discovery refuses to run without one.</li>
              ) : (
                requirements.map((requirement, index) => (
                  <li key={index}>
                    <span className="tick">{String(index + 1).padStart(2, "0")}</span>
                    <span>
                      {sentence(String(requirement.kind))}:{" "}
                      {requirement.label ?? String(requirement.value)}
                    </span>
                  </li>
                ))
              )}
            </ul>
          </section>
        </aside>
      </div>
    </>
  );
}

function defaultDeadline(): string {
  const date = new Date();
  date.setDate(date.getDate() + 14);
  date.setHours(17, 0, 0, 0);
  const pad = (value: number) => String(value).padStart(2, "0");
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(
    date.getDate(),
  )}T${pad(date.getHours())}:${pad(date.getMinutes())}`;
}
