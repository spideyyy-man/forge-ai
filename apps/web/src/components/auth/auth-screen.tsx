"use client";

import React, { FormEvent, useState } from "react";
import { Loader2, AlertCircle } from "lucide-react";
import { ApprovalDemo } from "@/components/auth/approval-demo";
import { ForgeMark } from "@/components/layout/forge-mark";
import { ThemeToggle } from "@/components/layout/theme-toggle";
import { Button } from "@/components/ui/button";
import { useAuthStore } from "@/stores/auth-store";
import { useSystemStore } from "@/stores/system-store";

function formatAuthError(err: unknown, mode: "login" | "register"): string {
  const raw = err instanceof Error ? err.message : "";
  const lower = raw.toLowerCase();
  if (lower.includes("failed to fetch") || lower.includes("networkerror")) {
    return "Could not reach the Forge backend. Verify the API server is running and try again.";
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

const inputClass =
  "h-11 w-full rounded-md border border-border-strong bg-background px-3.5 text-base text-foreground placeholder:text-muted focus:border-iris";

const NAV = [
  ["How it works", "#how-it-works"],
  ["Free models", "#models"],
  ["Safety", "#safety"],
  ["Self-host", "#self-host"],
];

// The real loop, in order, so the numbering carries information.
const LOOP = [
  ["Plan", "You describe a change. The agent works out how it intends to make it."],
  ["Inspect", "It reads and searches files inside the folder you approved. Reading runs without asking by default."],
  ["Approve", "Each proposed edit arrives as a diff, each command as the exact text it will run. You accept or reject it."],
  ["Edit", "Forge takes a Git checkpoint, then applies the change. If the file moved since you saw the diff, it stops."],
  ["Test", "It runs your project's tests or build through the same command approval."],
  ["Report", "You get a summary of what changed and what the checks said. You can roll back to the checkpoint."],
];

// Checked against each provider's own documentation on 25 December 2026.
const FREE = [
  ["OpenRouter", "One key for many free models: 50 free requests a day, or 1,000 once you have ever bought $10 of credit. Forge shows the exact number left and can refuse paid models."],
  ["Groq", "Very fast replies. Each model has its own daily count, and Forge reads it from every reply."],
  ["Google Gemini", "A free quota for each Google project. Google does not share what is left, so Forge counts what it sent."],
  ["Ollama", "Models that run on your own computer. No key, no daily limit, and Local-Only mode never falls back to the cloud."],
];

const SAFEGUARDS = [
  ["Approval before changes", "By default file edits, shell commands and Git commits wait for you. You can set a class to run automatically, but commands matched as high-risk, such as git push or recursive delete, still ask."],
  ["Approved folders only", "File, Git and terminal paths are checked against the folders you approve, including parent traversal and symlink escapes."],
  ["Protected files", ".env files, private keys and certificate bundles are blocked from agent access."],
  ["No checkpoint, no write", "If a Git checkpoint cannot be created, the edit is refused. Your staged, unstaged and untracked work is left as it was."],
  ["Bounded commands", "Secret-looking environment variables are stripped, output is capped, and the process tree is stopped on timeout or cancel."],
  ["Keys stay on the server", "Provider API keys are encrypted at rest and never sent back to the browser; you see only the last four characters. A saved key cannot be pointed at a new address without entering it again."],
];

const LIMITS = [
  "This is not an operating-system sandbox. An approved command runs with your user's permissions.",
  "Command risk classification is pattern matching. Read the command before you approve it.",
  "Secret redaction before cloud calls catches common patterns, not every secret.",
  "Editing needs a working Git repository, because every write starts with a checkpoint.",
  "The supported setup today is Windows 10 or 11 with PowerShell.",
  "Cloud providers may bill your account. Local models depend on your hardware.",
];

const QUICK_START = `# Backend, from the repository root
cd apps/api
python -m venv venv
.\\venv\\Scripts\\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env   # set a strong SECRET_KEY
alembic upgrade head
python run.py

# Web app, new terminal
cd apps/web
Copy-Item .env.example .env.local
npm install
npm run dev

# Local agent, new terminal
cd services/local-agent
python -m venv venv
.\\venv\\Scripts\\Activate.ps1
pip install -r requirements.txt
Copy-Item forge-agent.example.toml forge-agent.toml
# Pair from the web app, then
python run.py --config forge-agent.toml`;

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
    <div className="min-h-screen w-full bg-background text-foreground">
      <main>
        <div className="mat">
          <header className="mx-auto flex max-w-6xl items-center justify-between gap-4 px-5 py-5 sm:px-8">
            <ForgeMark className="text-on-mat" />
            <div className="flex items-center gap-1 sm:gap-5">
              <nav aria-label="On this page" className="hidden gap-5 text-[15px] sm:flex">
                {NAV.map(([label, href]) => (
                  <a key={href} href={href} className="rounded py-1 underline-offset-4 hover:underline">
                    {label}
                  </a>
                ))}
              </nav>
              <ThemeToggle className="text-on-mat hover:bg-on-mat/10" />
            </div>
          </header>

          <div className="mx-auto grid max-w-6xl gap-x-14 gap-y-10 px-5 pb-20 pt-6 sm:px-8 lg:grid-cols-[minmax(0,1fr)_23rem] lg:pt-10">
            <div className="space-y-5">
              <h1 className="max-w-2xl text-[2.6rem] font-extrabold leading-[1.02] sm:text-6xl">
                Make something today, with AI that costs nothing
              </h1>
              <p className="max-w-xl text-lg leading-7">
                Describe a website, a game or a tool. Forge builds it in a folder on your computer using free model keys,
                shows you every change first, and tells you how many free requests are left.
              </p>
            </div>

            <section
            aria-labelledby="auth-title"
            className="sheet h-fit w-full max-w-md rounded-lg p-6 lg:col-start-2 lg:row-span-2 lg:row-start-1 lg:mt-3"
          >
            <h2 id="auth-title" className="text-xl font-semibold text-foreground">
              {mode === "login" ? "Sign in to Forge" : "Create your account"}
            </h2>
            <p className="mt-1.5 text-sm leading-6 text-muted-foreground">
              {mode === "login"
                ? "Your projects and model keys belong to your account on this server."
                : "The account lives on this server. No card needed."}
            </p>

            <form className="mt-6 space-y-4" onSubmit={submit}>
              <label className="block space-y-1.5">
                <span className="text-sm font-medium">Email</span>
                <input type="email" name="email" autoComplete="email" required value={email}
                  onChange={(event) => setEmail(event.target.value)} className={inputClass} placeholder="you@example.com" />
              </label>

              {mode === "register" && (
                <label className="block space-y-1.5">
                  <span className="text-sm font-medium">Username</span>
                  <input type="text" name="username" autoComplete="username" required minLength={3} maxLength={50} value={username}
                    onChange={(event) => setUsername(event.target.value)} className={inputClass} placeholder="Your display name" />
                </label>
              )}

              <label className="block space-y-1.5">
                <span className="text-sm font-medium">Password</span>
                <input type="password" name="password" autoComplete={mode === "login" ? "current-password" : "new-password"}
                  required minLength={8} value={password} onChange={(event) => setPassword(event.target.value)}
                  className={inputClass} placeholder="At least 8 characters" />
              </label>

              {error && (
                <div role="alert" className="flex items-start gap-2.5 rounded-md border border-danger/40 bg-danger/10 px-3.5 py-2.5 text-sm text-rose-200">
                  <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-danger" aria-hidden="true" />
                  <span>{error}</span>
                </div>
              )}
              {backendStatus === "offline" && (
                <p role="status" className="text-sm text-ember-hot">
                  The API server is not responding. Start it, then try again.
                </p>
              )}

              <Button type="submit" size="lg" className="w-full text-sm" disabled={isLoading || backendStatus === "offline"}>
                {isLoading ? (
                  <>
                    <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
                    {mode === "login" ? "Signing in…" : "Creating account…"}
                  </>
                ) : mode === "login" ? "Sign in" : "Create account"}
              </Button>
            </form>

            <p className="mt-5 text-sm text-muted-foreground">
              {mode === "login" ? "New to Forge?" : "Already have an account?"}{" "}
              <button
                type="button"
                onClick={() => {
                  setMode(mode === "login" ? "register" : "login");
                  setError(null);
                }}
                className="cursor-pointer rounded font-medium text-primary underline underline-offset-4"
              >
                {mode === "login" ? "Create account" : "Sign in"}
              </button>
            </p>
          </section>

            <ApprovalDemo />
          </div>
        </div>

        <section id="how-it-works" aria-labelledby="how-title" className="mx-auto max-w-6xl px-5 py-16 sm:px-8 sm:py-20">
          <h2 id="how-title" className="text-3xl font-bold sm:text-4xl">What happens after you ask</h2>
          <ol className="mt-8 grid gap-x-10 gap-y-8 sm:grid-cols-2 lg:grid-cols-3">
            {LOOP.map(([title, detail], index) => (
              <li key={title} className="flex gap-4">
                <span aria-hidden className={`font-display text-4xl font-bold leading-none ${title === "Approve" ? "text-ember" : "text-primary"}`}>{index + 1}</span>
                <div>
                  <h3 className="text-lg font-semibold">{title}</h3>
                  <p className="mt-1 text-[15px] leading-6 text-muted-foreground">{detail}</p>
                </div>
              </li>
            ))}
          </ol>
        </section>

        <section id="models" aria-labelledby="models-title" className="bg-surface">
          <div className="mx-auto grid max-w-6xl gap-x-14 gap-y-8 px-5 py-16 sm:px-8 sm:py-20 lg:grid-cols-[20rem_minmax(0,1fr)]">
            <div>
              <h2 id="models-title" className="text-3xl font-bold sm:text-4xl">Four ways to pay nothing</h2>
              <p className="mt-3 text-base leading-7 text-muted-foreground">
                Add more than one. When a limit runs out, Forge moves to the next model and tells you. If a limit clears
                within a minute, it waits instead of failing your task.
              </p>
              <p className="mt-3 text-sm leading-6 text-muted-foreground">
                Paid keys work too: Anthropic, OpenAI, DeepSeek, Mistral, Cerebras and any OpenAI-compatible address.
                Your prompts and the relevant code go to the provider you choose, and paid ones will bill you.
              </p>
            </div>
            <dl className="divide-y divide-border">
              {FREE.map(([name, detail]) => (
                <div key={name} className="grid gap-x-6 gap-y-1 py-5 first:pt-0 sm:grid-cols-[9rem_minmax(0,1fr)]">
                  <dt className="font-display text-xl font-bold">{name}</dt>
                  <dd className="text-[15px] leading-6 text-muted-foreground">{detail}</dd>
                </div>
              ))}
            </dl>
          </div>
        </section>

        <section id="safety" aria-labelledby="safety-title" className="mx-auto max-w-6xl px-5 py-16 sm:px-8 sm:py-20">
          <h2 id="safety-title" className="text-3xl font-bold sm:text-4xl">What protects your files</h2>
          <dl className="mt-8 grid gap-x-12 gap-y-7 md:grid-cols-2">
            {SAFEGUARDS.map(([term, detail]) => (
              <div key={term}>
                <dt className="text-lg font-semibold">{term}</dt>
                <dd className="mt-1 max-w-prose text-[15px] leading-6 text-muted-foreground">{detail}</dd>
              </div>
            ))}
          </dl>
          <div className="mt-12 rounded-lg border-2 border-ember-deep/70 p-6">
            <h3 className="text-lg font-semibold">What it does not protect you from</h3>
            <ul className="mt-3 list-disc space-y-2 pl-5 text-[15px] leading-6 text-muted-foreground">
              {LIMITS.map((limit) => (
                <li key={limit}>{limit}</li>
              ))}
            </ul>
          </div>
        </section>

        <section id="self-host" aria-labelledby="host-title" className="mat">
          <div className="mx-auto grid max-w-6xl gap-8 px-5 py-16 sm:px-8 sm:py-20 lg:grid-cols-[20rem_minmax(0,1fr)]">
            <div>
              <h2 id="host-title" className="text-3xl font-bold sm:text-4xl">Run it yourself</h2>
              <p className="mt-3 text-[15px] leading-6">
                You need Windows 10 or 11, Node.js 20 or later, Python 3.11 or later and Git 2.30 or later. SQLite is the
                default; PostgreSQL 15 or later also works. Read docs/configuration.md before exposing a server.
              </p>
            </div>
            <pre tabIndex={0} aria-label="Quick start commands for PowerShell" className="sheet overflow-x-auto rounded-lg p-5 font-mono text-[13px] leading-6">
              <code>{QUICK_START}</code>
            </pre>
          </div>
        </section>
      </main>
    </div>
  );
}
