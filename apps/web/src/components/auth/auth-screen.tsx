"use client";

import React, { FormEvent, useState } from "react";
import { Flame, ArrowRight, Loader2, ShieldCheck, FolderOpen, Bot, AlertCircle } from "lucide-react";
import { useAuthStore } from "@/stores/auth-store";
import { useSystemStore } from "@/stores/system-store";

function formatAuthError(err: unknown, mode: "login" | "register"): string {
  const raw = err instanceof Error ? err.message : "";
  const lower = raw.toLowerCase();
  if (lower.includes("failed to fetch") || lower.includes("networkerror")) {
    return "Could not reach the FORGE AI backend. Verify the API server is running and try again.";
  }
  if (lower.includes("invalid credentials")) {
    return "Email or password did not match an existing account. Check your credentials or create a new account.";
  }
  if (lower.includes("email already registered")) {
    return "An account with this email already exists. Switch to Sign in instead.";
  }
  if (lower.includes("username already taken")) {
    return "That username is already taken. Choose another username and try again.";
  }
  if (raw) return raw;
  return mode === "login"
    ? "Could not sign in. Check your email and password and try again."
    : "Could not create your account. Check your details and try again.";
}

export function AuthScreen() {
  const login = useAuthStore((s) => s.login);
  const register = useAuthStore((s) => s.register);
  const isLoading = useAuthStore((s) => s.isLoading);
  const backendStatus = useSystemStore((s) => s.backendStatus);
  const [mode, setMode] = useState<"login" | "register">("login");
  const [email, setEmail] = useState("");
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);

  const submit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setError(null);
    try {
      if (mode === "register") {
        await register({ email: email.trim(), username: username.trim(), password });
      } else {
        await login({ email: email.trim(), password });
      }
    } catch (err) {
      setError(formatAuthError(err, mode));
    }
  };

  return (
    <main className="min-h-screen w-full overflow-y-auto bg-[#09090d] text-slate-100">
      <div className="mx-auto grid min-h-screen max-w-5xl items-center gap-10 px-5 py-10 sm:px-8 lg:grid-cols-[1.05fr_0.95fr] lg:gap-14">
        <section className="space-y-7">
          <div className="flex items-center gap-3">
            <span className="flex h-10 w-10 items-center justify-center rounded-xl bg-gradient-to-br from-orange-400 to-orange-700 shadow-lg shadow-orange-950/50">
              <Flame className="h-5 w-5 text-white" />
            </span>
            <span className="font-display text-lg font-bold tracking-wide text-white">
              FORGE <span className="font-mono text-sm text-orange-400">AI</span>
            </span>
          </div>

          <div className="max-w-lg space-y-3.5">
            <p className="text-xs font-semibold uppercase tracking-[0.2em] text-orange-400">
              Local-first coding agent
            </p>
            <h1 className="font-display text-3xl font-semibold leading-tight tracking-tight text-white sm:text-4xl">
              Describe the change. Review every edit before it lands.
            </h1>
            <p className="text-sm sm:text-base leading-6 text-slate-400">
              Sign in to connect your local workspace agent, choose a project folder, pick your model, and run bounded coding tasks with explicit approvals.
            </p>
          </div>

          <div className="grid max-w-lg gap-3 sm:grid-cols-3">
            {[
              { icon: Bot, title: "Agent-centered", detail: "Plan, inspect, edit, and verify in one thread." },
              { icon: FolderOpen, title: "Scoped locally", detail: "Files stay inside approved folders on your machine." },
              { icon: ShieldCheck, title: "Approval gated", detail: "Review unified diffs and commands before execution." },
            ].map(({ icon: Icon, title, detail }) => (
              <div key={title} className="rounded-xl border border-white/10 bg-white/[0.025] p-3.5">
                <Icon className="mb-2.5 h-4 w-4 text-orange-400" />
                <p className="text-sm font-medium text-slate-200">{title}</p>
                <p className="mt-1 text-xs leading-5 text-slate-400">{detail}</p>
              </div>
            ))}
          </div>
        </section>

        <section className="mx-auto w-full max-w-md rounded-2xl border border-white/10 bg-[#111119] p-6 shadow-2xl shadow-black/40 sm:p-8">
          <div className="mb-6">
            <h2 className="text-xl font-semibold text-white">
              {mode === "login" ? "Sign in to FORGE AI" : "Create your account"}
            </h2>
            <p className="mt-1 text-sm text-slate-400">
              {mode === "login"
                ? "Use your personal account to access your workspaces and provider keys."
                : "Set up an account to pair your local agent and configure models."}
            </p>
          </div>

          <form className="space-y-4" onSubmit={submit} noValidate={false}>
            <label className="block space-y-1.5">
              <span className="text-xs font-medium text-slate-300">Email</span>
              <input
                type="email"
                id="email"
                name="email"
                autoComplete="email"
                required
                value={email}
                onChange={(event) => setEmail(event.target.value)}
                className="h-11 w-full rounded-lg border border-white/10 bg-black/25 px-3.5 text-sm text-white outline-none transition placeholder:text-slate-500 focus:border-orange-500/70 focus:ring-2 focus:ring-orange-500/20"
                placeholder="you@example.com"
              />
            </label>

            {mode === "register" && (
              <label className="block space-y-1.5">
                <span className="text-xs font-medium text-slate-300">Username</span>
                <input
                  type="text"
                  id="username"
                  name="username"
                  autoComplete="username"
                  required
                  minLength={2}
                  value={username}
                  onChange={(event) => setUsername(event.target.value)}
                  className="h-11 w-full rounded-lg border border-white/10 bg-black/25 px-3.5 text-sm text-white outline-none transition placeholder:text-slate-500 focus:border-orange-500/70 focus:ring-2 focus:ring-orange-500/20"
                  placeholder="Your display name"
                />
              </label>
            )}

            <label className="block space-y-1.5">
              <span className="text-xs font-medium text-slate-300">Password</span>
              <input
                type="password"
                id="password"
                name="password"
                autoComplete={mode === "login" ? "current-password" : "new-password"}
                required
                minLength={8}
                value={password}
                onChange={(event) => setPassword(event.target.value)}
                className="h-11 w-full rounded-lg border border-white/10 bg-black/25 px-3.5 text-sm text-white outline-none transition placeholder:text-slate-500 focus:border-orange-500/70 focus:ring-2 focus:ring-orange-500/20"
                placeholder="At least 8 characters"
              />
            </label>

            {error && (
              <div
                role="alert"
                className="flex items-start gap-2.5 rounded-lg border border-rose-500/30 bg-rose-500/10 px-3.5 py-2.5 text-sm text-rose-200"
              >
                <AlertCircle className="h-4 w-4 shrink-0 mt-0.5 text-rose-400" />
                <span>{error}</span>
              </div>
            )}

            <button
              type="submit"
              disabled={isLoading || backendStatus === "offline"}
              className="flex h-11 w-full items-center justify-center gap-2 rounded-lg bg-gradient-to-b from-ember-hot to-ember-deep px-4 text-sm font-semibold text-white transition hover:brightness-110 disabled:cursor-not-allowed disabled:opacity-60 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-orange-400/60"
            >
              {isLoading ? (
                <>
                  <Loader2 className="h-4 w-4 animate-spin" />
                  <span>{mode === "login" ? "Signing in…" : "Creating account…"}</span>
                </>
              ) : (
                <>
                  <span>{mode === "login" ? "Sign in" : "Create account"}</span>
                  <ArrowRight className="h-4 w-4" />
                </>
              )}
            </button>
          </form>

          <p className="mt-5 text-center text-sm text-slate-400">
            {mode === "login" ? "New to FORGE AI?" : "Already have an account?"}{" "}
            <button
              type="button"
              onClick={() => {
                setMode(mode === "login" ? "register" : "login");
                setError(null);
              }}
              className="font-medium text-orange-400 hover:text-orange-300 underline-offset-4 hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-orange-400/60 rounded"
            >
              {mode === "login" ? "Create account" : "Sign in"}
            </button>
          </p>
        </section>
      </div>
    </main>
  );
}
