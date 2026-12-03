"use client";

import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";

import { useAuth } from "@/lib/auth";
import { ApiError } from "@/lib/api";

export default function LoginPage() {
  const router = useRouter();
  const { login, register, me, ready } = useAuth();
  const [mode, setMode] = useState<"login" | "register">("login");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [form, setForm] = useState({
    email: "",
    password: "",
    organization_name: "",
    admin_display_name: "",
    default_currency: "USD",
  });

  useEffect(() => {
    if (ready && me) router.replace("/");
  }, [ready, me, router]);

  function update(key: keyof typeof form, value: string) {
    setForm((current) => ({ ...current, [key]: value }));
  }

  async function submit(event: React.FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      if (mode === "login") {
        await login(form.email.trim(), form.password);
      } else {
        await register({
          organization_name: form.organization_name.trim(),
          admin_email: form.email.trim(),
          admin_password: form.password,
          admin_display_name: form.admin_display_name.trim(),
          default_currency: form.default_currency.toUpperCase(),
        });
      }
      router.replace("/");
    } catch (caught) {
      if (caught instanceof ApiError) {
        const details = caught.details as
          | { errors?: { msg?: string; loc?: string[] }[] }
          | undefined;
        const first = details?.errors?.[0];
        setError(first?.msg ? `${first.msg} (${first.loc?.slice(1).join(".")})` : caught.message);
      } else {
        setError(caught instanceof Error ? caught.message : "Something went wrong");
      }
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="auth">
      <section className="auth-left">
        <div className="auth-brand">
          <b>Procura</b>
          <span>OS</span>
        </div>

        <div className="auth-copy">
          <div className="eyebrow">Procurement intelligence</div>
          <h1>
            Nothing bought without a <em>decision</em>.
          </h1>
          <p>
            One record from request to ledger. Hard constraints filter first,
            total cost decides second, and a named person approves before a
            single unit is ordered or a single entry is posted.
          </p>
        </div>

        <p className="auth-foot">
          Deterministic money · version-bound approvals · idempotent postings
        </p>
      </section>

      <section className="auth-right">
        <div className="auth-form">
          <h2>{mode === "login" ? "Sign in" : "Create an organisation"}</h2>
          <p className="sub">
            {mode === "login"
              ? "Your role decides what you can see and do."
              : "You become the first administrator. Invite the other roles afterwards."}
          </p>

          {error ? <div className="form-error">{error}</div> : null}

          <form onSubmit={submit}>
            {mode === "register" ? (
              <>
                <div className="field">
                  <label htmlFor="org">Organisation</label>
                  <input
                    id="org"
                    className="input"
                    value={form.organization_name}
                    onChange={(event) => update("organization_name", event.target.value)}
                    required
                    minLength={2}
                    autoComplete="organization"
                  />
                </div>
                <div className="field">
                  <label htmlFor="display">Your name</label>
                  <input
                    id="display"
                    className="input"
                    value={form.admin_display_name}
                    onChange={(event) =>
                      update("admin_display_name", event.target.value)
                    }
                    required
                    autoComplete="name"
                  />
                </div>
              </>
            ) : null}

            <div className="field">
              <label htmlFor="email">Work email</label>
              <input
                id="email"
                className="input"
                type="email"
                value={form.email}
                onChange={(event) => update("email", event.target.value)}
                required
                autoComplete="email"
                placeholder="buyer@company.com"
              />
            </div>

            <div className="field">
              <label htmlFor="password">Password</label>
              <input
                id="password"
                className="input"
                type="password"
                value={form.password}
                onChange={(event) => update("password", event.target.value)}
                required
                minLength={mode === "register" ? 10 : 1}
                autoComplete={mode === "register" ? "new-password" : "current-password"}
              />
            </div>

            {mode === "register" ? (
              <div className="field">
                <label htmlFor="currency">Default currency</label>
                <input
                  id="currency"
                  className="input"
                  value={form.default_currency}
                  onChange={(event) => update("default_currency", event.target.value)}
                  maxLength={3}
                  minLength={3}
                  required
                />
              </div>
            ) : null}

            <button className="btn btn-primary" type="submit" disabled={busy}>
              {busy
                ? "Checking…"
                : mode === "login"
                  ? "Sign in"
                  : "Create organisation"}
            </button>
          </form>

          <p className="auth-alt">
            {mode === "login" ? (
              <>
                Setting up a new company?{" "}
                <button
                  type="button"
                  className="link-inline"
                  onClick={() => {
                    setMode("register");
                    setError(null);
                  }}
                >
                  Create an organisation
                </button>
              </>
            ) : (
              <>
                Already have an account?{" "}
                <button
                  type="button"
                  className="link-inline"
                  onClick={() => {
                    setMode("login");
                    setError(null);
                  }}
                >
                  Sign in
                </button>
              </>
            )}
          </p>

          <div className="demo-hint">
            Demo seed, if you ran <code>scripts/seed_demo.py</code>:
            <br />
            buyer@demo.procuraos.dev · DemoPass123!
          </div>
        </div>
      </section>
    </div>
  );
}
