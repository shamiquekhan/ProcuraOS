"""ProcuraOS ops dashboard — a read-only Streamlit view of live workflow data.

Run from ``procuraos/``:

    ../.venv/bin/streamlit run apps/dashboard/app.py --server.port 8501

The dashboard talks to the same FastAPI service as the workflow frontend. It
never writes: approvals, receipts and postings stay in the workflow where the
separation-of-duties rules live.
"""

from __future__ import annotations

import html
import os
from collections import defaultdict
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from typing import Any
from urllib.parse import quote

import httpx
import streamlit as st

from demo_backend import api_reachable, ensure_demo_api

API_BASE = "http://localhost:8000/api/v1"
APP_BASE = "http://localhost:3000"
DEMO_MODE = False
STARTUP_ERROR: str | None = None

CURRENCY_SYMBOLS = {"USD": "$", "EUR": "€", "GBP": "£", "JPY": "¥"}

STATUS_TONES = {
    "APPROVED": "ok",
    "POSTED": "ok",
    "FULLY_RECEIVED": "ok",
    "AWARDED": "ok",
    "ACTIVE": "ok",
    "MATCHED": "ok",
    "VALIDATED": "ok",
    "CLOSED": "ok",
    "ACCEPTED": "ok",
    "PENDING": "warn",
    "SUBMITTED": "warn",
    "IN_REVIEW": "warn",
    "ISSUED": "warn",
    "ACKNOWLEDGED": "warn",
    "PARTIALLY_RECEIVED": "warn",
    "OPEN": "warn",
    "SOURCING": "warn",
    "EVALUATION": "warn",
    "PENDING_APPROVAL": "warn",
    "MATCH_PENDING": "warn",
    "NEEDS_REVIEW": "warn",
    "NEEDS_INFORMATION": "warn",
    "REJECTED": "bad",
    "EXCEPTION": "bad",
    "SUSPENDED": "bad",
    "BLOCKED": "bad",
    "DRAFT": "neutral",
    "UPLOADED": "neutral",
    "EXTRACTING": "neutral",
    "ARCHIVED": "neutral",
    "ORDERED": "info",
    "RECEIVED": "info",
    "EXTRACTED": "info",
}

NAV = [
    (
        "Workspace",
        [
            ("overview", "Overview", None, None, ":material/dashboard:"),
            ("search", "Search", None, None, ":material/search:"),
            ("requests", "Requests", "request:read", "requests", ":material/description:"),
            ("suppliers", "Suppliers", "supplier:read", None, ":material/storefront:"),
        ],
    ),
    (
        "Sourcing",
        [
            ("rfqs", "RFQs", "rfq:read", "rfqs", ":material/request_quote:"),
            ("awards", "Awards", "comparison:read", "awards", ":material/emoji_events:"),
        ],
    ),
    (
        "Transactions",
        [
            ("orders", "Purchase orders", "po:read", "orders", ":material/shopping_cart:"),
            ("invoices", "Invoices", "invoice:read", "invoices", ":material/receipt_long:"),
            ("ledger", "Ledger", "ledger:read", None, ":material/menu_book:"),
        ],
    ),
    (
        "Governance",
        [
            ("audit", "Audit trail", "audit:read", None, ":material/policy:"),
        ],
    ),
]

CSS = """
/*
Hallmark · shape: Ledger desk · genre: modern-minimal · theme: Rail-Ledger (custom, by request) · job: decide · idea: "A live desk of what is waiting for a human, with every number traceable to a record." · vibe: "ink on paper, decisions leave a trace" · signature: the working-set table where each row names the next human act.
Hallmark · pre-emit critique: P2 H2 E2 S3 R2 V2 · weakest: the rail is a single dark material and the dashboard chart has one axis; both are deliberate.
*/

:root {
  --font-display: "Iowan Old Style", "Palatino Linotype", "Book Antiqua", Palatino, Georgia, serif;
  --font-body: ui-sans-serif, system-ui, -apple-system, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
  --font-mono: ui-monospace, "SF Mono", Menlo, Consolas, monospace;

  --paper: oklch(96.5% 0.008 110);
  --paper-2: oklch(94% 0.008 110);
  --paper-3: oklch(91% 0.01 110);
  --ink: oklch(18% 0.02 145);
  --ink-2: oklch(32% 0.02 145);
  --muted: oklch(44% 0.015 145);
  --rule: oklch(82% 0.01 110);
  --rule-strong: oklch(72% 0.012 110);
  --field: oklch(55% 0.015 145);

  --accent: oklch(42% 0.14 148);
  --accent-ink: oklch(98% 0.005 148);
  --accent-soft: oklch(88% 0.06 148);
  --accent-deep: oklch(30% 0.12 148);

  --success: oklch(48% 0.12 150);
  --success-soft: oklch(88% 0.05 150);
  --success-deep: oklch(38% 0.11 150);
  --warning: oklch(58% 0.15 85);
  --warning-soft: oklch(93% 0.06 85);
  --warning-deep: oklch(38% 0.1 85);
  --danger: oklch(48% 0.18 27);
  --danger-soft: oklch(93% 0.06 27);
  --danger-deep: oklch(42% 0.16 27);
  --info: oklch(48% 0.15 260);
  --info-soft: oklch(92% 0.05 260);
  --info-deep: oklch(42% 0.14 260);

  --rail: oklch(20% 0.014 150);
  --rail-raised: oklch(24.5% 0.015 150);
  --rail-hover: oklch(28% 0.016 150);
  --rail-active: oklch(32% 0.03 150);
  --rail-rule: oklch(31% 0.014 150);
  --rail-ink: oklch(95.5% 0.004 110);
  --rail-ink-2: oklch(78% 0.008 110);
  --rail-muted: oklch(62% 0.01 145);
  --rail-accent: oklch(70% 0.11 148);

  --radius: 4px;
  --ease: cubic-bezier(0.16, 1, 0.3, 1);
}

html, body {
  overflow-x: clip;
}

html, body, [data-testid="stAppViewContainer"], .stApp {
  background: var(--paper);
  color: var(--ink);
  font-family: var(--font-body);
}

[data-testid="stHeader"] {
  background: transparent;
}

[data-testid="stToolbarActions"], [data-testid="stAppDeployButton"],
[data-testid="stMainMenu"], [data-testid="stDecoration"], footer:not(.footline),
[data-testid="stHeaderActionElements"] {
  display: none !important;
}

[data-testid="stToolbar"] {
  background: transparent;
}

.block-container {
  max-width: 1180px;
  padding: 3.2rem 2.6rem 4.5rem;
}

h1, h2, h3,
.page-head h1,
.panel-head h2,
.login-copy h1,
.login-form h2,
.note h2,
.empty h3 {
  font-family: var(--font-display) !important;
  font-weight: 500;
  letter-spacing: -0.015em;
}

a {
  color: var(--ink);
  text-decoration: underline;
  text-underline-offset: 0.16em;
}

a:hover {
  color: var(--accent-deep);
}

a:focus-visible,
button:focus-visible,
input:focus-visible,
textarea:focus-visible,
select:focus-visible {
  outline: 2px solid var(--accent);
  outline-offset: 2px;
}

/* ---- rail ----------------------------------------------------------- */

[data-testid="stSidebar"] {
  width: 264px !important;
  min-width: 264px !important;
  background: var(--rail);
  border-right: 1px solid var(--rail-rule);
}

[data-testid="stSidebar"] > div:first-child {
  background: var(--rail);
}

[data-testid="stSidebarContent"] {
  padding: 0 12px 18px;
}

[data-testid="stSidebarContent"] [data-testid="stVerticalBlock"] {
  gap: 0.12rem;
}

.rail-head {
  padding: 16px 8px 14px;
  border-bottom: 1px solid var(--rail-rule);
}

.brand {
  display: inline-flex;
  align-items: baseline;
  gap: 4px;
  color: var(--rail-ink);
  font-family: var(--font-display);
  font-size: 23px;
  letter-spacing: -0.02em;
  text-decoration: none;
}

.brand b { font-weight: 600; }

.brand span {
  color: var(--rail-accent);
  font-family: var(--font-body);
  font-size: 10px;
  font-weight: 600;
  letter-spacing: 0.08em;
}

.rail-org {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-top: 14px;
  padding: 7px 8px;
  border: 1px solid var(--rail-rule);
  border-radius: var(--radius);
  color: var(--rail-ink-2);
  font-size: 12px;
}

.rail-mark {
  display: inline-grid;
  place-items: center;
  width: 20px;
  height: 20px;
  border-radius: 2px;
  background: var(--rail-raised);
  color: var(--rail-accent);
  font-family: var(--font-display);
  font-size: 12px;
}

.rail-mode {
  display: block;
  margin: 9px 8px 0;
  color: var(--rail-muted);
  font-size: 10.5px;
}

[data-testid="stSidebar"] .stButton {
  margin: 0;
}

[data-testid="stSidebar"] button [data-testid="stIconMaterial"] {
  color: var(--rail-ink-2) !important;
  font-size: 15px !important;
}

[data-testid="stSidebar"] button[kind="primary"] [data-testid="stIconMaterial"] {
  color: var(--rail-accent) !important;
}

[data-testid="stSidebar"] div.stButton > button {
  width: 100%;
  min-height: 32px;
  height: auto;
  justify-content: flex-start;
  gap: 0;
  padding: 6px 9px;
  border: 1px solid transparent;
  border-radius: var(--radius);
  background: transparent;
  color: var(--rail-ink-2);
  font-family: var(--font-body);
  font-size: 12.5px;
  font-weight: 500;
  line-height: 1.3;
  text-align: left;
  transition: background-color 120ms var(--ease), color 120ms var(--ease);
}

[data-testid="stSidebar"] div.stButton > button:hover {
  background: var(--rail-hover);
  border-color: transparent;
  color: var(--rail-ink);
}

[data-testid="stSidebar"] div.stButton > button > div {
  width: 100%;
  justify-content: flex-start !important;
}

[data-testid="stSidebar"] div.stButton > button p {
  width: 100%;
  margin: 0;
  text-align: left !important;
}

[data-testid="stSidebar"] div.stButton > button[kind="primary"],
[data-testid="stSidebar"] div.stButton > button[kind="primary"]:hover,
[data-testid="stSidebar"] div.stButton > button[kind="primary"]:focus,
[data-testid="stSidebar"] div.stButton > button[kind="primary"]:active {
  background: var(--rail-active) !important;
  border-color: var(--rail-active) !important;
  border-left: 2px solid var(--rail-accent) !important;
  color: var(--rail-ink) !important;
  padding-left: 7px;
}

[data-testid="stSidebar"] div.stButton > button:focus-visible {
  outline: 2px solid var(--rail-accent);
  outline-offset: 2px;
}

[data-testid="stSidebarCollapseButton"],
[data-testid="stSidebarCollapseButton"] button {
  color: var(--rail-ink-2) !important;
}

[data-testid="stSidebarCollapseButton"] span[data-testid="stIconMaterial"] {
  color: var(--rail-ink-2) !important;
}

[data-testid="stSidebarCollapseButton"] button:hover {
  background: var(--rail-hover) !important;
  color: var(--rail-ink) !important;
}

[data-testid="stSidebarCollapseButton"] button:focus-visible {
  outline: 2px solid var(--rail-accent);
  outline-offset: 2px;
}

.nav-label {
  padding: 14px 9px 18px;
  color: var(--rail-muted);
  font-family: var(--font-body);
  font-size: 10.5px;
  line-height: 1.2;
}

.rail-note {
  margin: 14px 8px 0;
  padding: 12px 0 0;
  border-top: 1px solid var(--rail-rule);
  color: var(--rail-muted);
  font-size: 11px;
  line-height: 1.6;
}

.rail-note strong {
  display: block;
  margin-bottom: 3px;
  color: var(--rail-ink-2);
  font-weight: 500;
}

.rail-user {
  display: flex;
  align-items: center;
  gap: 9px;
  min-height: 30px;
  margin: 12px 8px 0;
  padding-top: 14px;
  padding-bottom: 6px;
  border-top: 1px solid var(--rail-rule);
}

[data-testid="stSidebar"] .stButton:last-child {
  margin-top: 6px;
}

.avatar {
  display: inline-grid;
  place-items: center;
  width: 30px;
  height: 30px;
  border-radius: 50%;
  background: var(--rail-raised);
  color: var(--rail-accent);
  font-family: var(--font-body);
  font-size: 10.5px;
  font-weight: 600;
}

.rail-user-id {
  display: flex;
  flex-direction: column;
  gap: 1px;
  min-width: 0;
}

.rail-user-id strong {
  color: var(--rail-ink);
  font-size: 12px;
  font-weight: 500;
  overflow-wrap: anywhere;
}

.rail-user-id span {
  color: var(--rail-muted);
  font-size: 10.5px;
}

/* ---- main type ------------------------------------------------------ */

.page-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 24px;
  padding-bottom: 18px;
  border-bottom: 1px solid var(--rule-strong);
  margin-bottom: 22px;
}

.page-head h1 {
  margin: 0;
  padding: 0;
  max-width: 18ch;
  font-size: clamp(2rem, 3.2vw, 2.9rem);
  line-height: 1.04;
  overflow-wrap: break-word;
}

.page-head p {
  max-width: 58ch;
  margin: 9px 0 0;
  color: var(--ink-2);
  font-size: 13.5px;
  line-height: 1.55;
}

.page-date {
  padding-top: 7px;
  color: var(--muted);
  font-size: 11.5px;
  white-space: nowrap;
}

/* ---- KPI strip ------------------------------------------------------ */

.kpi-strip {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  border-top: 1px solid var(--rule-strong);
  border-bottom: 1px solid var(--rule-strong);
  margin-bottom: 22px;
}

.kpi {
  min-width: 0;
  padding: 13px 16px 15px;
  border-right: 1px solid var(--rule);
}

.kpi:last-child { border-right: 0; }

.kpi-label {
  display: block;
  color: var(--muted);
  font-size: 11.5px;
  line-height: 1.3;
}

.kpi-value {
  display: block;
  margin: 7px 0 6px;
  font-family: var(--font-display);
  font-size: 28px;
  line-height: 1;
  font-variant-numeric: tabular-nums;
}

.kpi-note {
  display: block;
  color: var(--ink-2);
  font-size: 11px;
  line-height: 1.4;
}

/* ---- pipeline ------------------------------------------------------- */

.pipeline {
  display: grid;
  grid-template-columns: repeat(5, minmax(0, 1fr));
  border-top: 1px solid var(--rule-strong);
  border-bottom: 1px solid var(--rule-strong);
  margin-bottom: 26px;
}

.pipe {
  min-width: 0;
  padding: 10px 14px 13px;
  border-right: 1px solid var(--rule);
}

.pipe:last-child { border-right: 0; }

.pipe[data-busy="true"] {
  box-shadow: inset 0 2px 0 var(--accent);
}

.pipe[data-busy="true"] .pipe-num { color: var(--accent); }

.pipe[data-busy="false"] .pipe-count { color: var(--muted); }

.pipe-num {
  display: block;
  color: var(--muted);
  font-family: var(--font-mono);
  font-size: 10px;
}

.pipe-name {
  display: block;
  margin-top: 3px;
  color: var(--ink-2);
  font-size: 11.5px;
}

.pipe-count {
  display: block;
  margin-top: 5px;
  font-family: var(--font-display);
  font-size: 25px;
  line-height: 1;
  font-variant-numeric: tabular-nums;
}

.pipe-note {
  display: block;
  margin-top: 5px;
  color: var(--muted);
  font-size: 10.5px;
  line-height: 1.35;
}

/* ---- panels --------------------------------------------------------- */

.panel {
  border: 1px solid var(--rule);
  border-radius: var(--radius);
  background: var(--paper-2);
  margin-bottom: 18px;
  overflow: hidden;
}

.panel-head {
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  justify-content: space-between;
  gap: 6px 16px;
  padding: 11px 16px;
  border-bottom: 1px solid var(--rule);
}

.panel-head h2 {
  margin: 0;
  padding: 0;
  font-size: 17px;
  line-height: 1.2;
}

.panel-note {
  color: var(--muted);
  font-size: 11px;
}

.panel-link {
  color: var(--accent);
  font-size: 11.5px;
  text-decoration: none;
}

.panel-link:hover {
  color: var(--accent-deep);
  text-decoration: underline;
}

.panel-body {
  padding: 2px 16px 8px;
}

.panel-body.flush { padding: 0; }

.table-wrap {
  overflow-x: auto;
}

.table {
  width: 100%;
  border-collapse: collapse;
  font-size: 12.5px;
}

.table th {
  padding: 8px 12px;
  border-bottom: 1px solid var(--rule-strong);
  color: var(--muted);
  font-size: 11px;
  font-weight: 500;
  text-align: left;
  white-space: nowrap;
}

.table td {
  padding: 9px 12px;
  border-bottom: 1px solid var(--rule);
  vertical-align: top;
}

.table tr:last-child td { border-bottom: 0; }

.table tbody tr {
  transition: background-color 120ms var(--ease);
}

.table tbody tr:hover,
.table tbody tr:focus-within {
  background: var(--paper-3);
}

.table .num {
  text-align: right;
  font-variant-numeric: tabular-nums;
  white-space: nowrap;
}

.table .mono {
  font-family: var(--font-mono);
  font-size: 10.5px;
}

.row-sub {
  display: block;
  margin-top: 2px;
  color: var(--muted);
  font-size: 10.5px;
  line-height: 1.35;
}

.rationale {
  max-width: 44ch;
  margin: 0;
  color: var(--ink-2);
  font-size: 12px;
  line-height: 1.5;
}

.count-line {
  margin: 0 0 10px;
  color: var(--muted);
  font-size: 11.5px;
}

/* ---- status --------------------------------------------------------- */

.pill {
  display: inline-block;
  padding: 2px 7px;
  border: 1px solid transparent;
  border-radius: var(--radius);
  font-size: 10.5px;
  font-weight: 500;
  line-height: 1.5;
  white-space: nowrap;
}

.pill.ok { color: var(--success-deep); background: var(--success-soft); }
.pill.warn { color: var(--warning-deep); background: var(--warning-soft); }
.pill.bad { color: var(--danger-deep); background: var(--danger-soft); }
.pill.info { color: var(--info-deep); background: var(--info-soft); }
.pill.neutral { color: var(--ink-2); background: var(--paper-3); }

/* ---- empty and notes ------------------------------------------------- */

.empty {
  padding: 32px 18px;
  text-align: center;
}

.empty h3 {
  margin: 0;
  padding: 0;
  font-size: 18px;
}

.empty p {
  max-width: 48ch;
  margin: 6px auto 0;
  color: var(--ink-2);
  font-size: 12px;
  line-height: 1.55;
}

.note {
  margin-bottom: 22px;
}

.note h2 {
  margin: 0 0 10px;
  padding: 0 0 8px;
  border-bottom: 2px solid var(--ink);
  font-size: 18px;
}

.note ol {
  margin: 0;
  padding: 0;
  list-style: none;
}

.note li {
  display: grid;
  grid-template-columns: 23px minmax(0, 1fr);
  gap: 8px;
  padding: 8px 0;
  border-bottom: 1px solid var(--rule);
  color: var(--ink-2);
  font-size: 12px;
  line-height: 1.5;
}

.note li:last-child { border-bottom: 0; }

.note-idx {
  color: var(--accent);
  font-family: var(--font-mono);
  font-size: 9.5px;
  padding-top: 2px;
}

/* ---- commitment bars ------------------------------------------------ */

.bar-row {
  display: grid;
  grid-template-columns: minmax(0, 1fr) 104px;
  gap: 10px;
  padding: 8px 0;
  border-bottom: 1px solid var(--rule);
}

.bar-row:last-child { border-bottom: 0; }

.bar-name {
  display: block;
  overflow-wrap: anywhere;
  font-size: 11.5px;
}

.bar-track {
  height: 5px;
  margin-top: 6px;
  background: var(--paper-3);
}

.bar-fill {
  display: block;
  height: 100%;
  background: var(--accent);
}

.bar-amount {
  text-align: right;
  font-size: 11.5px;
  font-variant-numeric: tabular-nums;
  white-space: nowrap;
}

.form-error {
  margin-bottom: 16px;
  padding: 9px 12px;
  border-left: 3px solid var(--danger);
  background: var(--danger-soft);
  color: var(--danger-deep);
  font-size: 12.5px;
  line-height: 1.5;
}

.form-error::first-letter { text-transform: uppercase; }

.error-box {
  margin-bottom: 16px;
  padding: 10px 13px;
  border-left: 3px solid var(--danger);
  background: var(--danger-soft);
  color: var(--danger-deep);
  font-size: 12.5px;
  line-height: 1.5;
}

/* ---- login ---------------------------------------------------------- */

.login-left {
  position: relative;
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  min-height: 610px;
  padding: 30px 32px 28px;
  overflow: hidden;
  border-radius: var(--radius);
  background: var(--rail);
  color: var(--rail-ink);
}

.login-left::before {
  content: "";
  position: absolute;
  top: 0;
  bottom: 0;
  left: 17px;
  width: 1px;
  background: var(--rail-rule);
}

.login-left .brand {
  position: relative;
  z-index: 1;
}

.login-copy {
  position: relative;
  z-index: 1;
}

.login-copy h1 {
  max-width: 14ch;
  margin: 0;
  padding: 0;
  font-family: var(--font-display);
  font-size: clamp(2.35rem, 3.6vw, 3.4rem);
  line-height: 1.02;
  color: var(--rail-ink);
  overflow-wrap: break-word;
}

.login-copy p {
  max-width: 40ch;
  margin: 18px 0 0;
  color: var(--rail-ink-2);
  font-size: 13.5px;
  line-height: 1.6;
}

.login-trace {
  max-width: 40ch;
  margin-top: 26px;
}

.login-trace-row {
  display: grid;
  grid-template-columns: 24px minmax(0, 1fr);
  gap: 8px;
  padding: 9px 0;
  border-top: 1px solid var(--rail-rule);
}

.login-trace-row:last-child {
  border-bottom: 1px solid var(--rail-rule);
}

.trace-idx {
  color: var(--rail-accent);
  font-family: var(--font-mono);
  font-size: 9.5px;
  line-height: 1.4;
}

.trace-label {
  display: block;
  color: var(--rail-ink);
  font-size: 11.5px;
  font-weight: 500;
  line-height: 1.35;
}

.trace-note {
  display: block;
  margin-top: 1px;
  color: var(--rail-muted);
  font-size: 11.5px;
  line-height: 1.4;
}

.login-foot {
  position: relative;
  z-index: 1;
  max-width: 42ch;
  margin: 0;
  padding-left: 12px;
  border-left: 2px solid var(--rail-accent);
  color: var(--rail-muted);
  font-size: 11.5px;
  line-height: 1.5;
}

.login-spacer { height: 96px; }

.login-form h2 {
  margin: 0;
  padding: 0;
  font-size: 30px;
  line-height: 1.1;
}

.login-form .sub {
  margin: 5px 0 24px;
  color: var(--ink-2);
  font-size: 13px;
  line-height: 1.5;
}

.demo-note {
  margin-top: 24px;
  padding-top: 13px;
  border-top: 1px solid var(--rule);
  color: var(--muted);
  font-size: 11.5px;
  line-height: 1.7;
}

.demo-note code {
  margin-left: 6px;
  padding: 1px 4px;
  background: var(--paper-2);
  color: var(--ink-2);
  font-family: var(--font-mono);
  font-size: 11px;
}

/* ---- Streamlit controls --------------------------------------------- */

label, [data-testid="stWidgetLabel"] p {
  color: var(--ink-2) !important;
  font-family: var(--font-body) !important;
  font-size: 12px !important;
  font-weight: 500 !important;
}

[data-testid="stForm"] {
  padding: 0;
  border: 0;
}

div[data-baseweb="input"],
div[data-baseweb="select"] > div,
textarea,
[data-testid="stTextInputRootElement"],
[data-testid="stNumberInputRootElement"],
[data-testid="stDateInputRootElement"],
[data-testid="stSelectboxRootElement"],
[data-testid="stMultiSelectRootElement"] {
  border-color: var(--field) !important;
  border-radius: var(--radius) !important;
  background: var(--paper-2) !important;
  color: var(--ink) !important;
  font-family: var(--font-body) !important;
  font-size: 13px !important;
}

input {
  color: var(--ink) !important;
  font-family: var(--font-body) !important;
  font-size: 13px !important;
}

input::placeholder {
  color: var(--muted) !important;
  font-style: italic;
}

div[data-baseweb="input"]:focus-within,
div[data-baseweb="select"] > div:focus-within,
textarea:focus,
[data-testid="stTextInputRootElement"]:focus-within,
[data-testid="stNumberInputRootElement"]:focus-within,
[data-testid="stDateInputRootElement"]:focus-within,
[data-testid="stSelectboxRootElement"]:focus-within,
[data-testid="stMultiSelectRootElement"]:focus-within {
  border-color: var(--accent) !important;
  box-shadow: 0 0 0 1px var(--accent) !important;
}

/* The password reveal is a control, not a 16px decoration. */
[data-testid="stTextInputRootElement"] button {
  min-width: 32px !important;
  min-height: 32px !important;
  height: 32px !important;
}

.stSelectbox div[data-baseweb="select"] > div,
.stMultiSelect div[data-baseweb="select"] > div {
  min-height: 38px;
}

div.stButton > button {
  border: 1px solid var(--ink);
  border-radius: var(--radius);
  background: transparent;
  color: var(--ink);
  font-family: var(--font-body);
  font-size: 12.5px;
  font-weight: 500;
  padding: 7px 13px;
  transition: background-color 120ms var(--ease), color 120ms var(--ease);
}

div.stButton > button:hover {
  border-color: var(--ink);
  background: var(--paper-3);
  color: var(--ink);
}

div.stButton > button[kind="primary"] {
  border-color: var(--accent-deep);
  background: var(--accent);
  color: var(--accent-ink);
}

div.stButton > button[kind="primary"]:hover {
  border-color: var(--accent-deep);
  background: var(--accent-deep);
  color: var(--accent-ink);
}

div.stButton > button:focus-visible {
  outline: 2px solid var(--accent);
  outline-offset: 2px;
}

[data-testid="stFormSubmitButton"] button {
  width: 100%;
  border-color: var(--accent-deep);
  background: var(--accent);
  color: var(--accent-ink);
  font-family: var(--font-body);
  font-size: 12.5px;
  font-weight: 500;
}

[data-testid="stFormSubmitButton"] button:hover {
  border-color: var(--accent-deep);
  background: var(--accent-deep);
  color: var(--accent-ink);
}

[data-testid="stFormSubmitButton"] button:focus-visible {
  outline: 2px solid var(--accent);
  outline-offset: 2px;
}

/* Streamlit's status widgets are not used; keep alerts legible if one
   appears from a Streamlit-level error. */
[data-testid="stAlert"] {
  border-radius: var(--radius);
  font-size: 12.5px;
}

.footline {
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  gap: 6px 18px;
  margin-top: 36px;
  padding-top: 12px;
  border-top: 1px solid var(--rule);
  color: var(--muted);
  font-size: 10.5px;
}

.footline span:last-child {
  font-family: var(--font-display);
  font-style: italic;
  color: var(--ink-2);
}

@media (max-height: 1000px) {
  .rail-note { display: none; }
}

@media (max-width: 900px) {
  .block-container { padding: 2rem 1.25rem 3rem; }
  .kpi-strip { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .kpi:nth-child(2n) { border-right: 0; }
  .kpi:nth-child(-n + 2) { border-bottom: 1px solid var(--rule); }
  .pipeline { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .pipe { border-bottom: 1px solid var(--rule); }
  .pipe:nth-child(2n) { border-right: 0; }
  .pipe:last-child { grid-column: 1 / -1; border-right: 0; }
  [data-testid="stSidebarResizeHandle"] { display: none; }
  [data-testid="stExpandSidebarButton"] {
    position: fixed !important;
    top: 12px;
    left: 12px;
    z-index: 500;
    display: inline-flex !important;
    align-items: center;
    justify-content: center;
    width: 36px !important;
    height: 36px !important;
    padding: 0 !important;
    border: 1px solid var(--rail-rule) !important;
    border-radius: var(--radius) !important;
    background: var(--rail) !important;
    color: var(--rail-ink) !important;
  }
  [data-testid="stExpandSidebarButton"] span {
    color: var(--rail-ink) !important;
  }

  .working-set th:nth-child(3), .working-set td:nth-child(3),
  .working-set th:nth-child(4), .working-set td:nth-child(4),
  .recent-table th:nth-child(2), .recent-table td:nth-child(2),
  .recent-table th:nth-child(3), .recent-table td:nth-child(3),
  .recent-table th:nth-child(4), .recent-table td:nth-child(4),
  .requests-table th:nth-child(3), .requests-table td:nth-child(3),
  .requests-table th:nth-child(4), .requests-table td:nth-child(4),
  .orders-table th:nth-child(3), .orders-table td:nth-child(3),
  .orders-table th:nth-child(4), .orders-table td:nth-child(4),
  .invoices-table th:nth-child(3), .invoices-table td:nth-child(3),
  .invoices-table th:nth-child(4), .invoices-table td:nth-child(4),
  .awards-table th:nth-child(3), .awards-table td:nth-child(3),
  .awards-table th:nth-child(4), .awards-table td:nth-child(4),
  .suppliers-table th:nth-child(2), .suppliers-table td:nth-child(2),
  .suppliers-table th:nth-child(5), .suppliers-table td:nth-child(5),
  .rfqs-table th:nth-child(3), .rfqs-table td:nth-child(3),
  .rfqs-table th:nth-child(4), .rfqs-table td:nth-child(4),
  .rfqs-table th:nth-child(5), .rfqs-table td:nth-child(5),
  .audit-table th:nth-child(4), .audit-table td:nth-child(4) {
    display: none;
  }

  .table-wrap { scrollbar-width: thin; }

  .search-table th:first-child,
  .search-table td:first-child { display: none; }
  .page-head { flex-direction: column; gap: 8px; }
  .page-date { padding-top: 0; }
  .login-left { min-height: 0; padding: 24px 22px 26px; }
  .login-left::before { display: none; }
  .login-copy { margin-top: 34px; max-width: none; }
  .login-copy h1 { font-size: 34px; max-width: 14ch; }
  .login-copy p { margin-top: 12px; }
  .login-foot { display: none; }
  .login-trace { display: none; }
  .login-spacer { display: none; }
  .login-form h2 { font-size: 25px; }
  .footline { flex-direction: column; }
}

@media (prefers-reduced-motion: reduce) {
  *, *::before, *::after {
    animation-duration: 0.01ms !important;
    animation-iteration-count: 1 !important;
    transition-duration: 0.01ms !important;
    scroll-behavior: auto !important;
  }
}
"""


class ApiFailure(Exception):
    pass


class SessionExpired(Exception):
    pass


class PermissionDenied(Exception):
    pass


def esc(value: Any) -> str:
    return html.escape("" if value is None else str(value))


def humanize(value: Any) -> str:
    text = str(value or "").replace("_", " ").lower()
    return text[:1].upper() + text[1:]


def initials(name: str) -> str:
    parts = [part for part in str(name).split() if part]
    return "".join(part[0] for part in parts[:2]).upper() or "?"


def money(value: Any, currency: str = "USD") -> str:
    if value in (None, ""):
        return "—"
    try:
        amount = Decimal(str(value))
    except (InvalidOperation, ValueError):
        return esc(value)
    symbol = CURRENCY_SYMBOLS.get(str(currency).upper(), "")
    sign = "−" if amount < 0 else ""
    amount = abs(amount)
    if symbol:
        return f"{sign}{symbol}{amount:,.2f}"
    return f"{sign}{amount:,.2f} {esc(currency)}"


def parse_moment(value: Any) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=UTC)
    return parsed


def format_day(value: Any) -> str:
    parsed = parse_moment(value)
    return parsed.strftime("%d %b %Y") if parsed else "—"


def format_moment(value: Any) -> str:
    parsed = parse_moment(value)
    return parsed.strftime("%d %b %Y, %H:%M") if parsed else "—"


def today() -> str:
    return datetime.now(UTC).strftime("%d %B %Y, %H:%M UTC")


def status_pill(value: Any) -> str:
    if not value:
        return '<span class="pill neutral">—</span>'
    tone = STATUS_TONES.get(str(value).upper(), "neutral")
    return f'<span class="pill {tone}">{esc(humanize(value))}</span>'


def link(url: str, text: Any) -> str:
    if not APP_BASE:
        return esc(text)
    return (
        f'<a href="{esc(url)}" target="_blank" rel="noreferrer">'
        f"{esc(text)}</a>"
    )


def count_where(rows: list[dict] | None, field: str, values: set[str]) -> int | None:
    if rows is None:
        return None
    return sum(1 for row in rows if str(row.get(field) or "") in values)


def add_counts(*values: int | None) -> int | None:
    if any(value is None for value in values):
        return None
    return sum(value or 0 for value in values)  # type: ignore[arg-type]


def money_totals(
    rows: list[dict] | None,
    field: str,
    statuses: set[str] | None = None,
) -> dict[str, Decimal] | None:
    if rows is None:
        return None
    totals: dict[str, Decimal] = defaultdict(lambda: Decimal("0"))
    for row in rows:
        if statuses is not None and str(row.get("status") or "") not in statuses:
            continue
        try:
            amount = Decimal(str(row.get(field) or "0"))
        except (InvalidOperation, ValueError):
            continue
        currency = str(row.get("currency") or "USD").upper()
        totals[currency] += amount
    return dict(totals)


def money_summary(totals: dict[str, Decimal] | None) -> str:
    if totals is None:
        return "—"
    if not totals:
        return money(0, "USD")
    return " + ".join(
        money(amount, currency) for currency, amount in sorted(totals.items())
    )


def api_error_message(response: httpx.Response) -> str:
    try:
        payload = response.json()
    except ValueError:
        return f"The API returned HTTP {response.status_code}."
    detail = payload.get("error", {}).get("message") if isinstance(payload, dict) else None
    if not detail and isinstance(payload, dict):
        detail = payload.get("detail")
    return str(detail or f"The API returned HTTP {response.status_code}.")


@st.cache_data(ttl=20, show_spinner=False)
def fetch_cached(token: str, path: str) -> Any:
    try:
        response = httpx.get(
            f"{API_BASE}{path}",
            headers={"Authorization": f"Bearer {token}"},
            timeout=8.0,
        )
    except httpx.HTTPError as exc:
        raise ApiFailure(
            f"The workflow API is not reachable at {API_BASE}."
        ) from exc
    if response.status_code == 401:
        raise SessionExpired()
    if response.status_code == 403:
        raise PermissionDenied(api_error_message(response))
    if response.status_code >= 400:
        raise ApiFailure(api_error_message(response))
    return response.json()


def fetch_me(token: str) -> dict:
    try:
        response = httpx.get(
            f"{API_BASE}/auth/me",
            headers={"Authorization": f"Bearer {token}"},
            timeout=8.0,
        )
    except httpx.HTTPError as exc:
        raise ApiFailure(
            f"The workflow API is not reachable at {API_BASE}."
        ) from exc
    if response.status_code == 401:
        raise SessionExpired()
    if response.status_code >= 400:
        raise ApiFailure(api_error_message(response))
    return response.json()


def login(email: str, password: str) -> str | None:
    try:
        response = httpx.post(
            f"{API_BASE}/auth/login",
            json={"email": email, "password": password},
            timeout=8.0,
        )
    except httpx.HTTPError:
        return f"The workflow API is not reachable at {API_BASE}."
    if response.status_code >= 400:
        return api_error_message(response)
    payload = response.json()
    token = payload.get("access_token")
    if not token:
        return "The API did not return a session."
    try:
        me = fetch_me(token)
    except (ApiFailure, SessionExpired) as exc:
        return str(exc)
    fetch_cached.clear()
    st.session_state.token = token
    st.session_state.me = me
    st.session_state.page = "overview"
    st.session_state.login_error = None
    return None


def logout() -> None:
    st.session_state.clear()
    fetch_cached.clear()
    st.rerun()


def load_core(perms: set[str]) -> tuple[dict[str, Any], list[str]]:
    token = st.session_state.token
    data: dict[str, Any] = {}
    errors: list[str] = []

    def load(key: str, path: str, permission: str) -> None:
        if permission not in perms:
            data[key] = None
            return
        try:
            data[key] = fetch_cached(token, path)
        except SessionExpired:
            raise
        except (ApiFailure, PermissionDenied) as exc:
            data[key] = None
            errors.append(str(exc))

    load("requests", "/requests", "request:read")
    load("rfqs", "/rfqs", "rfq:read")
    load("awards", "/awards", "comparison:read")
    load("orders", "/purchase-orders", "po:read")
    load("invoices", "/invoices", "invoice:read")
    load("suppliers", "/suppliers?limit=200", "supplier:read")
    return data, errors


def rows(data: dict[str, Any], key: str) -> list[dict] | None:
    payload = data.get(key)
    if payload is None:
        return None
    payload_key = {"orders": "purchase_orders"}.get(key, key)
    return payload.get(payload_key) or []


def supplier_names(data: dict[str, Any]) -> dict[str, str]:
    payload = data.get("suppliers") or {}
    return {
        str(supplier.get("id")): str(
            supplier.get("display_name") or supplier.get("legal_name") or ""
        )
        for supplier in payload.get("suppliers", [])
    }


def nav_counts(data: dict[str, Any]) -> dict[str, int | None]:
    request_rows = rows(data, "requests")
    award_rows = rows(data, "awards")
    order_rows = rows(data, "orders")
    invoice_rows = rows(data, "invoices")
    rfq_rows = rows(data, "rfqs")
    return {
        "requests": count_where(request_rows, "status", {"SUBMITTED", "IN_REVIEW"}),
        "awards": count_where(award_rows, "decision", {"PENDING"}),
        "orders": count_where(
            order_rows,
            "status",
            {"ISSUED", "ACKNOWLEDGED", "PARTIALLY_RECEIVED"},
        ),
        "invoices": count_where(
            invoice_rows,
            "status",
            {"MATCHED", "PENDING_APPROVAL"},
        ),
        "rfqs": count_where(rfq_rows, "status", {"OPEN", "EVALUATION"}),
    }


def sidebar(me: dict, perms: set[str], data: dict[str, Any]) -> None:
    organization = me.get("organization", {})
    user = me.get("user", {})
    roles = me.get("roles") or []
    role_label = humanize(roles[0]) if roles else "Member"
    org_name = organization.get("name") or "Workspace"
    counts = nav_counts(data)
    current = st.session_state.get("page", "overview")

    st.sidebar.markdown(
        '<div class="rail-head">'
        '<div class="brand"><b>Procura</b><span>OS</span></div>'
        '<div class="rail-org">'
        f'<span class="rail-mark">{esc((org_name or "W")[:1])}</span>'
        f"<span>{esc(org_name)}</span>"
        "</div>"
        f'<span class="rail-mode">{"Bundled demo · read-only" if DEMO_MODE else "Read-only operations view"}</span>'
        "</div>",
        unsafe_allow_html=True,
    )

    for group, items in NAV:
        visible = [item for item in items if not item[2] or item[2] in perms]
        if not visible:
            continue
        st.sidebar.markdown(
            f'<div class="nav-label">{esc(group)}</div>',
            unsafe_allow_html=True,
        )
        for key, label, _permission, badge_key, icon in visible:
            count = counts.get(badge_key) if badge_key else None
            text = f"{label} ({count})" if count else label
            st.sidebar.button(
                text,
                key=f"nav-{key}",
                icon=icon,
                use_container_width=True,
                type="primary" if current == key else "secondary",
                on_click=set_page,
                args=(key,),
            )

    st.sidebar.markdown(
        '<div class="rail-note"><strong>Humans decide</strong>'
        "No model approves, posts or pays. Every step is attributed."
        "</div>",
        unsafe_allow_html=True,
    )

    st.sidebar.markdown(
        '<div class="rail-user">'
        f'<span class="avatar">{esc(initials(user.get("display_name") or "U"))}</span>'
        '<span class="rail-user-id">'
        f'<strong>{esc(user.get("display_name") or "Member")}</strong>'
        f"<span>{esc(role_label)}</span>"
        "</span></div>",
        unsafe_allow_html=True,
    )

    st.sidebar.button(
        "Sign out",
        key="sign-out",
        use_container_width=True,
        type="secondary",
        on_click=logout,
    )


def set_page(key: str) -> None:
    st.session_state.page = key


def page_head(title: str, sub: str | None = None) -> None:
    body = f"<h1>{esc(title)}</h1>"
    if sub:
        body += f"<p>{esc(sub)}</p>"
    st.markdown(
        '<div class="page-head">'
        f"<div>{body}</div>"
        f'<div class="page-date">{esc(today())}</div>'
        "</div>",
        unsafe_allow_html=True,
    )


def panel(
    title: str | None,
    body: str,
    note: str | None = None,
    link_html: str | None = None,
) -> str:
    head = ""
    if title:
        aside = link_html or (
            f'<span class="panel-note">{esc(note)}</span>' if note else ""
        )
        head = (
            '<div class="panel-head">'
            f"<h2>{esc(title)}</h2>{aside}"
            "</div>"
        )
    return f'<section class="panel">{head}{body}</section>'


def table(
    headers: list[tuple[str, str]],
    rows_html: list[str],
    class_name: str = "",
) -> str:
    head = "".join(
        f'<th class="{esc(css_class)}">{esc(label)}</th>' for label, css_class in headers
    )
    classes = f"table {class_name}".strip()
    return (
        f'<div class="table-wrap"><table class="{classes}">'
        f"<thead><tr>{head}</tr></thead>"
        f"<tbody>{''.join(rows_html)}</tbody>"
        "</table></div>"
    )


def empty_state(title: str, copy: str) -> str:
    return (
        '<div class="empty">'
        f"<h3>{esc(title)}</h3><p>{esc(copy)}</p>"
        "</div>"
    )


def kpi_strip(data: dict[str, Any]) -> str:
    request_rows = rows(data, "requests")
    award_rows = rows(data, "awards")
    order_rows = rows(data, "orders")
    invoice_rows = rows(data, "invoices")

    request_waiting = count_where(request_rows, "status", {"SUBMITTED", "IN_REVIEW"})
    award_waiting = count_where(award_rows, "decision", {"PENDING"})
    invoice_waiting = count_where(
        invoice_rows, "status", {"MATCHED", "PENDING_APPROVAL"}
    )
    waiting = add_counts(request_waiting, award_waiting, invoice_waiting)

    commitments = money_totals(
        order_rows,
        "grand_total",
        {"APPROVED", "ISSUED", "ACKNOWLEDGED", "PARTIALLY_RECEIVED", "FULLY_RECEIVED"},
    )
    in_flight = money_totals(
        invoice_rows,
        "total",
        {"MATCHED", "PENDING_APPROVAL", "APPROVED"},
    )
    posted = money_totals(invoice_rows, "total", {"POSTED"})

    cards = [
        (
            "Waiting on a human",
            "—" if waiting is None else f"{waiting}",
            "Requests, awards and invoice approvals",
        ),
        (
            "Open commitments",
            money_summary(commitments),
            "Purchase orders not yet closed",
        ),
        (
            "Invoices in flight",
            money_summary(in_flight),
            "Matched or approved, not posted",
        ),
        (
            "Posted",
            money_summary(posted),
            "Invoices posted to the ledger",
        ),
    ]
    cells = "".join(
        '<div class="kpi">'
        f'<span class="kpi-label">{esc(label)}</span>'
        f'<span class="kpi-value">{esc(value)}</span>'
        f'<span class="kpi-note">{esc(note)}</span>'
        "</div>"
        for label, value, note in cards
    )
    return f'<div class="kpi-strip">{cells}</div>'


def pipeline(data: dict[str, Any]) -> str:
    request_rows = rows(data, "requests")
    rfq_rows = rows(data, "rfqs")
    award_rows = rows(data, "awards")
    order_rows = rows(data, "orders")
    invoice_rows = rows(data, "invoices")

    stages = [
        (
            "01",
            "Request",
            count_where(request_rows, "status", {"SUBMITTED", "IN_REVIEW"}),
            "Awaiting a decision",
        ),
        (
            "02",
            "Source",
            count_where(rfq_rows, "status", {"OPEN", "EVALUATION"}),
            "Quotes due or in evaluation",
        ),
        (
            "03",
            "Award",
            count_where(award_rows, "decision", {"PENDING"}),
            "Awaiting an approver",
        ),
        (
            "04",
            "Receive",
            count_where(
                order_rows,
                "status",
                {"ISSUED", "ACKNOWLEDGED", "PARTIALLY_RECEIVED"},
            ),
            "Orders in delivery",
        ),
        (
            "05",
            "Settle",
            count_where(
                invoice_rows,
                "status",
                {"MATCHED", "PENDING_APPROVAL", "APPROVED"},
            ),
            "Approve or post",
        ),
    ]
    cells = []
    for num, name, count, note in stages:
        busy = "true" if count is not None and count > 0 else "false"
        cells.append(
            f'<div class="pipe" data-busy="{busy}">'
            f'<span class="pipe-num">{num}</span>'
            f'<span class="pipe-name">{esc(name)}</span>'
            f'<span class="pipe-count">{"—" if count is None else count}</span>'
            f'<span class="pipe-note">{esc(note)}</span>'
            "</div>"
        )
    return f'<div class="pipeline">{"".join(cells)}</div>'


def working_set(data: dict[str, Any]) -> str:
    names = supplier_names(data)
    items: list[dict[str, Any]] = []

    for request in rows(data, "requests") or []:
        if str(request.get("status")) not in {"SUBMITTED", "IN_REVIEW"}:
            continue
        items.append(
            {
                "next": "Approve request",
                "record": link(
                    f"{APP_BASE}/requests/{request.get('id')}",
                    request.get("request_number") or "Request",
                ),
                "sub": request.get("title") or "",
                "context": request.get("department") or "No department",
                "opened": request.get("created_at"),
                "status": request.get("status"),
            }
        )

    for award in rows(data, "awards") or []:
        if str(award.get("decision")) != "PENDING":
            continue
        items.append(
            {
                "next": "Decide award",
                "record": link(
                    f"{APP_BASE}/comparisons/{award.get('comparison_run_id')}",
                    award.get("supplier_name") or "Award",
                ),
                "sub": f"Comparison {str(award.get('comparison_run_id') or '')[:8]}",
                "context": "Award decision",
                "opened": award.get("created_at"),
                "status": award.get("decision"),
            }
        )

    for order in rows(data, "orders") or []:
        if str(order.get("status")) not in {
            "ISSUED",
            "ACKNOWLEDGED",
            "PARTIALLY_RECEIVED",
        }:
            continue
        items.append(
            {
                "next": "Record receipt",
                "record": link(
                    f"{APP_BASE}/purchase-orders/{order.get('id')}",
                    order.get("po_number") or "Purchase order",
                ),
                "sub": names.get(str(order.get("supplier_id")), "Supplier"),
                "context": "Purchase order",
                "opened": order.get("created_at"),
                "status": order.get("status"),
            }
        )

    for invoice in rows(data, "invoices") or []:
        if str(invoice.get("status")) not in {"MATCHED", "PENDING_APPROVAL"}:
            continue
        items.append(
            {
                "next": "Approve invoice",
                "record": link(
                    f"{APP_BASE}/invoices/{invoice.get('id')}",
                    invoice.get("invoice_number") or "Invoice",
                ),
                "sub": names.get(str(invoice.get("supplier_id")), "Supplier"),
                "context": "Invoice",
                "opened": invoice.get("created_at"),
                "status": invoice.get("status"),
            }
        )

    items.sort(key=lambda item: parse_moment(item["opened"]) or datetime.min.replace(tzinfo=UTC))

    if not items:
        body = empty_state(
            "The desk is clear",
            "Nothing is waiting for a human. New requests, matched invoices and proposed awards will appear here.",
        )
        return panel("Working set", body, note="Oldest first")

    visible = items[:8]
    rows_html = []
    for item in visible:
        rows_html.append(
            "<tr>"
            f"<td>{esc(item['next'])}</td>"
            f"<td>{item['record']}<span class=\"row-sub\">{esc(item['sub'])}</span></td>"
            f"<td>{esc(item['context'])}</td>"
            f"<td>{esc(format_day(item['opened']))}</td>"
            f"<td>{status_pill(item['status'])}</td>"
            "</tr>"
        )
    body = table(
        [
            ("Next step", ""),
            ("Record", ""),
            ("Context", ""),
            ("Opened", ""),
            ("Status", ""),
        ],
        rows_html,
        "working-set",
    )
    note = f"{len(items)} waiting" if len(items) != 1 else "1 waiting"
    return panel("Working set", body, note=note)


def recent_requests(data: dict[str, Any]) -> str:
    request_rows = rows(data, "requests")
    if request_rows is None:
        body = empty_state(
            "Requests are not visible",
            "Your role cannot read purchase requests in this workspace.",
        )
        return panel("Recent requests", body)

    ordered = sorted(
        request_rows,
        key=lambda row: parse_moment(row.get("created_at")) or datetime.min.replace(tzinfo=UTC),
        reverse=True,
    )[:5]
    if not ordered:
        body = empty_state(
            "No requests yet",
            "A request is the only door into procurement. It carries the budget, the specification and the hard constraints.",
        )
        return panel("Recent requests", body)

    rows_html = []
    for request in ordered:
        rows_html.append(
            "<tr>"
            f"<td>{link(APP_BASE + '/requests/' + str(request.get('id')), request.get('title') or 'Request')}"
            f"<span class=\"row-sub\">{esc(request.get('request_number') or '')}</span></td>"
            f"<td>{esc(request.get('department') or '—')}</td>"
            f"<td>{esc(format_day(request.get('required_by')))}</td>"
            f"<td class=\"num\">{money(request.get('total_estimate'), request.get('currency') or 'USD')}</td>"
            f"<td>{status_pill(request.get('status'))}</td>"
            "</tr>"
        )
    body = table(
        [
            ("Request", ""),
            ("Department", ""),
            ("Required by", ""),
            ("Estimate", "num"),
            ("Status", ""),
        ],
        rows_html,
        "recent-table",
    )
    all_link = (
        f'<a class="panel-link" href="{esc(APP_BASE)}/requests">All requests</a>'
        if APP_BASE
        else '<span class="panel-note">Latest five</span>'
    )
    return panel("Recent requests", body, link_html=all_link)


def commitment_bars(data: dict[str, Any]) -> str:
    order_rows = rows(data, "orders")
    if order_rows is None:
        body = empty_state(
            "Commitments are not visible",
            "Your role cannot read purchase orders in this workspace.",
        )
        return panel("Open commitments", body)

    names = supplier_names(data)
    open_statuses = {
        "APPROVED",
        "ISSUED",
        "ACKNOWLEDGED",
        "PARTIALLY_RECEIVED",
        "FULLY_RECEIVED",
    }
    totals: dict[tuple[str, str], Decimal] = defaultdict(lambda: Decimal("0"))
    for order in order_rows:
        if str(order.get("status")) not in open_statuses:
            continue
        try:
            amount = Decimal(str(order.get("grand_total") or "0"))
        except (InvalidOperation, ValueError):
            continue
        supplier = names.get(str(order.get("supplier_id")), "Supplier")
        currency = str(order.get("currency") or "USD").upper()
        totals[(supplier, currency)] += amount

    if not totals:
        body = empty_state(
            "No open commitments",
            "Issued purchase orders appear here with the amount still committed.",
        )
        return panel("Open commitments", body, note="Purchase orders not closed")

    largest = max(totals.values())
    rows_html = []
    for (supplier, currency), amount in sorted(
        totals.items(), key=lambda item: item[1], reverse=True
    )[:5]:
        pct = (amount / largest * 100) if largest else 0
        rows_html.append(
            '<div class="bar-row">'
            f'<div><span class="bar-name">{esc(supplier)}</span>'
            f'<span class="bar-track"><span class="bar-fill" style="width: {pct:.1f}%"></span></span></div>'
            f'<div class="bar-amount">{money(amount, currency)}</div>'
            "</div>"
        )
    body = f'<div class="panel-body">{"".join(rows_html)}</div>'
    return panel(
        "Open commitments",
        body,
        note="Open purchase orders, by currency",
    )


def decision_note() -> str:
    steps = [
        ("01", "Mandatory requirements filter the field. Unknown is not a pass."),
        ("02", "Total cost of ownership compares what the company actually pays."),
        ("03", "One person proposes an award; a different person decides it."),
        ("04", "An invoice cannot post without a version-bound human approval."),
        ("05", "Posting is idempotent; retries return the same journal."),
    ]
    items = "".join(
        f'<li><span class="note-idx">{num}</span><span>{esc(text)}</span></li>'
        for num, text in steps
    )
    return (
        '<aside class="note">'
        "<h2>How this system decides</h2>"
        f"<ol>{items}</ol>"
        "</aside>"
    )


def no_access(label: str) -> None:
    st.markdown(
        panel(
            "Not available to this role",
            empty_state(
                f"You cannot read {label}",
                "The workflow API enforces the permission. Ask an administrator if you need access.",
            ),
        ),
        unsafe_allow_html=True,
    )


def filter_row(
    search_label: str,
    placeholder: str,
    search_key: str,
    select_label: str,
    options: list[str],
    select_key: str,
) -> tuple[str, str]:
    left, right = st.columns([2.2, 1], gap="medium")
    with left:
        search = st.text_input(
            search_label,
            placeholder=placeholder,
            key=search_key,
        )
    with right:
        choice = st.selectbox(select_label, options, key=select_key)
    return search, choice


def overview(data: dict[str, Any]) -> None:
    page_head(
        "Procurement overview",
        "A live view of what is waiting for a person and what the ledger already knows. Every number below is read from a record.",
    )
    st.markdown(kpi_strip(data), unsafe_allow_html=True)
    st.markdown(pipeline(data), unsafe_allow_html=True)

    left, right = st.columns([1.55, 0.9], gap="large")
    with left:
        st.markdown(working_set(data), unsafe_allow_html=True)
        st.markdown(recent_requests(data), unsafe_allow_html=True)
    with right:
        st.markdown(decision_note(), unsafe_allow_html=True)
        st.markdown(commitment_bars(data), unsafe_allow_html=True)


def search_page() -> None:
    page_head(
        "Search",
        "Find a request, supplier, RFQ, award, order or invoice. Results never cross the organisation or your permissions.",
    )
    with st.form("global-search", clear_on_submit=False):
        search_col, action_col = st.columns(
            [5, 1], gap="small", vertical_alignment="bottom"
        )
        with search_col:
            query = st.text_input(
                "Search records",
                placeholder="Number, title, supplier or department",
                key="global-search-input",
            )
        with action_col:
            submitted = st.form_submit_button(
                "Search", type="primary", use_container_width=True
            )
    if submitted:
        st.session_state.global_search_term = query.strip()

    term = st.session_state.get("global_search_term", "")
    if len(term) < 2:
        st.markdown(
            panel(
                None,
                empty_state(
                    "Search the record",
                    "A request number, a supplier name, an invoice number or a department is enough. Type at least two characters.",
                ),
            ),
            unsafe_allow_html=True,
        )
        return

    try:
        payload = fetch_cached(
            st.session_state.token, f"/search?q={quote(term)}"
        )
    except SessionExpired:
        raise
    except (ApiFailure, PermissionDenied) as exc:
        st.markdown(f'<div class="error-box">{esc(exc)}</div>', unsafe_allow_html=True)
        return

    results = payload.get("results") or []
    if not results:
        st.markdown(
            panel(
                None,
                empty_state(
                    "Nothing matches",
                    f"No record you can read contains “{term}”. Try a shorter term.",
                ),
            ),
            unsafe_allow_html=True,
        )
        return

    type_labels = {
        "request": "Request",
        "supplier": "Supplier",
        "rfq": "RFQ",
        "award": "Award",
        "purchase_order": "Purchase order",
        "invoice": "Invoice",
    }
    routes = {
        "request": "/requests/",
        "supplier": "/suppliers/",
        "rfq": "/rfqs/",
        "award": "/comparisons/",
        "purchase_order": "/purchase-orders/",
        "invoice": "/invoices/",
    }
    rows_html = []
    for result in results:
        kind = str(result.get("type") or "")
        label = type_labels.get(kind, humanize(kind))
        route = routes.get(kind)
        record = (
            link(f"{APP_BASE}{route}{result.get('id')}", result.get("title") or label)
            if route
            else esc(result.get("title") or label)
        )
        detail = result.get("created_at")
        amount = result.get("amount")
        detail_html = esc(format_day(detail) if detail else "—")
        if amount:
            detail_html += (
                f'<span class="row-sub">{money(amount, result.get("currency") or "USD")}</span>'
            )
        rows_html.append(
            "<tr>"
            f"<td>{esc(label)}</td>"
            f'<td>{record}<span class="row-sub">{esc(result.get("subtitle") or "")}</span></td>'
            f"<td>{detail_html}</td>"
            f"<td>{status_pill(result.get('status'))}</td>"
            "</tr>"
        )
    body = table(
        [
            ("Type", ""),
            ("Record", ""),
            ("Detail", ""),
            ("Status", ""),
        ],
        rows_html,
        "search-table",
    )
    st.markdown(
        f'<p class="count-line">{len(results)} result{"s" if len(results) != 1 else ""} for “{esc(term)}”</p>',
        unsafe_allow_html=True,
    )
    st.markdown(panel(None, body), unsafe_allow_html=True)


def requests_page(data: dict[str, Any], perms: set[str]) -> None:
    if "request:read" not in perms:
        no_access("purchase requests")
        return
    page_head(
        "Purchase requests",
        "Every purchase starts as a stated need with a budget, a specification and the constraints a supplier must meet.",
    )
    request_rows = rows(data, "requests")
    if request_rows is None:
        st.markdown(
            panel(
                "Requests",
                empty_state(
                    "Requests are not available",
                    "The API did not return request data. The rest of the dashboard is unaffected.",
                ),
            ),
            unsafe_allow_html=True,
        )
        return

    status_options = [
        "All statuses",
        "Draft",
        "Submitted",
        "In review",
        "Approved",
        "Sourcing",
        "Ordered",
        "Closed",
        "Rejected",
    ]
    search, status_choice = filter_row(
        "Search requests",
        "Number, title or department",
        "requests-search",
        "Status",
        status_options,
        "requests-status",
    )

    filtered = request_rows
    if search.strip():
        needle = search.strip().lower()
        filtered = [
            row
            for row in filtered
            if any(
                needle in str(row.get(field) or "").lower()
                for field in ("request_number", "title", "department")
            )
        ]
    if status_choice != "All statuses":
        want = status_choice.upper().replace(" ", "_")
        filtered = [row for row in filtered if str(row.get("status")) == want]

    filtered = sorted(
        filtered,
        key=lambda row: parse_moment(row.get("created_at")) or datetime.min.replace(tzinfo=UTC),
        reverse=True,
    )

    st.markdown(
        f'<p class="count-line">{len(filtered)} of {len(request_rows)} requests</p>',
        unsafe_allow_html=True,
    )

    if not filtered:
        body = empty_state(
            "Nothing matches",
            "Try a different search term or status.",
        )
        st.markdown(panel(None, body), unsafe_allow_html=True)
        return

    rows_html = []
    for request in filtered:
        rows_html.append(
            "<tr>"
            f"<td>{link(APP_BASE + '/requests/' + str(request.get('id')), request.get('request_number') or 'Request')}"
            f"<span class=\"row-sub\">{esc(request.get('title') or '')}</span></td>"
            f"<td>{status_pill(request.get('status'))}</td>"
            f"<td>{esc(request.get('department') or '—')}</td>"
            f"<td>{esc(format_day(request.get('required_by')))}</td>"
            f"<td class=\"num\">{money(request.get('total_estimate'), request.get('currency') or 'USD')}</td>"
            "</tr>"
        )
    body = table(
        [
            ("Request", ""),
            ("Status", ""),
            ("Department", ""),
            ("Required by", ""),
            ("Estimate", "num"),
        ],
        rows_html,
        "requests-table",
    )
    st.markdown(panel(None, body), unsafe_allow_html=True)


def orders_page(data: dict[str, Any], perms: set[str]) -> None:
    if "po:read" not in perms:
        no_access("purchase orders")
        return
    page_head(
        "Purchase orders",
        "A purchase order is the company's commitment. It comes from an approved award, never from a model.",
    )
    order_rows = rows(data, "orders")
    if order_rows is None:
        st.markdown(
            panel(
                "Purchase orders",
                empty_state(
                    "Orders are not available",
                    "The API did not return purchase order data.",
                ),
            ),
            unsafe_allow_html=True,
        )
        return

    names = supplier_names(data)
    search, status_choice = filter_row(
        "Search orders",
        "Order number or supplier",
        "orders-search",
        "Status",
        ["All statuses", "Draft", "Approved", "Issued", "Partially received", "Fully received", "Closed", "Rejected"],
        "orders-status",
    )

    filtered = order_rows
    if search.strip():
        needle = search.strip().lower()
        filtered = [
            row
            for row in filtered
            if needle in str(row.get("po_number") or "").lower()
            or needle in names.get(str(row.get("supplier_id")), "").lower()
        ]
    if status_choice != "All statuses":
        want = status_choice.upper().replace(" ", "_")
        filtered = [row for row in filtered if str(row.get("status")) == want]

    filtered = sorted(
        filtered,
        key=lambda row: parse_moment(row.get("created_at")) or datetime.min.replace(tzinfo=UTC),
        reverse=True,
    )
    st.markdown(
        f'<p class="count-line">{len(filtered)} of {len(order_rows)} purchase orders</p>',
        unsafe_allow_html=True,
    )
    if not filtered:
        st.markdown(
            panel(
                "Purchase orders",
                empty_state("Nothing matches", "Try a different search term or status."),
            ),
            unsafe_allow_html=True,
        )
        return

    rows_html = []
    for order in filtered:
        rows_html.append(
            "<tr>"
            f"<td>{link(APP_BASE + '/purchase-orders/' + str(order.get('id')), order.get('po_number') or 'Order')}"
            f"<span class=\"row-sub\">{esc(names.get(str(order.get('supplier_id')), 'Supplier'))}</span></td>"
            f"<td>{status_pill(order.get('status'))}</td>"
            f"<td>{esc(format_day(order.get('expected_delivery')))}</td>"
            f"<td>{esc(order.get('payment_terms') or '—')}</td>"
            f"<td class=\"num\">{money(order.get('grand_total'), order.get('currency') or 'USD')}</td>"
            "</tr>"
        )
    body = table(
        [
            ("Order", ""),
            ("Status", ""),
            ("Expected delivery", ""),
            ("Terms", ""),
            ("Grand total", "num"),
        ],
        rows_html,
        "orders-table",
    )
    st.markdown(panel(None, body), unsafe_allow_html=True)


def invoices_page(data: dict[str, Any], perms: set[str]) -> None:
    if "invoice:read" not in perms:
        no_access("invoices")
        return
    page_head(
        "Invoices",
        "An invoice is a claim against a commitment. It is matched to the order and receipt before a person approves it.",
    )
    invoice_rows = rows(data, "invoices")
    if invoice_rows is None:
        st.markdown(
            panel(
                "Invoices",
                empty_state(
                    "Invoices are not available",
                    "The API did not return invoice data.",
                ),
            ),
            unsafe_allow_html=True,
        )
        return

    names = supplier_names(data)
    search, status_choice = filter_row(
        "Search invoices",
        "Invoice number or supplier",
        "invoices-search",
        "Status",
        ["All statuses", "Uploaded", "Needs review", "Matched", "Exception", "Pending approval", "Approved", "Posted", "Rejected"],
        "invoices-status",
    )

    filtered = invoice_rows
    if search.strip():
        needle = search.strip().lower()
        filtered = [
            row
            for row in filtered
            if needle in str(row.get("invoice_number") or "").lower()
            or needle in names.get(str(row.get("supplier_id")), "").lower()
        ]
    if status_choice != "All statuses":
        want = status_choice.upper().replace(" ", "_")
        filtered = [row for row in filtered if str(row.get("status")) == want]

    filtered = sorted(
        filtered,
        key=lambda row: parse_moment(row.get("created_at")) or datetime.min.replace(tzinfo=UTC),
        reverse=True,
    )
    st.markdown(
        f'<p class="count-line">{len(filtered)} of {len(invoice_rows)} invoices</p>',
        unsafe_allow_html=True,
    )
    if not filtered:
        st.markdown(
            panel(
                "Invoices",
                empty_state("Nothing matches", "Try a different search term or status."),
            ),
            unsafe_allow_html=True,
        )
        return

    rows_html = []
    for invoice in filtered:
        matches = invoice.get("matches") or []
        match = matches[0] if matches else None
        match_text = humanize(match.get("outcome")) if match else "Not matched"
        rows_html.append(
            "<tr>"
            f"<td>{link(APP_BASE + '/invoices/' + str(invoice.get('id')), invoice.get('invoice_number') or 'Invoice')}"
            f"<span class=\"row-sub\">{esc(names.get(str(invoice.get('supplier_id')), 'Supplier'))}</span></td>"
            f"<td>{status_pill(invoice.get('status'))}</td>"
            f"<td>{esc(format_day(invoice.get('due_date')))}</td>"
            f"<td>{esc(match_text)}</td>"
            f"<td class=\"num\">{money(invoice.get('total'), invoice.get('currency') or 'USD')}</td>"
            "</tr>"
        )
    body = table(
        [
            ("Invoice", ""),
            ("Status", ""),
            ("Due", ""),
            ("Match", ""),
            ("Total", "num"),
        ],
        rows_html,
        "invoices-table",
    )
    st.markdown(panel(None, body), unsafe_allow_html=True)


def awards_page(data: dict[str, Any], perms: set[str]) -> None:
    if "comparison:read" not in perms:
        no_access("awards")
        return
    page_head(
        "Award decisions",
        "A proposal is not an award. Each record keeps the comparison it came from, the decision and the reason.",
    )
    award_rows = rows(data, "awards")
    if award_rows is None:
        st.markdown(
            panel(
                "Award decisions",
                empty_state(
                    "Awards are not available",
                    "The API did not return award data.",
                ),
            ),
            unsafe_allow_html=True,
        )
        return

    search, decision_choice = filter_row(
        "Search awards",
        "Supplier or rationale",
        "awards-search",
        "Decision",
        ["All decisions", "Pending", "Approved", "Rejected"],
        "awards-decision",
    )
    filtered = award_rows
    if search.strip():
        needle = search.strip().lower()
        filtered = [
            row
            for row in filtered
            if needle in str(row.get("supplier_name") or "").lower()
            or needle in str(row.get("rationale") or "").lower()
        ]
    if decision_choice != "All decisions":
        want = decision_choice.upper()
        filtered = [row for row in filtered if str(row.get("decision")) == want]

    st.markdown(
        f'<p class="count-line">{len(filtered)} of {len(award_rows)} award decisions</p>',
        unsafe_allow_html=True,
    )
    if not filtered:
        st.markdown(
            panel(
                "Award decisions",
                empty_state("Nothing matches", "Try a different search term or decision."),
            ),
            unsafe_allow_html=True,
        )
        return

    rows_html = []
    for award in filtered:
        rationale = esc(award.get("rationale") or "No rationale recorded.")
        rows_html.append(
            "<tr>"
            f"<td>{link(APP_BASE + '/comparisons/' + str(award.get('comparison_run_id')), award.get('supplier_name') or 'Award')}"
            f"<span class=\"row-sub\">Comparison {esc(str(award.get('comparison_run_id') or '')[:8])}</span></td>"
            f"<td>{status_pill(award.get('decision'))}</td>"
            f"<td>{esc(format_moment(award.get('created_at')))}</td>"
            f"<td>{esc(format_moment(award.get('decided_at')))}</td>"
            f"<td><p class=\"rationale\">{rationale}</p></td>"
            "</tr>"
        )
    body = table(
        [
            ("Supplier", ""),
            ("Decision", ""),
            ("Proposed", ""),
            ("Decided", ""),
            ("Rationale", ""),
        ],
        rows_html,
        "awards-table",
    )
    st.markdown(panel(None, body), unsafe_allow_html=True)


def suppliers_page(data: dict[str, Any], perms: set[str]) -> None:
    if "supplier:read" not in perms:
        no_access("suppliers")
        return
    page_head(
        "Suppliers",
        "A supplier record is a set of claims and evidence. Discovery tests the evidence; it does not take the claim on trust.",
    )
    supplier_rows = rows(data, "suppliers")
    if supplier_rows is None:
        st.markdown(
            panel(
                "Suppliers",
                empty_state(
                    "Suppliers are not available",
                    "The API did not return supplier data.",
                ),
            ),
            unsafe_allow_html=True,
        )
        return

    search, status_choice = filter_row(
        "Search suppliers",
        "Name, country or city",
        "suppliers-search",
        "Status",
        ["All statuses", "Draft", "Active", "Suspended", "Archived"],
        "suppliers-status",
    )
    filtered = supplier_rows
    if search.strip():
        needle = search.strip().lower()
        filtered = [
            row
            for row in filtered
            if any(
                needle in str(row.get(field) or "").lower()
                for field in ("legal_name", "display_name", "country", "city", "region")
            )
        ]
    if status_choice != "All statuses":
        want = status_choice.upper()
        filtered = [row for row in filtered if str(row.get("status")) == want]

    st.markdown(
        f'<p class="count-line">{len(filtered)} of {len(supplier_rows)} suppliers</p>',
        unsafe_allow_html=True,
    )
    if not filtered:
        st.markdown(
            panel(
                "Suppliers",
                empty_state("Nothing matches", "Try a different search term or status."),
            ),
            unsafe_allow_html=True,
        )
        return

    rows_html = []
    for supplier in filtered:
        location = ", ".join(
            str(part)
            for part in (
                supplier.get("city") or supplier.get("region"),
                supplier.get("country"),
            )
            if part
        ) or "—"
        bank = (
            "Bank details on file"
            if supplier.get("bank_details_recorded")
            else "No bank details"
        )
        rows_html.append(
            "<tr>"
            f"<td>{link(APP_BASE + '/suppliers/' + str(supplier.get('id')), supplier.get('display_name') or supplier.get('legal_name') or 'Supplier')}"
            f"<span class=\"row-sub\">{esc(bank)}</span></td>"
            f"<td>{esc(location)}</td>"
            f"<td>{status_pill(supplier.get('status'))}</td>"
            f"<td class=\"num\">{esc(supplier.get('typical_lead_time_days') if supplier.get('typical_lead_time_days') is not None else '—')}{' d' if supplier.get('typical_lead_time_days') is not None else ''}</td>"
            f"<td>{esc(supplier.get('payment_terms') or '—')}</td>"
            "</tr>"
        )
    body = table(
        [
            ("Supplier", ""),
            ("Location", ""),
            ("Status", ""),
            ("Lead time", "num"),
            ("Terms", ""),
        ],
        rows_html,
        "suppliers-table",
    )
    st.markdown(panel(None, body), unsafe_allow_html=True)


def rfqs_page(data: dict[str, Any], perms: set[str]) -> None:
    if "rfq:read" not in perms:
        no_access("requests for quotation")
        return
    page_head(
        "Requests for quotation",
        "An RFQ fixes what each invited supplier is quoting against. Offers are evidence, not a winner.",
    )
    rfq_rows = rows(data, "rfqs")
    if rfq_rows is None:
        st.markdown(
            panel(
                "Requests for quotation",
                empty_state(
                    "RFQs are not available",
                    "The API did not return RFQ data.",
                ),
            ),
            unsafe_allow_html=True,
        )
        return

    search = st.text_input(
        "Search RFQs",
        placeholder="RFQ number",
        key="rfqs-search",
    )
    filtered = rfq_rows
    if search.strip():
        needle = search.strip().lower()
        filtered = [
            row for row in filtered if needle in str(row.get("rfq_number") or "").lower()
        ]

    st.markdown(
        f'<p class="count-line">{len(filtered)} of {len(rfq_rows)} RFQs</p>',
        unsafe_allow_html=True,
    )
    if not filtered:
        st.markdown(
            panel(
                "Requests for quotation",
                empty_state("Nothing matches", "Try a different search term."),
            ),
            unsafe_allow_html=True,
        )
        return

    rows_html = []
    for rfq in filtered:
        rows_html.append(
            "<tr>"
            f"<td>{link(APP_BASE + '/rfqs/' + str(rfq.get('id')), rfq.get('rfq_number') or 'RFQ')}</td>"
            f"<td>{status_pill(rfq.get('status'))}</td>"
            f"<td>{esc(format_moment(rfq.get('response_deadline')))}</td>"
            f"<td class=\"num\">{esc(len(rfq.get('invitations') or []))}</td>"
            f"<td>{esc(format_day(rfq.get('created_at')))}</td>"
            "</tr>"
        )
    body = table(
        [
            ("RFQ", ""),
            ("Status", ""),
            ("Deadline", ""),
            ("Invited", "num"),
            ("Created", ""),
        ],
        rows_html,
        "rfqs-table",
    )
    st.markdown(panel(None, body), unsafe_allow_html=True)


def ledger_page(perms: set[str]) -> None:
    if "ledger:read" not in perms:
        no_access("the ledger")
        return
    page_head(
        "General ledger",
        "Only approved invoices reach this page. Each posting is immutable, balanced and idempotent.",
    )
    try:
        accounts = fetch_cached(st.session_state.token, "/ledger/trial-balance")
        entries = fetch_cached(st.session_state.token, "/ledger")
    except SessionExpired:
        raise
    except (ApiFailure, PermissionDenied) as exc:
        st.markdown(f'<div class="error-box">{esc(exc)}</div>', unsafe_allow_html=True)
        return

    account_rows = accounts.get("accounts") or []
    if account_rows:
        rows_html = []
        for account in account_rows:
            currency = account.get("currency") or "USD"
            rows_html.append(
                "<tr>"
                f"<td class=\"mono\">{esc(account.get('account_code'))}</td>"
                f"<td class=\"num\">{money(account.get('debit'), currency)}</td>"
                f"<td class=\"num\">{money(account.get('credit'), currency)}</td>"
                f"<td class=\"num\">{money(account.get('balance'), currency)}</td>"
                "</tr>"
            )
        body = table(
            [
                ("Account", ""),
                ("Debit", "num"),
                ("Credit", "num"),
                ("Balance", "num"),
            ],
            rows_html,
        )
        st.markdown(panel("Trial balance", body), unsafe_allow_html=True)
    else:
        st.markdown(
            panel(
                "Trial balance",
                empty_state(
                    "No postings yet",
                    "Approve and post an invoice to open the ledger. Debits and credits appear here by account.",
                ),
            ),
            unsafe_allow_html=True,
        )

    entry_rows = entries.get("entries") or []
    if entry_rows:
        rows_html = []
        for entry in entry_rows[:100]:
            currency = entry.get("currency") or "USD"
            rows_html.append(
                "<tr>"
                f"<td>{esc(format_moment(entry.get('posted_at')))}</td>"
                f"<td>{esc(entry.get('posting_reference') or '—')}</td>"
                f"<td class=\"mono\">{esc(entry.get('account_code'))}</td>"
                f"<td>{esc(entry.get('description') or '')}</td>"
                f"<td class=\"num\">{money(entry.get('debit'), currency)}</td>"
                f"<td class=\"num\">{money(entry.get('credit'), currency)}</td>"
                "</tr>"
            )
        body = table(
            [
                ("Posted", ""),
                ("Reference", ""),
                ("Account", ""),
                ("Description", ""),
                ("Debit", "num"),
                ("Credit", "num"),
            ],
            rows_html,
        )
        st.markdown(panel("Journal entries", body), unsafe_allow_html=True)
    else:
        st.markdown(
            panel(
                "Journal entries",
                empty_state(
                    "The journal is empty",
                    "Postings appear here once an invoice has been approved and posted.",
                ),
            ),
            unsafe_allow_html=True,
        )


def audit_page(perms: set[str]) -> None:
    if "audit:read" not in perms:
        no_access("the audit trail")
        return
    page_head(
        "Audit trail",
        "Who did what, to which object, at which version. The record is written by the service layer, not the UI.",
    )
    try:
        payload = fetch_cached(st.session_state.token, "/audit?limit=100")
    except SessionExpired:
        raise
    except (ApiFailure, PermissionDenied) as exc:
        st.markdown(f'<div class="error-box">{esc(exc)}</div>', unsafe_allow_html=True)
        return

    events = payload.get("events") or []
    if not events:
        st.markdown(
            panel(
                None,
                empty_state(
                    "No events yet",
                    "Actions appear here as soon as a record is created or changed.",
                ),
            ),
            unsafe_allow_html=True,
        )
        return

    rows_html = []
    for event in events:
        versions = "—"
        if event.get("before_version") is not None or event.get("after_version") is not None:
            versions = f'{event.get("before_version") or "—"} → {event.get("after_version") or "—"}'
        rows_html.append(
            "<tr>"
            f"<td>{esc(format_moment(event.get('occurred_at')))}</td>"
            f"<td><span class=\"mono\">{esc(event.get('action') or '')}</span>"
            f"<span class=\"row-sub\">{esc(event.get('actor_email') or '')}</span></td>"
            f"<td>{esc(event.get('object_type') or '')}"
            f"<span class=\"row-sub\">{esc(str(event.get('object_id') or '')[:8])}</span></td>"
            f"<td class=\"mono\">{esc(versions)}</td>"
            "</tr>"
        )
    body = table(
        [
            ("When", ""),
            ("Action", ""),
            ("Object", ""),
            ("Version", ""),
        ],
        rows_html,
        "audit-table",
    )
    st.markdown(panel(None, body), unsafe_allow_html=True)


def footer(me: dict) -> None:
    organization = me.get("organization", {}).get("name") or "Workspace"
    st.markdown(
        '<footer class="footline">'
        f"<span>ProcuraOS, {esc(organization)}</span>"
        "<span>Humans approve. The ledger remembers.</span>"
        "</footer>",
        unsafe_allow_html=True,
    )


def _setting(name: str) -> str | None:
    value = os.getenv(name)
    if value:
        return value.strip()
    try:
        secret = st.secrets.get(name)
    except Exception:
        return None
    return str(secret).strip() if secret else None


@st.cache_resource(show_spinner=False)
def _runtime() -> dict[str, Any]:
    configured_api = _setting("PROCURAOS_API_URL")
    configured_app = _setting("PROCURAOS_APP_URL")

    if configured_api:
        return {
            "api": configured_api.rstrip("/"),
            "app": (configured_app or "http://localhost:3000").rstrip("/"),
            "demo": False,
            "error": None,
        }

    default_api = "http://localhost:8000/api/v1"
    if api_reachable(default_api):
        return {
            "api": default_api,
            "app": (configured_app or "http://localhost:3000").rstrip("/"),
            "demo": False,
            "error": None,
        }

    # Streamlit Cloud cannot reach the developer's localhost. Start the real
    # ProcuraOS API in-process against a disposable, seeded SQLite database.
    try:
        demo_api = ensure_demo_api()
        return {
            "api": demo_api,
            "app": (configured_app or "").rstrip("/"),
            "demo": True,
            "error": None,
        }
    except Exception as exc:  # pragma: no cover - deployment-specific
        return {
            "api": default_api,
            "app": (configured_app or "http://localhost:3000").rstrip("/"),
            "demo": False,
            "error": f"The bundled demo API could not start: {exc}",
        }


def login_view() -> None:
    st.markdown(
        "<style>[data-testid=\"stSidebar\"], [data-testid=\"stExpandSidebarButton\"] { display: none !important; }</style>",
        unsafe_allow_html=True,
    )
    left, right = st.columns([1.08, 0.92], gap="large")
    with left:
        st.markdown(
            '<div class="login-left">'
            '<div class="brand"><b>Procura</b><span>OS</span></div>'
            '<div class="login-copy">'
            "<h1>Nothing bought without a decision.</h1>"
            "<p>A live view of what is waiting for a person and what the ledger already knows. Approvals and postings stay in the workflow.</p>"
            '<div class="login-trace">'
            '<div class="login-trace-row"><span class="trace-idx">01</span><span><strong class="trace-label">Request the need</strong><span class="trace-note">Budget, specification and constraints</span></span></div>'
            '<div class="login-trace-row"><span class="trace-idx">02</span><span><strong class="trace-label">Compare the total cost</strong><span class="trace-note">Landed cost, lead time and evidence</span></span></div>'
            '<div class="login-trace-row"><span class="trace-idx">03</span><span><strong class="trace-label">A person approves</strong><span class="trace-note">Version-bound and attributed</span></span></div>'
            "</div>"
            "</div>"
            f'<p class="login-foot">{"Bundled demo data. The workflow is not connected here." if DEMO_MODE else "Read-only. Every number on this dashboard is read from a record."}</p>'
            "</div>",
            unsafe_allow_html=True,
        )
    with right:
        st.markdown('<div class="login-spacer"></div>', unsafe_allow_html=True)
        st.markdown(
            '<div class="login-form"><h2>Sign in</h2>'
            '<p class="sub">Your role decides what you can see and do.</p></div>',
            unsafe_allow_html=True,
        )
        if STARTUP_ERROR:
            st.markdown(
                f'<div class="form-error">{esc(STARTUP_ERROR)}</div>',
                unsafe_allow_html=True,
            )
        error = st.session_state.get("login_error")
        if error:
            st.markdown(
                f'<div class="form-error">{esc(error)}</div>',
                unsafe_allow_html=True,
            )
        if "login-email" not in st.session_state:
            st.session_state["login-email"] = "buyer@demo.procuraos.dev"
        with st.form("login-form", clear_on_submit=False):
            email = st.text_input("Work email", key="login-email")
            password = st.text_input("Password", type="password", key="login-password")
            submitted = st.form_submit_button(
                "Sign in", use_container_width=True, type="primary"
            )
        if submitted:
            error = login(email, password)
            if error:
                st.session_state.login_error = error
                st.rerun()
            else:
                st.rerun()
        st.markdown(
            '<div class="demo-note">'
            "Demo seed, if you ran scripts/seed_demo.py."
            "<br><code>buyer@demo.procuraos.dev</code><code>DemoPass123!</code>"
            "</div>",
            unsafe_allow_html=True,
        )


def main() -> None:
    st.set_page_config(
        page_title="ProcuraOS — Procurement overview",
        layout="wide",
        initial_sidebar_state="auto",
    )

    global API_BASE, APP_BASE, DEMO_MODE, STARTUP_ERROR
    runtime = _runtime()
    API_BASE = runtime["api"]
    APP_BASE = runtime["app"]
    DEMO_MODE = runtime["demo"]
    STARTUP_ERROR = runtime["error"]

    st.markdown(f"<style>{CSS}</style>", unsafe_allow_html=True)

    token = st.session_state.get("token")
    me = st.session_state.get("me")
    if not token or not me:
        login_view()
        return

    perms = set(me.get("permissions") or [])
    try:
        data, errors = load_core(perms)
    except SessionExpired:
        st.session_state.clear()
        fetch_cached.clear()
        st.session_state.login_error = "Your session expired. Sign in again."
        st.rerun()
        return

    sidebar(me, perms, data)

    page = st.session_state.get("page", "overview")
    allowed = {item[0] for _group, items in NAV for item in items if not item[2] or item[2] in perms}
    if page not in allowed:
        page = "overview"
        st.session_state.page = page

    if errors:
        st.markdown(
            f'<div class="error-box">{esc(errors[0])}</div>',
            unsafe_allow_html=True,
        )

    if page == "overview":
        overview(data)
    elif page == "search":
        search_page()
    elif page == "requests":
        requests_page(data, perms)
    elif page == "suppliers":
        suppliers_page(data, perms)
    elif page == "rfqs":
        rfqs_page(data, perms)
    elif page == "awards":
        awards_page(data, perms)
    elif page == "orders":
        orders_page(data, perms)
    elif page == "invoices":
        invoices_page(data, perms)
    elif page == "ledger":
        ledger_page(perms)
    elif page == "audit":
        audit_page(perms)

    footer(me)


if __name__ == "__main__":
    main()
