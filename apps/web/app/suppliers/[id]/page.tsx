"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useEffect, useState } from "react";

import { api, formatDate, formatDateTime, sentence } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import type { Supplier } from "@/lib/types";
import {
  Breadcrumb,
  DataRow,
  ErrorBox,
  ErrorMessage,
  Field,
  Loading,
  PageHead,
  Panel,
  Stamp,
} from "@/components/ui";

const EVIDENCE_TYPES = [
  "CERTIFICATION",
  "CAPACITY",
  "LOCATION",
  "FINANCIAL",
  "INSURANCE",
  "QUALITY",
  "DELIVERY_HISTORY",
  "MANUAL_NOTE",
];

const VERIFIED = [
  "UNVERIFIED",
  "SUPPLIER_STATED",
  "DOCUMENT_VERIFIED",
  "INDEPENDENTLY_VERIFIED",
  "EXPIRED",
];

export default function SupplierDetailPage() {
  const params = useParams<{ id: string }>();
  const { can, hasRole } = useAuth();
  const [supplier, setSupplier] = useState<Supplier | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [evidence, setEvidence] = useState({
    evidence_type: "CERTIFICATION",
    observed_value: "",
    source_uri: "",
    verified_status: "DOCUMENT_VERIFIED",
    valid_until: "",
  });
  const [contact, setContact] = useState({
    name: "",
    email: "",
    phone: "",
    role_title: "",
    is_primary: false,
  });
  const [bank, setBank] = useState("");

  async function load() {
    try {
      const payload = await api<Supplier>(`/suppliers/${params.id}`);
      setSupplier(payload);
      setError(null);
    } catch (caught) {
      setError(caught);
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [params.id]);

  async function act(label: string, path: string, body: unknown) {
    setBusy(label);
    setError(null);
    try {
      await api(path, { method: "POST", body });
      await load();
      return true;
    } catch (caught) {
      setError(caught);
      return false;
    } finally {
      setBusy(null);
    }
  }

  if (loading) return <Loading label="Opening the supplier record…" />;
  if (!supplier) {
    return (
      <>
        <ErrorBox message={error instanceof Error ? error.message : "Supplier not found."} />
        <Link className="btn btn-quiet" href="/suppliers">
          Back to suppliers
        </Link>
      </>
    );
  }

  return (
    <>
      <Breadcrumb
        items={[{ label: "Suppliers", href: "/suppliers" }, { label: supplier.legal_name }]}
      />
      <PageHead
        eyebrow={`Supplier · ${supplier.currency}`}
        title={supplier.legal_name}
        sub={supplier.notes ?? "No notes recorded."}
        actions={
          <>
            <Stamp status={supplier.status} />
            <Stamp status={supplier.risk_status} />
          </>
        }
      />

      <ErrorBox message={error instanceof Error ? error.message : null} />

      <div className="detail-grid">
        <div className="stack">
          <Panel title="Evidence on file">
            {!supplier.evidence || supplier.evidence.length === 0 ? (
              <p className="small muted">
                No evidence recorded. Discovery will treat every mandatory
                requirement as unknown until evidence exists.
              </p>
            ) : (
              <table className="table">
                <thead>
                  <tr>
                    <th>Type</th>
                    <th>Observed</th>
                    <th>Verification</th>
                    <th>Valid until</th>
                    <th>Source</th>
                  </tr>
                </thead>
                <tbody>
                  {supplier.evidence.map((row) => (
                    <tr key={row.id}>
                      <td className="small">{sentence(row.evidence_type)}</td>
                      <td>{row.observed_value}</td>
                      <td>
                        <Stamp status={row.verified_status} />
                      </td>
                      <td>{formatDate(row.valid_until)}</td>
                      <td className="small">
                        {row.source_uri ? (
                          <a
                            href={row.source_uri}
                            target="_blank"
                            rel="noreferrer"
                            style={{ textDecoration: "underline" }}
                          >
                            Source
                          </a>
                        ) : (
                          "—"
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </Panel>

          {can("supplier:write") ? (
            <Panel title="Record evidence">
              <div className="form-grid">
                <Field label="Evidence type">
                  <select
                    className="input"
                    value={evidence.evidence_type}
                    onChange={(event) =>
                      setEvidence((current) => ({
                        ...current,
                        evidence_type: event.target.value,
                      }))
                    }
                  >
                    {EVIDENCE_TYPES.map((type) => (
                      <option key={type} value={type}>
                        {sentence(type)}
                      </option>
                    ))}
                  </select>
                </Field>
                <Field label="Verification">
                  <select
                    className="input"
                    value={evidence.verified_status}
                    onChange={(event) =>
                      setEvidence((current) => ({
                        ...current,
                        verified_status: event.target.value,
                      }))
                    }
                  >
                    {VERIFIED.map((status) => (
                      <option key={status} value={status}>
                        {sentence(status)}
                      </option>
                    ))}
                  </select>
                </Field>
                <Field label="Observed value" hint="For a certification, the certificate name.">
                  <input
                    className="input"
                    value={evidence.observed_value}
                    onChange={(event) =>
                      setEvidence((current) => ({
                        ...current,
                        observed_value: event.target.value,
                      }))
                    }
                    placeholder="ISO 9001"
                  />
                </Field>
                <Field label="Valid until">
                  <input
                    className="input"
                    type="date"
                    value={evidence.valid_until}
                    onChange={(event) =>
                      setEvidence((current) => ({
                        ...current,
                        valid_until: event.target.value,
                      }))
                    }
                  />
                </Field>
                <Field label="Source URL" span>
                  <input
                    className="input"
                    value={evidence.source_uri}
                    onChange={(event) =>
                      setEvidence((current) => ({
                        ...current,
                        source_uri: event.target.value,
                      }))
                    }
                    placeholder="https://example.com/certificates/iso9001.pdf"
                  />
                </Field>
              </div>
              <div className="actions-end">
                <button
                  className="btn btn-primary"
                  type="button"
                  disabled={busy !== null || evidence.observed_value.trim() === ""}
                  onClick={async () => {
                    const ok = await act(
                      "evidence",
                      `/suppliers/${supplier.id}/evidence`,
                      {
                        evidence_type: evidence.evidence_type,
                        observed_value: evidence.observed_value.trim(),
                        source_uri: evidence.source_uri.trim() || null,
                        verified_status: evidence.verified_status,
                        valid_until: evidence.valid_until || null,
                      },
                    );
                    if (ok) {
                      setEvidence((current) => ({
                        ...current,
                        observed_value: "",
                        source_uri: "",
                        valid_until: "",
                      }));
                    }
                  }}
                >
                  {busy === "evidence" ? "Recording…" : "Add evidence"}
                </button>
              </div>
            </Panel>
          ) : null}

          <Panel title="Contacts">
            {!supplier.contacts || supplier.contacts.length === 0 ? (
              <p className="small muted">No contacts recorded.</p>
            ) : (
              <table className="table">
                <thead>
                  <tr>
                    <th>Name</th>
                    <th>Role</th>
                    <th>Email</th>
                    <th>Phone</th>
                    <th>Primary</th>
                  </tr>
                </thead>
                <tbody>
                  {supplier.contacts.map((row) => (
                    <tr key={row.id}>
                      <td>{row.name}</td>
                      <td>{row.role_title ?? "—"}</td>
                      <td>{row.email ?? "—"}</td>
                      <td>{row.phone ?? "—"}</td>
                      <td>{row.is_primary ? "Yes" : "—"}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}

            {can("supplier:write") ? (
              <>
                <div className="form-grid" style={{ marginTop: 18 }}>
                <Field label="Name">
                  <input
                    className="input"
                    value={contact.name}
                    onChange={(event) =>
                      setContact((current) => ({ ...current, name: event.target.value }))
                    }
                  />
                </Field>
                <Field label="Role title">
                  <input
                    className="input"
                    value={contact.role_title}
                    onChange={(event) =>
                      setContact((current) => ({
                        ...current,
                        role_title: event.target.value,
                      }))
                    }
                  />
                </Field>
                <Field label="Email">
                  <input
                    className="input"
                    type="email"
                    value={contact.email}
                    onChange={(event) =>
                      setContact((current) => ({ ...current, email: event.target.value }))
                    }
                  />
                </Field>
                <Field label="Phone">
                  <input
                    className="input"
                    value={contact.phone}
                    onChange={(event) =>
                      setContact((current) => ({ ...current, phone: event.target.value }))
                    }
                  />
                </Field>
              </div>
              <div className="actions-end">
                <button
                  className="btn"
                  type="button"
                  disabled={busy !== null || contact.name.trim() === ""}
                  onClick={async () => {
                    const ok = await act("contact", `/suppliers/${supplier.id}/contacts`, {
                      name: contact.name.trim(),
                      email: contact.email.trim() || null,
                      phone: contact.phone.trim() || null,
                      role_title: contact.role_title.trim() || null,
                      is_primary: contact.is_primary,
                    });
                    if (ok) setContact({ name: "", email: "", phone: "", role_title: "", is_primary: false });
                  }}
                >
                  {busy === "contact" ? "Saving…" : "Add contact"}
                </button>
              </div>
              </>
            ) : null}
          </Panel>
        </div>

        <aside className="stack">
          <section className="side-note">
            <h3>Profile</h3>
            <dl className="kv">
              <DataRow label="Location">
                {[supplier.city, supplier.region, supplier.country]
                  .filter(Boolean)
                  .join(", ") || "—"}
              </DataRow>
              <DataRow label="Lead time">
                {supplier.typical_lead_time_days !== null
                  ? `${supplier.typical_lead_time_days} days`
                  : "—"}
              </DataRow>
              <DataRow label="Capacity">
                {supplier.capacity_units ?? "—"}
              </DataRow>
              <DataRow label="Currency">{supplier.currency}</DataRow>
              <DataRow label="Terms">{supplier.payment_terms ?? "—"}</DataRow>
              <DataRow label="Min order">
                {supplier.minimum_order_value ?? "—"}
              </DataRow>
              <DataRow label="Added">{formatDateTime(supplier.created_at ?? null)}</DataRow>
            </dl>
          </section>

          <section className="side-note">
            <h3>Bank details</h3>
            <p>
              {supplier.bank_details_recorded
                ? "An account hash is on file. The raw number was never stored."
                : "No bank details are on file."}
            </p>
            {hasRole("ORG_ADMIN", "APPROVER") ? (
              <>
                <Field label="New account number" hint="Hashed immediately; the change is audited.">
                  <input
                    className="input"
                    value={bank}
                    onChange={(event) => setBank(event.target.value)}
                    placeholder="DE89 3704 0044 0532 0130 00"
                  />
                </Field>
                <button
                  className="btn btn-sm btn-quiet"
                  type="button"
                  style={{ marginTop: 8 }}
                  disabled={busy !== null || bank.trim().length < 4}
                  onClick={async () => {
                    const ok = await act(
                      "bank",
                      `/suppliers/${supplier.id}/bank-details`,
                      { account_number: bank.trim() },
                    );
                    if (ok) setBank("");
                  }}
                >
                  {busy === "bank" ? "Hashing…" : "Record bank details"}
                </button>
              </>
            ) : (
              <p className="small faint">
                Only an administrator or approver may change bank details.
              </p>
            )}
          </section>
        </aside>
      </div>
    </>
  );
}
