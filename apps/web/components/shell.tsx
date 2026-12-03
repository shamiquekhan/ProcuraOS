"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useState } from "react";

import { useAuth } from "@/lib/auth";
import { api } from "@/lib/api";
import type { Award, Invoice, PurchaseOrder, PurchaseRequest } from "@/lib/types";

type NavItem = {
  href: string;
  label: string;
  permission?: string;
  icon: keyof typeof ICONS;
  /** Key into the pending-count map. Only set where a count means "work to do". */
  badge?: "queue" | "requests" | "awards" | "orders" | "invoices";
};

type NavGroup = { label: string; items: NavItem[] };

const GROUPS: NavGroup[] = [
  {
    label: "Workspace",
    items: [
      { href: "/", label: "Overview", icon: "overview" },
      { href: "/queue", label: "Your queue", icon: "queue", badge: "queue" },
      { href: "/insights", label: "Insights", permission: "analytics:read", icon: "insights" },
      { href: "/requests", label: "Requests", permission: "request:read", icon: "requests", badge: "requests" },
      { href: "/search", label: "Search", icon: "search" },
      { href: "/suppliers", label: "Suppliers", permission: "supplier:read", icon: "suppliers" },
    ],
  },
  {
    label: "Sourcing",
    items: [
      { href: "/rfqs", label: "RFQs", permission: "rfq:read", icon: "rfqs" },
      { href: "/awards", label: "Awards", permission: "comparison:read", icon: "awards", badge: "awards" },
    ],
  },
  {
    label: "Transactions",
    items: [
      { href: "/purchase-orders", label: "Purchase orders", permission: "po:read", icon: "orders", badge: "orders" },
      { href: "/invoices", label: "Invoices", permission: "invoice:read", icon: "invoices", badge: "invoices" },
      { href: "/ledger", label: "Ledger", permission: "ledger:read", icon: "ledger" },
    ],
  },
  {
    label: "Governance",
    items: [{ href: "/audit", label: "Audit trail", permission: "audit:read", icon: "audit" }],
  },
];

/* Line icons, 16px on a 24px grid, 1.6 stroke. One family, one weight —
 * the rail should read as a set, not a sticker sheet. */
const ICONS = {
  overview: (
    <>
      <rect x="3" y="3" width="7.5" height="7.5" rx="1" />
      <rect x="13.5" y="3" width="7.5" height="7.5" rx="1" />
      <rect x="3" y="13.5" width="7.5" height="7.5" rx="1" />
      <rect x="13.5" y="13.5" width="7.5" height="7.5" rx="1" />
    </>
  ),
  search: (
    <>
      <circle cx="10.5" cy="10.5" r="5.5" />
      <path d="m15 15 5 5" />
    </>
  ),
  queue: (
    <>
      <path d="M3.5 5.5h17v13h-17z" />
      <path d="m7 12 3 3 7-7" />
    </>
  ),
  insights: (
    <>
      <path d="M4 19.5h16" />
      <path d="m6 15 4-4 3 3 5-7" />
    </>
  ),
  requests: (
    <>
      <path d="M6 3.5h9.5L20 8v12.5H6z" />
      <path d="M15 3.5V8h4.5" />
      <path d="M9 12h7M9 16h5" />
    </>
  ),
  suppliers: (
    <>
      <path d="M3.5 20.5V7.5L12 3.5l8.5 4v13" />
      <path d="M9 20.5v-5.5h6v5.5" />
      <path d="M7 10.5h2M15 10.5h2" />
    </>
  ),
  rfqs: (
    <>
      <path d="M4 5.5h16M4 12h16M4 18.5h9" />
      <circle cx="17.5" cy="18.5" r="3" />
    </>
  ),
  awards: (
    <>
      <path d="M8 3.5h8v5a4 4 0 0 1-8 0z" />
      <path d="M8 5H5v2a3 3 0 0 0 3 3M16 5h3v2a3 3 0 0 1-3 3" />
      <path d="M12 12.5V16M9 20.5h6l-.7-3.2H9.7z" />
    </>
  ),
  orders: (
    <>
      <path d="M3.5 7.5h17v12h-17z" />
      <path d="M3.5 7.5 6 3.5h12l2.5 4" />
      <path d="M10 12h4" />
    </>
  ),
  invoices: (
    <>
      <path d="M5.5 3.5h13v17l-2.2-1.4-2.2 1.4-2.1-1.4-2.2 1.4-2.3-1.4z" />
      <path d="M9 8.5h6M9 12.5h6M9 16.5h3.5" />
    </>
  ),
  ledger: (
    <>
      <path d="M4 3.5h13.5a2.5 2.5 0 0 1 2.5 2.5v14.5H6.5A2.5 2.5 0 0 1 4 18z" />
      <path d="M4 18a2.5 2.5 0 0 1 2.5-2.5H20" />
      <path d="M8 7.5h8" />
    </>
  ),
  audit: (
    <>
      <path d="M11.5 3.5 19.5 6.5v6c0 4.4-3.4 7.4-8 8.5-4.6-1.1-8-4.1-8-8.5v-6z" />
      <path d="m8 12 2.5 2.5L16 9" />
    </>
  ),
  signout: (
    <>
      <path d="M14.5 4.5H19v15h-4.5" />
      <path d="M4.5 12h10M11 8.5 14.5 12 11 15.5" />
    </>
  ),
} as const;

function Icon({ name }: { name: keyof typeof ICONS }) {
  return (
    <svg
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.6"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      focusable="false"
    >
      {ICONS[name]}
    </svg>
  );
}

function initials(name: string): string {
  const parts = name.trim().split(/\s+/).filter(Boolean);
  if (parts.length === 0) return "?";
  if (parts.length === 1) return parts[0].slice(0, 2).toUpperCase();
  return (parts[0][0] + parts[parts.length - 1][0]).toUpperCase();
}

function roleLabel(roles: string[]): string {
  if (roles.length === 0) return "No role";
  const first = roles[0]
    .toLowerCase()
    .split("_")
    .map((word) => word.charAt(0).toUpperCase() + word.slice(1))
    .join(" ");
  return roles.length > 1 ? `${first} +${roles.length - 1}` : first;
}

type Counts = Record<NonNullable<NavItem["badge"]>, number>;

const NO_COUNTS: Counts = { queue: 0, requests: 0, awards: 0, orders: 0, invoices: 0 };

export function Shell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const { me, ready, logout, can } = useAuth();
  const [counts, setCounts] = useState<Counts>(NO_COUNTS);

  // Counts are what is genuinely waiting on a person, not what exists.
  useEffect(() => {
    if (!me) return;
    const currentUserId = me.user.id;
    let cancelled = false;

    async function load() {
      const [requests, awards, orders, invoices] = await Promise.allSettled([
        can("request:read")
          ? api<{ requests: PurchaseRequest[] }>("/requests")
          : Promise.resolve({ requests: [] as PurchaseRequest[] }),
        can("comparison:read")
          ? api<{ awards: Award[] }>("/awards")
          : Promise.resolve({ awards: [] as Award[] }),
        can("po:read")
          ? api<{ purchase_orders: PurchaseOrder[] }>("/purchase-orders")
          : Promise.resolve({ purchase_orders: [] as PurchaseOrder[] }),
        can("invoice:read")
          ? api<{ invoices: Invoice[] }>("/invoices")
          : Promise.resolve({ invoices: [] as Invoice[] }),
      ]);
      if (cancelled) return;
      const requestRows = requests.status === "fulfilled" ? requests.value.requests : [];
      const awardRows = awards.status === "fulfilled" ? awards.value.awards : [];
      const orderRows =
        orders.status === "fulfilled" ? orders.value.purchase_orders : [];
      const invoiceRows =
        invoices.status === "fulfilled" ? invoices.value.invoices : [];

      const queue =
        (can("request:decide")
          ? requestRows.filter(
              (r) => r.status === "IN_REVIEW" && r.requester_id !== currentUserId,
            ).length
          : 0) +
        (can("award:decide")
          ? awardRows.filter((a) => a.decision === "PENDING").length
          : 0) +
        (can("receipt:create")
          ? orderRows.filter((p) =>
              ["ISSUED", "PARTIALLY_RECEIVED"].includes(p.status),
            ).length
          : 0) +
        (can("invoice:decide")
          ? invoiceRows.filter((i) =>
              ["MATCHED", "PENDING_APPROVAL"].includes(i.status),
            ).length
          : 0) +
        (can("ledger:post")
          ? invoiceRows.filter((i) => i.status === "APPROVED").length
          : 0);

      setCounts({
        queue,
        requests: requestRows.filter((r) => r.status === "IN_REVIEW").length,
        awards: awardRows.filter((a) => a.decision === "PENDING").length,
        orders: orderRows.filter((p) =>
          ["ISSUED", "PARTIALLY_RECEIVED"].includes(p.status),
        ).length,
        invoices: invoiceRows.filter((i) =>
          ["MATCHED", "APPROVED"].includes(i.status),
        ).length,
      });
    }

    load();
    return () => {
      cancelled = true;
    };
  }, [me, pathname, can]);

  if (pathname === "/login") return <>{children}</>;

  if (!ready) {
    return (
      <div className="boot">
        <div className="boot-mark">ProcuraOS</div>
        <div className="boot-rule">
          <span />
        </div>
        <p className="small faint">Opening the ledger…</p>
      </div>
    );
  }

  if (!me) return null;

  const hasQueue =
    can("request:decide") ||
    can("award:decide") ||
    can("receipt:create") ||
    can("invoice:decide") ||
    can("ledger:post");

  const current = pathname;

  return (
    <div className="shell">
      <aside className="rail">
        <div className="rail-head">
          <Link href="/" className="brand" aria-label="ProcuraOS overview">
            <b>Procura</b>
            <span>OS</span>
          </Link>
          <div className="rail-org" title={me.organization.name}>
            <span className="rail-org-mark" aria-hidden="true">
              {me.organization.name.slice(0, 1)}
            </span>
            <span className="rail-org-name">{me.organization.name}</span>
          </div>
        </div>

        <nav className="rail-nav" aria-label="Primary">
          {GROUPS.map((group) => {
            const items = group.items
              .filter((item) => !item.permission || can(item.permission))
              .filter((item) => item.href !== "/queue" || hasQueue);
            if (items.length === 0) return null;
            return (
              <div className="nav-group" key={group.label}>
                <div className="nav-label">{group.label}</div>
                {items.map((item) => {
                  const active =
                    item.href === "/"
                      ? current === "/"
                      : current === item.href || current.startsWith(`${item.href}/`);
                  const count = item.badge ? counts[item.badge] : 0;
                  return (
                    <Link
                      key={item.href}
                      href={item.href}
                      className="nav-item"
                      aria-current={active ? "page" : undefined}
                    >
                      <Icon name={item.icon} />
                      <span className="nav-text">{item.label}</span>
                      {count > 0 && (
                        <span className="nav-badge">
                          {count}
                          <span className="visually-hidden"> awaiting action</span>
                        </span>
                      )}
                    </Link>
                  );
                })}
              </div>
            );
          })}
          <p className="rail-note">
            <strong>Humans decide</strong>
            No model approves, posts or pays. Every step is attributed.
          </p>
        </nav>

        <div className="rail-foot">
          <div className="rail-user">
            <span className="rail-avatar" aria-hidden="true">
              {initials(me.user.display_name)}
            </span>
            <span className="rail-user-id">
              <strong>{me.user.display_name}</strong>
              <span>{roleLabel(me.roles)}</span>
            </span>
          </div>
          <button className="link-quiet" type="button" onClick={logout}>
            <Icon name="signout" />
            Sign out
          </button>
        </div>
      </aside>

      <main className="main">
        <div className="page">{children}</div>
        <footer className="footline">
          <span className="faint">
            ProcuraOS · {me.organization.name}
          </span>
          <span>Humans approve. The ledger remembers.</span>
        </footer>
      </main>
    </div>
  );
}
