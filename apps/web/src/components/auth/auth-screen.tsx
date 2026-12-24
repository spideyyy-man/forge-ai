"use client";

import React, { FormEvent, useState } from "react";
import { Flame, Loader2, AlertCircle } from "lucide-react";
import { Button } from "@/components/ui/button";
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

const inputClass =
  "h-11 w-full rounded-md border border-border-strong bg-background px-3.5 text-sm text-foreground placeholder:text-muted focus:border-iris";

const NAV = [
  ["How it works", "#how-it-works"],
  ["Models", "#models"],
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
      <header className="mx-auto flex max-w-6xl flex-wrap items-center justify-between gap-x-6 gap-y-2 px-5 py-5 sm:px-8">
        <div className="flex items-center gap-2.5">
          <span className="flex h-8 w-8 items-center justify-center rounded-md bg-ember">
            <Flame className="h-4 w-4 text-on-ember" aria-hidden="true" />
          </span>
          <span className="font-display text-base font-bold text-white">FORGE AI</span>
        </div>
        <nav aria-label="On this page" className="flex flex-wrap gap-x-5 gap-y-1 text-sm text-muted-foreground">
          {NAV.map(([label, href]) => (
            <a key={href} href={href} className="py-1 hover:text-white">
              {label}
            </a>
          ))}
        </nav>
      </header>

      <main>
        <div className="mx-auto grid max-w-6xl gap-x-16 gap-y-10 px-5 pb-20 pt-6 sm:px-8 lg:grid-cols-[minmax(0,1fr)_24rem] lg:pt-12">
          <div className="space-y-5">
            <h1 className="max-w-2xl text-4xl font-bold leading-[1.08] text-white sm:text-5xl">
              By default, nothing touches your disk or shell until you approve it
            </h1>
            <p className="max-w-xl text-base leading-7 text-muted-foreground">
              Describe what you want to build and FORGE AI writes it on your own computer, one approved change at a time.
              It is self-hosted: use a free model key, your own paid one, or a local Ollama model.
            </p>
          </div>

          <section
            aria-labelledby="auth-title"
            className="h-fit w-full max-w-md rounded-lg border border-border-strong bg-surface p-6 lg:col-start-2 lg:row-span-2 lg:row-start-1"
          >
            <h2 id="auth-title" className="text-xl font-semibold text-white">
              {mode === "login" ? "Sign in to FORGE AI" : "Create your account"}
            </h2>
            <p className="mt-1.5 text-sm leading-6 text-muted-foreground">
              {mode === "login"
                ? "Your workspaces and provider keys are tied to your account on this server."
                : "An account on this server lets you pair your local agent and add models."}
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
              {mode === "login" ? "New to FORGE AI?" : "Already have an account?"}{" "}
              <button
                type="button"
                onClick={() => {
                  setMode(mode === "login" ? "register" : "login");
                  setError(null);
                }}
                className="cursor-pointer rounded font-medium text-ember-hot underline underline-offset-4"
              >
                {mode === "login" ? "Create account" : "Sign in"}
              </button>
            </p>
          </section>

          <figure className="min-w-0 self-start">
            <div className="overflow-hidden rounded-lg border border-ember/50 bg-surface">
              <div className="flex flex-wrap items-baseline justify-between gap-2 border-b border-border px-4 py-3">
                <p className="text-sm font-semibold text-white">
                  Approval required: edit <code className="font-mono font-medium">src/cart/total.ts</code>
                </p>
                <p className="text-sm text-ember-hot">Waiting for you</p>
              </div>
              <pre className="overflow-x-auto bg-background py-3 font-mono text-[13px] leading-6">
                <code className="block min-w-fit">
                  <span className="block px-4 text-muted">@@ -1,4 +1,4 @@</span>
                  <span className="block px-4 text-muted-foreground">{"  export function total(items: Item[]) {"}</span>
                  <span className="block bg-danger/15 px-4 text-rose-200">{"-   return items.reduce((sum, i) => sum + i.price, 0);"}</span>
                  <span className="block bg-success/15 px-4 text-emerald-200">{"+   return items.reduce((sum, i) => sum + i.price * i.quantity, 0);"}</span>
                  <span className="block px-4 text-muted-foreground">{"  }"}</span>
                </code>
              </pre>
              <p className="border-t border-border px-4 py-3 text-sm text-muted-foreground">
                In the app you choose <strong className="font-semibold text-ember-hot">Approve &amp; apply</strong> or{" "}
                <strong className="font-semibold text-foreground">Reject</strong>. The file is unchanged until then.
              </p>
            </div>
            <figcaption className="mt-2 text-xs text-muted">An example of an approval request, not a live session.</figcaption>
          </figure>
        </div>

        <section id="how-it-works" aria-labelledby="how-title" className="border-t border-border bg-surface">
          <div className="mx-auto max-w-6xl px-5 py-16 sm:px-8">
            <h2 id="how-title" className="text-2xl font-bold text-white sm:text-3xl">How a task runs</h2>
            <ol className="mt-8 max-w-3xl divide-y divide-border">
              {LOOP.map(([title, detail], index) => (
                <li key={title} className="grid grid-cols-[2rem_minmax(0,1fr)] gap-x-3 py-4 sm:grid-cols-[2rem_8rem_minmax(0,1fr)]">
                  <span aria-hidden="true" className="font-mono text-sm leading-6 text-muted">{index + 1}</span>
                  <h3 className={title === "Approve" ? "font-semibold text-ember-hot" : "font-semibold text-white"}>{title}</h3>
                  <p className="col-start-2 text-sm leading-6 text-muted-foreground sm:col-start-3">{detail}</p>
                </li>
              ))}
            </ol>
          </div>
        </section>

        <section id="models" aria-labelledby="models-title" className="mx-auto max-w-6xl px-5 py-16 sm:px-8">
          <h2 id="models-title" className="text-2xl font-bold text-white sm:text-3xl">Local models or cloud models</h2>
          <p className="mt-3 max-w-prose text-base leading-7 text-muted-foreground">
            You choose where your code is sent. There is no shared FORGE AI model service.
          </p>
          <div className="mt-8 grid gap-8 md:grid-cols-2 md:gap-0 md:divide-x md:divide-border">
            <div className="md:pr-10">
              <h3 className="text-lg font-semibold text-white">Local, with Ollama</h3>
              <p className="mt-2 text-sm leading-6 text-muted-foreground">
                No API key. In Local-Only mode, model requests go to your Ollama instance and do not fall back to a
                cloud provider. Speed and quality depend on your machine and the models you install.
              </p>
            </div>
            <div className="md:pl-10">
              <h3 className="text-lg font-semibold text-white">Cloud, with your own key</h3>
              <p className="mt-2 text-sm leading-6 text-muted-foreground">
                Gemini, Groq, NVIDIA NIM, Cerebras, DeepSeek, OpenRouter, Mistral, Anthropic, OpenAI, GitHub Models,
                SambaNova, or an OpenAI-compatible endpoint. Paste a key and it is checked on the spot; add a second one for
                rate-limit rotation. Relevant code is sent to the provider you allow, and that provider may bill you.
              </p>
            </div>
          </div>
        </section>

        <section id="safety" aria-labelledby="safety-title" className="border-t border-border bg-surface">
          <div className="mx-auto max-w-6xl px-5 py-16 sm:px-8">
            <h2 id="safety-title" className="text-2xl font-bold text-white sm:text-3xl">What the safeguards do</h2>
            <dl className="mt-8 grid gap-x-12 gap-y-7 md:grid-cols-2">
              {SAFEGUARDS.map(([term, detail]) => (
                <div key={term}>
                  <dt className="font-semibold text-white">{term}</dt>
                  <dd className="mt-1 max-w-prose text-sm leading-6 text-muted-foreground">{detail}</dd>
                </div>
              ))}
            </dl>
            <div className="mt-12 max-w-3xl border-t border-border-strong pt-8">
              <h3 className="text-lg font-semibold text-white">What they do not do</h3>
              <ul className="mt-4 list-disc space-y-2 pl-5 text-sm leading-6 text-muted-foreground">
                {LIMITS.map((limit) => (
                  <li key={limit}>{limit}</li>
                ))}
              </ul>
            </div>
          </div>
        </section>

        <section id="self-host" aria-labelledby="host-title" className="mx-auto grid max-w-6xl gap-8 px-5 py-16 sm:px-8 lg:grid-cols-[18rem_minmax(0,1fr)]">
          <div>
            <h2 id="host-title" className="text-2xl font-bold text-white sm:text-3xl">Run it yourself</h2>
            <p className="mt-3 text-sm leading-6 text-muted-foreground">
              You need Windows 10 or 11, Node.js 20 or later, Python 3.11 or later and Git 2.30 or later. SQLite is the
              local default; PostgreSQL 15 or later also works. See docs/configuration.md before exposing a server.
            </p>
          </div>
          <pre tabIndex={0} aria-label="Quick start commands for PowerShell" className="overflow-x-auto rounded-lg border border-border bg-surface p-5 font-mono text-[13px] leading-6">
            <code>{QUICK_START}</code>
          </pre>
        </section>
      </main>
    </div>
  );
}
