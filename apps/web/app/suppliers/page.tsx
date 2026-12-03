"use client";

import Link from "next/link";
import { useEffect, useMemo, useState } from "react";

import { api } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import type { CsvColumn } from "@/lib/csv";
import type { Supplier } from "@/lib/types";
import {
  Empty,
  ErrorBox,
  ErrorMessage,
  ExportButton,
  Field,
  Loading,
  PageHead,
  Panel,
  Stamp,
} from "@/components/ui";

export default function SuppliersPage() {
  const { can } = useAuth();
  const [suppliers, setSuppliers] = useState<Supplier[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [query, setQuery] = useState("");
  const [showForm, setShowForm] = useState(false);
  const [busy, setBusy] = useState(false);
  const [formError, setFormError] = useState<unknown>(null);
  const [form, setForm] = useState({
    legal_name: "",
    country: "",
    region: "",
    city: "",
    typical_lead_time_days: "",
    capacity_units: "",
    currency: "USD",
    payment_terms: "",
    notes: "",
  });

  async function load() {
    setLoading(true);
    try {
      const payload = await api<{ suppliers: Supplier[] }>("/suppliers");
      setSuppliers(payload.suppliers);
      setError(null);
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Failed to load suppliers");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    load();
  }, []);

  const visible = useMemo(() => {
    const needle = query.trim().toLowerCase();
    if (!needle) return suppliers;
    return suppliers.filter((supplier) =>
      [supplier.legal_name, supplier.country, supplier.region, supplier.city]
        .filter(Boolean)
        .some((value) => String(value).toLowerCase().includes(needle)),
    );
  }, [suppliers, query]);

  const exportColumns: CsvColumn<Supplier>[] = [
    { header: "Supplier", value: (row) => row.legal_name },
    { header: "Status", value: (row) => row.status },
    { header: "Risk", value: (row) => row.risk_status },
    { header: "Country", value: (row) => row.country },
    { header: "Region", value: (row) => row.region },
    { header: "City", value: (row) => row.city },
    { header: "Lead time (days)", value: (row) => row.typical_lead_time_days },
    { header: "Capacity", value: (row) => row.capacity_units },
    { header: "Currency", value: (row) => row.currency },
    { header: "Terms", value: (row) => row.payment_terms },
    { header: "Bank details", value: (row) => (row.bank_details_recorded ? "On file" : "Missing") },
    { header: "Notes", value: (row) => row.notes },
  ];

  async function create(event: React.FormEvent) {
    event.preventDefault();
    setBusy(true);
    setFormError(null);
    try {
      await api("/suppliers", {
        method: "POST",
        body: {
          legal_name: form.legal_name.trim(),
          country: form.country.trim() ? form.country.trim().toUpperCase() : null,
          region: form.region.trim() || null,
          city: form.city.trim() || null,
          typical_lead_time_days: form.typical_lead_time_days
            ? Number(form.typical_lead_time_days)
            : null,
          capacity_units: form.capacity_units ? Number(form.capacity_units) : null,
          currency: form.currency.trim().toUpperCase(),
          payment_terms: form.payment_terms.trim() || null,
          notes: form.notes.trim() || null,
        },
      });
      setForm({
        legal_name: "",
        country: "",
        region: "",
        city: "",
        typical_lead_time_days: "",
        capacity_units: "",
        currency: "USD",
        payment_terms: "",
        notes: "",
      });
      setShowForm(false);
      await load();
    } catch (caught) {
      setFormError(caught);
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <PageHead
        eyebrow="Directory"
        title="Suppliers"
        sub="A supplier record is a set of claims and evidence. Discovery tests the evidence; it never takes the claim on trust."
        actions={
          <>
            <ExportButton name="suppliers" columns={exportColumns} rows={visible} />
            {can("supplier:write") ? (
              <button
                className="btn btn-primary"
                type="button"
                onClick={() => setShowForm((value) => !value)}
              >
                {showForm ? "Close form" : "Add supplier"}
              </button>
            ) : null}
          </>
        }
      />

      <ErrorBox message={error} />

      {showForm ? (
        <Panel title="New supplier" className="section">
          <form onSubmit={create}>
            <ErrorMessage error={formError} />
            <div className="form-grid">
              <Field label="Legal name" span>
                <input
                  className="input"
                  value={form.legal_name}
                  onChange={(event) =>
                    setForm((current) => ({ ...current, legal_name: event.target.value }))
                  }
                  required
                  placeholder="Alpha Supply GmbH"
                />
              </Field>
              <Field label="Country" hint="ISO two-letter code.">
                <input
                  className="input"
                  value={form.country}
                  onChange={(event) =>
                    setForm((current) => ({ ...current, country: event.target.value }))
                  }
                  maxLength={2}
                  placeholder="DE"
                />
              </Field>
              <Field label="Region">
                <input
                  className="input"
                  value={form.region}
                  onChange={(event) =>
                    setForm((current) => ({ ...current, region: event.target.value }))
                  }
                  placeholder="Berlin"
                />
              </Field>
              <Field label="City">
                <input
                  className="input"
                  value={form.city}
                  onChange={(event) =>
                    setForm((current) => ({ ...current, city: event.target.value }))
                  }
                />
              </Field>
              <Field label="Typical lead time (days)">
                <input
                  className="input"
                  type="number"
                  min="0"
                  value={form.typical_lead_time_days}
                  onChange={(event) =>
                    setForm((current) => ({
                      ...current,
                      typical_lead_time_days: event.target.value,
                    }))
                  }
                />
              </Field>
              <Field label="Capacity (units)">
                <input
                  className="input"
                  type="number"
                  min="0"
                  value={form.capacity_units}
                  onChange={(event) =>
                    setForm((current) => ({ ...current, capacity_units: event.target.value }))
                  }
                />
              </Field>
              <Field label="Currency">
                <input
                  className="input"
                  value={form.currency}
                  onChange={(event) =>
                    setForm((current) => ({ ...current, currency: event.target.value }))
                  }
                  maxLength={3}
                  required
                />
              </Field>
              <Field label="Payment terms">
                <input
                  className="input"
                  value={form.payment_terms}
                  onChange={(event) =>
                    setForm((current) => ({ ...current, payment_terms: event.target.value }))
                  }
                  placeholder="Net 30"
                />
              </Field>
              <Field label="Notes" span>
                <textarea
                  className="input"
                  value={form.notes}
                  onChange={(event) =>
                    setForm((current) => ({ ...current, notes: event.target.value }))
                  }
                />
              </Field>
            </div>
            <div className="actions-end">
              <button className="btn btn-primary" type="submit" disabled={busy}>
                {busy ? "Saving…" : "Create supplier"}
              </button>
            </div>
          </form>
        </Panel>
      ) : null}

      <div className="filter-bar">
        <input
          className="input search"
          placeholder="Search the directory"
          value={query}
          onChange={(event) => setQuery(event.target.value)}
          aria-label="Search suppliers"
        />
        <span className="small faint">
          {suppliers.length} supplier{suppliers.length === 1 ? "" : "s"} on file
        </span>
      </div>

      {loading ? (
        <Loading />
      ) : (
        <div className="panel">
          <div className="panel-body flush">
            {visible.length === 0 ? (
              <Empty title={suppliers.length === 0 ? "The directory is empty" : "No match"}>
                {suppliers.length === 0
                  ? "Add suppliers and record evidence before running discovery."
                  : "Try a different search term."}
              </Empty>
            ) : (
              <table className="table table-suppliers">
                <thead>
                  <tr>
                    <th>Supplier</th>
                    <th>Location</th>
                    <th>Status</th>
                    <th className="right">Lead time</th>
                    <th className="right">Capacity</th>
                    <th>Terms</th>
                  </tr>
                </thead>
                <tbody>
                  {visible.map((supplier) => (
                    <tr key={supplier.id}>
                      <td>
                        <Link href={`/suppliers/${supplier.id}`}>
                          {supplier.legal_name}
                        </Link>
                        <div className="small faint">
                          {supplier.bank_details_recorded
                            ? "Bank details on file"
                            : "No bank details"}
                        </div>
                      </td>
                      <td>
                        {[supplier.city, supplier.region, supplier.country]
                          .filter(Boolean)
                          .join(", ") || "—"}
                      </td>
                      <td>
                        <Stamp status={supplier.status} />
                      </td>
                      <td className="right num">
                        {supplier.typical_lead_time_days !== null
                          ? `${supplier.typical_lead_time_days} d`
                          : "—"}
                      </td>
                      <td className="right num">{supplier.capacity_units ?? "—"}</td>
                      <td>{supplier.payment_terms ?? "—"}</td>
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
