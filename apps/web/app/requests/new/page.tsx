"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { ApiError, api } from "@/lib/api";
import type { PurchaseRequest } from "@/lib/types";
import {
  Breadcrumb,
  ErrorMessage,
  Field,
  PageHead,
} from "@/components/ui";

const KINDS = [
  { value: "CERTIFICATION", label: "Certification", placeholder: "ISO 9001" },
  { value: "DELIVERY_DAYS", label: "Maximum delivery days", placeholder: "10" },
  { value: "CAPACITY", label: "Minimum capacity (units)", placeholder: "100" },
  { value: "LOCATION", label: "Country or region", placeholder: "DE" },
  { value: "MIN_ORDER_VALUE", label: "Minimum order value handled", placeholder: "0" },
  { value: "CURRENCY", label: "Quote currency", placeholder: "USD" },
  { value: "WARRANTY_MONTHS", label: "Minimum warranty (months)", placeholder: "24" },
  { value: "SUPPLIER_STATUS", label: "Supplier status", placeholder: "ACTIVE" },
];

type Requirement = {
  key: number;
  kind: string;
  value: string;
  label: string;
};

export default function NewRequestPage() {
  const router = useRouter();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [submitNow, setSubmitNow] = useState(true);
  const [form, setForm] = useState({
    title: "",
    currency: "USD",
    justification: "",
    department: "",
    cost_center: "",
    required_by: "",
    delivery_location: "",
    total_estimate: "",
    description: "",
    quantity: "1",
    unit: "pcs",
    specification: "",
    category: "",
    target_unit_price: "",
  });
  const [requirements, setRequirements] = useState<Requirement[]>([
    { key: 1, kind: "CERTIFICATION", value: "", label: "" },
  ]);
  const [nextKey, setNextKey] = useState(2);

  function update(key: keyof typeof form, value: string) {
    setForm((current) => ({ ...current, [key]: value }));
  }

  function updateRequirement(key: number, patch: Partial<Requirement>) {
    setRequirements((rows) =>
      rows.map((row) => (row.key === key ? { ...row, ...patch } : row)),
    );
  }

  function addRequirement() {
    setRequirements((rows) => [
      ...rows,
      { key: nextKey, kind: "CERTIFICATION", value: "", label: "" },
    ]);
    setNextKey((value) => value + 1);
  }

  async function submit(event: React.FormEvent) {
    event.preventDefault();
    setError(null);

    const cleaned = requirements
      .map((row) => ({
        kind: row.kind,
        value: row.value.trim(),
        label: row.label.trim() || undefined,
      }))
      .filter((row) => row.value !== "");

    if (cleaned.length === 0) {
      setError(new Error("Add at least one mandatory requirement. Discovery needs a hard constraint to filter on."));
      return;
    }

    setBusy(true);
    try {
      const request = await api<PurchaseRequest>("/requests", {
        method: "POST",
        body: {
          title: form.title.trim(),
          currency: form.currency.trim().toUpperCase(),
          justification: form.justification.trim() || null,
          department: form.department.trim() || null,
          cost_center: form.cost_center.trim() || null,
          required_by: form.required_by || null,
          delivery_location: form.delivery_location.trim() || null,
          total_estimate: form.total_estimate.trim() || null,
          lines: [
            {
              description: form.description.trim(),
              quantity: form.quantity.trim(),
              unit: form.unit.trim(),
              specification: form.specification.trim() || null,
              category: form.category.trim() || null,
              target_unit_price: form.target_unit_price.trim() || null,
              mandatory_requirements: cleaned,
            },
          ],
        },
      });

      if (submitNow) {
        await api(`/requests/${request.id}/submit`, { method: "POST" });
      }
      router.push(`/requests/${request.id}`);
    } catch (caught) {
      setError(caught instanceof ApiError ? caught : caught);
      setBusy(false);
    }
  }

  return (
    <>
      <Breadcrumb
        items={[{ label: "Requests", href: "/requests" }, { label: "New" }]}
      />
      <PageHead
        eyebrow="New demand"
        title="State the need, not the answer."
        sub="A clear request is a control. It fixes the specification, the budget and the constraints before any supplier is considered."
      />

      <form onSubmit={submit}>
        <ErrorMessage error={error} />

        <div className="detail-grid">
          <div className="stack">
            <section className="panel">
              <header className="panel-head">
                <h2>The request</h2>
              </header>
              <div className="panel-body">
                <div className="form-grid">
                  <Field label="Title" span>
                    <input
                      className="input"
                      value={form.title}
                      onChange={(event) => update("title", event.target.value)}
                      placeholder="Engineering laptops for the platform team"
                      required
                      maxLength={300}
                    />
                  </Field>
                  <Field label="Justification" hint="Why the company should spend this money." span>
                    <textarea
                      className="input"
                      value={form.justification}
                      onChange={(event) => update("justification", event.target.value)}
                      placeholder="Six new engineers start next month; current laptops are end-of-life."
                    />
                  </Field>
                  <Field label="Department">
                    <input
                      className="input"
                      value={form.department}
                      onChange={(event) => update("department", event.target.value)}
                      placeholder="Engineering"
                    />
                  </Field>
                  <Field label="Cost centre">
                    <input
                      className="input"
                      value={form.cost_center}
                      onChange={(event) => update("cost_center", event.target.value)}
                      placeholder="ENG-2026"
                    />
                  </Field>
                  <Field label="Currency" hint="ISO 4217, three letters.">
                    <input
                      className="input"
                      value={form.currency}
                      onChange={(event) => update("currency", event.target.value)}
                      maxLength={3}
                      minLength={3}
                      required
                    />
                  </Field>
                  <Field label="Total estimate" hint="What you expect this to cost, if known.">
                    <input
                      className="input"
                      type="number"
                      min="0"
                      step="0.01"
                      value={form.total_estimate}
                      onChange={(event) => update("total_estimate", event.target.value)}
                      placeholder="12000.00"
                    />
                  </Field>
                  <Field label="Required by">
                    <input
                      className="input"
                      type="date"
                      value={form.required_by}
                      onChange={(event) => update("required_by", event.target.value)}
                    />
                  </Field>
                  <Field label="Delivery location">
                    <input
                      className="input"
                      value={form.delivery_location}
                      onChange={(event) => update("delivery_location", event.target.value)}
                      placeholder="Berlin HQ, Warehouse A"
                    />
                  </Field>
                </div>
              </div>
            </section>

            <section className="panel">
              <header className="panel-head">
                <h2>The line</h2>
                <span className="small faint">One line is enough for the first version.</span>
              </header>
              <div className="panel-body">
                <div className="form-grid">
                  <Field label="Description" span>
                    <input
                      className="input"
                      value={form.description}
                      onChange={(event) => update("description", event.target.value)}
                      placeholder="14-inch laptop, 32 GB RAM, 1 TB SSD"
                      required
                      maxLength={500}
                    />
                  </Field>
                  <Field label="Specification" span>
                    <textarea
                      className="input"
                      value={form.specification}
                      onChange={(event) => update("specification", event.target.value)}
                      placeholder="Business-grade chassis, TPM 2.0, wired docking support."
                    />
                  </Field>
                  <Field label="Quantity">
                    <input
                      className="input"
                      type="number"
                      min="0.0001"
                      step="any"
                      value={form.quantity}
                      onChange={(event) => update("quantity", event.target.value)}
                      required
                    />
                  </Field>
                  <Field label="Unit">
                    <input
                      className="input"
                      value={form.unit}
                      onChange={(event) => update("unit", event.target.value)}
                      required
                    />
                  </Field>
                  <Field label="Category">
                    <input
                      className="input"
                      value={form.category}
                      onChange={(event) => update("category", event.target.value)}
                      placeholder="IT hardware"
                    />
                  </Field>
                  <Field label="Target unit price">
                    <input
                      className="input"
                      type="number"
                      min="0"
                      step="0.01"
                      value={form.target_unit_price}
                      onChange={(event) => update("target_unit_price", event.target.value)}
                      placeholder="1000.00"
                    />
                  </Field>
                </div>
              </div>
            </section>

            <section className="panel">
              <header className="panel-head">
                <h2>Hard constraints</h2>
                <button className="btn btn-sm btn-quiet" type="button" onClick={addRequirement}>
                  Add constraint
                </button>
              </header>
              <div className="panel-body">
                <p className="small muted" style={{ marginBottom: 12 }}>
                  These are filters, not scoring weights. A supplier that cannot
                  evidence one is excluded — or marked unknown and sent to a
                  human, never quietly passed.
                </p>
                {requirements.map((row, index) => {
                  const kind = KINDS.find((item) => item.value === row.kind);
                  return (
                    <div className="requirement-row" key={row.key}>
                      <span className="req-index">{String(index + 1).padStart(2, "0")}</span>
                      <select
                        className="input"
                        value={row.kind}
                        onChange={(event) =>
                          updateRequirement(row.key, { kind: event.target.value })
                        }
                        aria-label="Constraint kind"
                      >
                        {KINDS.map((item) => (
                          <option key={item.value} value={item.value}>
                            {item.label}
                          </option>
                        ))}
                      </select>
                      <input
                        className="input"
                        value={row.value}
                        onChange={(event) =>
                          updateRequirement(row.key, { value: event.target.value })
                        }
                        placeholder={kind?.placeholder}
                        aria-label="Constraint value"
                        required
                      />
                      <input
                        className="input"
                        value={row.label}
                        onChange={(event) =>
                          updateRequirement(row.key, { label: event.target.value })
                        }
                        placeholder="Readable label (optional)"
                        aria-label="Constraint label"
                      />
                      <button
                        className="btn btn-sm btn-danger"
                        type="button"
                        onClick={() =>
                          setRequirements((rows) =>
                            rows.length === 1
                              ? rows
                              : rows.filter((item) => item.key !== row.key),
                          )
                        }
                        disabled={requirements.length === 1}
                        aria-label="Remove constraint"
                      >
                        Remove
                      </button>
                    </div>
                  );
                })}
              </div>
            </section>
          </div>

          <aside className="stack">
            <section className="side-note">
              <h3>What happens next</h3>
              <p>
                {submitNow
                  ? "The request goes straight into review. Someone other than you must approve it before sourcing starts."
                  : "The request stays a draft. You can submit it from its detail page when the wording is right."}
              </p>
              <label className="check-row">
                <input
                  type="checkbox"
                  checked={submitNow}
                  onChange={(event) => setSubmitNow(event.target.checked)}
                />
                <span>
                  <strong style={{ fontWeight: 500 }}>Submit for approval</strong>
                  <span className="small faint" style={{ display: "block" }}>
                    Recommended. Drafts cannot be sourced.
                  </span>
                </span>
              </label>
            </section>

            <section className="side-note">
              <h3>Why constraints first</h3>
              <p>
                A cheap quote from an ineligible supplier is not a cheap quote.
                It is a future rejection, a compliance finding or a failed
                delivery — and the system should say so before ranking begins.
              </p>
            </section>

            <div className="btn-row" style={{ justifyContent: "flex-end" }}>
              <Link className="btn btn-quiet" href="/requests">
                Cancel
              </Link>
              <button className="btn btn-primary" type="submit" disabled={busy}>
                {busy ? "Recording…" : submitNow ? "Create and submit" : "Save draft"}
              </button>
            </div>
          </aside>
        </div>
      </form>
    </>
  );
}
