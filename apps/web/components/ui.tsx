"use client";

import Link from "next/link";
import { formatMoney, sentence } from "@/lib/api";
import { downloadCsv, exportFilename, toCsv, type CsvColumn } from "@/lib/csv";

export function Stamp({ status }: { status: string | null | undefined }) {
  if (!status) return <span className="faint">—</span>;
  const upper = status.toUpperCase();
  return <span className="stamp" data-status={upper}>{sentence(status)}</span>;
}

export function Verdict({ verdict }: { verdict: string }) {
  const upper = verdict.toUpperCase();
  return <span className="stamp" data-status={upper}>{sentence(verdict)}</span>;
}

export function Panel({
  title,
  aside,
  children,
  flush,
  className,
}: {
  title?: React.ReactNode;
  aside?: React.ReactNode;
  children: React.ReactNode;
  flush?: boolean;
  className?: string;
}) {
  return (
    <section className={`panel ${className ?? ""}`}>
      {(title || aside) && (
        <header className="panel-head">
          {typeof title === "string" ? <h2>{title}</h2> : title}
          {aside}
        </header>
      )}
      <div className={flush ? "panel-body flush" : "panel-body"}>{children}</div>
    </section>
  );
}

export function ExportButton<T>({
  name,
  columns,
  rows,
}: {
  name: string;
  columns: CsvColumn<T>[];
  rows: T[];
}) {
  return (
    <button
      className="btn btn-quiet btn-sm"
      type="button"
      disabled={rows.length === 0}
      onClick={() => downloadCsv(exportFilename(name), toCsv(rows, columns))}
      title="Download the visible rows as CSV"
    >
      Export CSV
    </button>
  );
}

export function Money({
  value,
  currency = "USD",
  big,
}: {
  value: string | number | null | undefined;
  currency?: string;
  big?: boolean;
}) {
  return (
    <span className={`amount${big ? " big" : ""}`}>
      {formatMoney(value, currency)}
    </span>
  );
}

export function Loading({ label = "Reading the record…" }: { label?: string }) {
  return (
    <div aria-live="polite" style={{ padding: "18px 0" }}>
      <div className="loading-line" />
      <p className="small faint">{label}</p>
    </div>
  );
}

export function ErrorBox({ message }: { message: string | null }) {
  if (!message) return null;
  return (
    <div className="error-box" role="alert">
      {message}
    </div>
  );
}

export function Empty({
  title,
  children,
  action,
}: {
  title: string;
  children?: React.ReactNode;
  action?: React.ReactNode;
}) {
  return (
    <div className="empty">
      <h2>{title}</h2>
      {children ? <p>{children}</p> : null}
      {action}
    </div>
  );
}

export function Breadcrumb({
  items,
}: {
  items: { label: string; href?: string }[];
}) {
  return (
    <div className="breadcrumb">
      {items.map((item, index) => (
        <span key={`${item.label}-${index}`}>
          {index > 0 ? " / " : null}
          {item.href ? <Link href={item.href}>{item.label}</Link> : item.label}
        </span>
      ))}
    </div>
  );
}

export function PageHead({
  eyebrow,
  title,
  sub,
  actions,
}: {
  eyebrow?: string;
  title: React.ReactNode;
  sub?: React.ReactNode;
  actions?: React.ReactNode;
}) {
  return (
    <header className="page-head">
      <div>
        {eyebrow ? <div className="eyebrow">{eyebrow}</div> : null}
        <h1 className="page-title">{title}</h1>
        {sub ? <p className="page-sub">{sub}</p> : null}
      </div>
      {actions ? <div className="page-actions">{actions}</div> : null}
    </header>
  );
}

export function Field({
  label,
  hint,
  children,
  span,
}: {
  label: string;
  hint?: string;
  children: React.ReactNode;
  span?: boolean;
}) {
  return (
    <div className={`field${span ? " span-2" : ""}`}>
      <label>
        <span className="field-label">{label}</span>
        {children}
      </label>
      {hint ? <span className="hint">{hint}</span> : null}
    </div>
  );
}

export function ErrorMessage({ error }: { error: unknown }) {
  if (!error) return null;
  const message = error instanceof Error ? error.message : String(error);
  return <div className="form-error">{message}</div>;
}

export function statusDetail(status: string | null | undefined): string {
  switch (status) {
    case "DRAFT":
      return "Not yet submitted";
    case "IN_REVIEW":
      return "Awaiting a human decision";
    case "APPROVED":
      return "Approved; ready to source";
    case "SOURCING":
      return "RFQ in market";
    case "ORDERED":
      return "Order placed";
    case "OPEN":
      return "Accepting supplier quotes";
    case "CLOSED":
      return "Quotes closed for comparison";
    case "AWARDED":
      return "Award decided";
    case "PENDING":
      return "Awaiting an independent decision";
    case "MATCHED":
      return "Three-way match clean";
    case "POSTED":
      return "Posted to the ledger";
    default:
      return "";
  }
}

export function DataRow({
  label,
  children,
}: {
  label: string;
  children: React.ReactNode;
}) {
  return (
    <>
      <dt>{label}</dt>
      <dd>{children}</dd>
    </>
  );
}
