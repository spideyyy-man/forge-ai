"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { useDeviceStore } from "@/stores/device-store";
import { useUIStore } from "@/stores/ui-store";
import { Card, CardHeader, CardTitle, CardDescription, CardContent } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Laptop,
  FolderGit2,
  Cpu,
  Zap,
  Play,
  Plus,
  Terminal,
  Activity,
  CheckCircle2,
  Clock,
  ArrowRight,
  ShieldCheck,
} from "lucide-react";
import { api } from "@/lib/api";
import { cn } from "@/lib/utils";
import { AgentTask } from "@/types";

export default function DashboardPage() {
  const { devices, activeDevice, workspaces, activeWorkspace, providers, hasLoadedProviders, providersError } =
    useDeviceStore();
  const { setIsPairingDialogOpen } = useUIStore();
  const [tasks, setTasks] = useState<AgentTask[]>([]);
  const [tasksError, setTasksError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    async function loadData() {
      setTasksError(null);
      try {
        const fetchedTasks = await api.getTasks();
        setTasks(fetchedTasks);
      } catch (e: unknown) {
        setTasksError(e instanceof Error ? e.message : "Could not load task history.");
      } finally {
        setLoading(false);
      }
    }
    void loadData();
  }, []);

  // Live truth: the agent is "active" only when it currently holds a WebSocket.
  const isAgentActive = !!activeDevice?.is_connected;
  const enabledProviderCount = providers.filter((p) => p.is_enabled).length;
  const validatedProviderCount = providers.filter((p) => p.is_validated).length;
  const setupSteps = [
    {
      id: "agent",
      done: isAgentActive,
      title: "1. Pair & connect your local agent",
      desc: isAgentActive
        ? `Connected to ${activeDevice?.name}.`
        : activeDevice
          ? `${activeDevice.name} is offline — start python run.py in services/local-agent.`
          : "Pair your Windows workstation so FORGE can safely access approved folders.",
    },
    {
      id: "workspace",
      done: !!activeWorkspace,
      title: "2. Open an approved workspace folder",
      desc: activeWorkspace
        ? `Active folder: ${activeWorkspace.root_path}`
        : "Choose a local project folder. File access and commands stay scoped inside it.",
    },
    {
      id: "provider",
      done: enabledProviderCount > 0,
      title: "3. Configure a model provider or local Ollama",
      desc:
        enabledProviderCount > 0
          ? `${enabledProviderCount} enabled (${validatedProviderCount} validated).`
          : "Add your own API key (encrypted server-side) or connect local Ollama for private inference.",
    },
  ];
  const setupCompleted = setupSteps.filter((s) => s.done).length;

  return (
    <div className="max-w-6xl mx-auto space-y-6 animate-in">
      {/* Hero — forge status */}
      <div className="relative overflow-hidden flex flex-col md:flex-row items-start md:items-center justify-between gap-4 p-6 rounded-2xl border border-border bg-surface/70">
        <div className="pointer-events-none absolute inset-x-0 top-0 h-px bg-gradient-to-r from-transparent via-ember/70 to-transparent" />
        <div className="pointer-events-none absolute -right-20 -top-24 h-64 w-64 rounded-full bg-ember/10 blur-3xl" />
        <div className="relative space-y-2">
          <div className="flex flex-wrap items-center gap-2.5">
            <h1 className="font-display text-xl font-bold text-white tracking-tight">FORGE AI Engineering Console</h1>
            <Badge variant="ember" className="gap-1 text-[10px]">
              <ShieldCheck className="h-3 w-3" /> Scoped local agent
            </Badge>
          </div>
          <div className="flex items-center gap-2 text-xs text-muted-foreground">
            <span
              className={cn(
                "h-1.5 w-1.5 rounded-full",
                isAgentActive ? "bg-emerald-400 ember-dot" : "bg-slate-600"
              )}
            />
            {isAgentActive ? (
              <span>
                Local agent <span className="font-medium text-emerald-400">live</span> — file operations routed through your paired Windows daemon.
              </span>
            ) : (
              <span>No local agent connected. Pair one to let FORGE work on real files and run commands.</span>
            )}
          </div>
        </div>
        <div className="relative flex items-center gap-2.5">
          {isAgentActive ? (
            <Button
              size="sm"
              variant="secondary"
              onClick={() => setIsPairingDialogOpen(true)}
              className="text-xs gap-1.5 border-emerald-500/30 text-emerald-300"
              title="Manage paired devices"
            >
              <span className="h-1.5 w-1.5 rounded-full bg-emerald-400" />
              {activeDevice?.name || "Agent connected"}
            </Button>
          ) : (
            <Button
              size="sm"
              onClick={() => setIsPairingDialogOpen(true)}
              className="text-xs gap-1.5 shadow-indigo-600/30"
            >
              <Plus className="h-3.5 w-3.5" />
              Connect Agent
            </Button>
          )}
          <Link href="/agent-studio">
            <Button variant="secondary" size="sm" className="text-xs gap-1.5 border-[#2b2b48]">
              <Play className="h-3.5 w-3.5 text-indigo-400" />
              New Coding Task
            </Button>
          </Link>
        </div>
      </div>

      {/* First-Run Onboarding & Privacy Guide */}
      <Card className="border-indigo-500/20">
        <CardHeader className="pb-3 flex flex-wrap flex-row items-center justify-between gap-2">
          <div>
            <CardTitle className="text-sm">First-Run Checklist</CardTitle>
            <CardDescription>
              {setupCompleted === setupSteps.length
                ? "Core setup complete — open Code Workspace or Agent Studio to start working."
                : `${setupCompleted} of ${setupSteps.length} steps ready before your first coding session.`}
            </CardDescription>
          </div>
          <Badge variant={setupCompleted === setupSteps.length ? "success" : "outline"} className="text-[11px]">
            {setupCompleted}/{setupSteps.length} ready
          </Badge>
        </CardHeader>
        <CardContent className="grid grid-cols-1 md:grid-cols-3 gap-3">
          {setupSteps.map((step) => (
            <div
              key={step.id}
              className={`rounded-xl border p-3 flex flex-col justify-between gap-2.5 ${
                step.done ? "border-emerald-500/25 bg-emerald-500/5" : "border-border bg-[#12121a]/70"
              }`}
            >
              <div className="space-y-1">
                <div className="flex items-center gap-1.5 text-xs font-semibold text-slate-100">
                  {step.done ? (
                    <CheckCircle2 className="h-3.5 w-3.5 text-emerald-400 shrink-0" />
                  ) : (
                    <Clock className="h-3.5 w-3.5 text-amber-400 shrink-0" />
                  )}
                  <span>{step.title}</span>
                </div>
                <p className="text-[11px] text-slate-400 break-words">{step.desc}</p>
              </div>
              {step.id === "agent" ? (
                <Button size="sm" variant={step.done ? "ghost" : "secondary"} className="h-7 text-xs w-fit" onClick={() => setIsPairingDialogOpen(true)}>
                  {step.done ? "Manage device" : "Connect Agent"}
                </Button>
              ) : step.id === "workspace" ? (
                <Link href="/workspace">
                  <Button size="sm" variant={step.done ? "ghost" : "secondary"} className="h-7 text-xs">
                    {step.done ? "Open Workspace" : "Select Folder"}
                  </Button>
                </Link>
              ) : (
                <Link href="/models">
                  <Button size="sm" variant={step.done ? "ghost" : "secondary"} className="h-7 text-xs">
                    {step.done ? "Manage Providers" : "Add Provider"}
                  </Button>
                </Link>
              )}
            </div>
          ))}
        </CardContent>
      </Card>

      {/* 4 Primary Metric Cards */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        {/* Metric 1 */}
        <Card className="hover:border-indigo-500/30 transition">
          <CardContent className="flex items-center gap-3 pt-5">
            <div className={`p-3 rounded-xl ${isAgentActive ? "bg-emerald-500/10 text-emerald-400" : "bg-rose-500/10 text-rose-400"}`}>
              <Laptop className="h-5 w-5" />
            </div>
            <div>
              <p className="text-[11px] font-medium text-slate-400 uppercase tracking-wider">Local Agent</p>
              <h4 className="text-base font-bold text-slate-100 flex items-center gap-1.5 mt-0.5">
                {isAgentActive ? activeDevice?.name : "Offline / Unpaired"}
              </h4>
              <p className="text-[10px] text-slate-500 mt-0.5">
                {devices.length} registered workstation{devices.length === 1 ? "" : "s"}
              </p>
            </div>
          </CardContent>
        </Card>

        {/* Metric 2 */}
        <Card className="hover:border-indigo-500/30 transition">
          <CardContent className="flex items-center gap-3 pt-5">
            <div className="p-3 rounded-xl bg-indigo-500/10 text-indigo-400">
              <FolderGit2 className="h-5 w-5" />
            </div>
            <div>
              <p className="text-[11px] font-medium text-slate-400 uppercase tracking-wider">Active Workspace</p>
              <h4 className="text-base font-bold text-slate-100 truncate max-w-[130px] mt-0.5">
                {activeWorkspace ? activeWorkspace.name : "None Selected"}
              </h4>
              <p className="text-[10px] text-slate-500 mt-0.5">
                {workspaces.length} allowed root path{workspaces.length === 1 ? "" : "s"}
              </p>
            </div>
          </CardContent>
        </Card>

        {/* Metric 3 */}
        <Card className="hover:border-indigo-500/30 transition">
          <CardContent className="flex items-center gap-3 pt-5">
            <div className="p-3 rounded-xl bg-violet-500/10 text-violet-400">
              <Cpu className="h-5 w-5" />
            </div>
            <div>
              <p className="text-[11px] font-medium text-slate-400 uppercase tracking-wider">Model Providers</p>
              <h4 className="text-base font-bold text-slate-100 mt-0.5">
                {providers.filter((p) => p.is_enabled).length} Enabled
              </h4>
              <p className="text-[10px] text-slate-500 mt-0.5">Multi-Provider Router</p>
            </div>
          </CardContent>
        </Card>

        {/* Metric 4 */}
        <Card className="hover:border-indigo-500/30 transition">
          <CardContent className="flex items-center gap-3 pt-5">
            <div className="p-3 rounded-xl bg-ember/10 text-ember-hot">
              <Zap className="h-5 w-5" />
            </div>
            <div>
              <p className="text-[11px] font-medium text-slate-400 uppercase tracking-wider">Active Tasks</p>
              <h4 className="text-base font-bold text-slate-100 mt-0.5">
                {tasks.filter((t) => t.status === "EXECUTING" || t.status === "PLANNING").length} Running
              </h4>
              <p className="text-[10px] text-slate-500 mt-0.5">{tasks.length} total sessions</p>
            </div>
          </CardContent>
        </Card>
      </div>

      {/* Main Content Grid: Recent Sessions & Agent Activity */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        {/* Left: Recent Tasks / Sessions (2 cols) */}
        <div className="lg:col-span-2 space-y-4">
          <Card>
            <CardHeader className="flex flex-row items-center justify-between pb-3">
              <div>
                <CardTitle>Autonomous Tasks</CardTitle>
                <CardDescription>Multi-step coding sessions and verification status</CardDescription>
              </div>
              <Link href="/agent-studio" className="text-xs text-indigo-400 hover:text-indigo-300 flex items-center gap-1 font-medium">
                Open Studio <ArrowRight className="h-3 w-3" />
              </Link>
            </CardHeader>
            <CardContent>
              {tasksError ? (
                <div role="alert" className="rounded-lg border border-rose-500/25 bg-rose-500/10 px-3.5 py-3 text-xs text-rose-200">
                  Could not load tasks: {tasksError}
                </div>
              ) : tasks.length === 0 ? (
                <div className="flex flex-col items-center justify-center py-10 text-center">
                  <div className="h-10 w-10 rounded-full bg-[#1c1c2c] flex items-center justify-center text-slate-400 mb-3">
                    <Terminal className="h-5 w-5 text-indigo-400" />
                  </div>
                  <h4 className="text-sm font-semibold text-slate-200">No active engineering tasks</h4>
                  <p className="text-xs text-slate-500 max-w-sm mt-1 mb-4">
                    Give FORGE AI a feature to implement, a bug to diagnose, or an entire repo to inspect.
                  </p>
                  <Link href="/agent-studio">
                    <Button size="sm" variant="outline" className="text-xs">
                      Create First Task
                    </Button>
                  </Link>
                </div>
              ) : (
                <div className="space-y-3">
                  {tasks.slice(0, 5).map((task) => (
                    <div
                      key={task.id}
                      className="flex items-center justify-between p-3 rounded-lg bg-[#151522] border border-[#212136] hover:border-indigo-500/30 transition"
                    >
                      <div className="space-y-1">
                        <div className="flex items-center gap-2">
                          <span className="text-xs font-semibold text-slate-200">{task.description}</span>
                          <Badge variant={task.status === "COMPLETED" ? "success" : "default"} className="text-[10px]">
                            {task.status}
                          </Badge>
                        </div>
                        <div className="text-[10px] text-slate-500 flex items-center gap-2">
                          <span>Complexity: {task.complexity}</span>
                          <span>•</span>
                          <span>Steps: {task.completed_steps?.length || 0}</span>
                        </div>
                      </div>
                      <Link href={`/agent-studio?task=${task.id}`}>
                        <Button variant="ghost" size="sm" className="h-7 text-xs">
                          Inspect
                        </Button>
                      </Link>
                    </div>
                  ))}
                </div>
              )}
            </CardContent>
          </Card>

          {/* Quick Actions Panel */}
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
            <Link href="/workspace" className="block group">
              <div className="p-4 rounded-xl border border-[#232338] bg-[#12121a]/70 hover:border-indigo-500/40 hover:bg-[#161624] transition space-y-1.5">
                <div className="flex items-center gap-2 text-indigo-400 font-semibold text-xs group-hover:text-indigo-300">
                  <Terminal className="h-4 w-4" /> Code Workspace
                </div>
                <p className="text-[11px] text-slate-400">Browse repo tree, inspect files, and review git diffs.</p>
              </div>
            </Link>

            <Link href="/models" className="block group">
              <div className="p-4 rounded-xl border border-[#232338] bg-[#12121a]/70 hover:border-indigo-500/40 hover:bg-[#161624] transition space-y-1.5">
                <div className="flex items-center gap-2 text-violet-400 font-semibold text-xs group-hover:text-violet-300">
                  <Cpu className="h-4 w-4" /> Multi-Model Hub
                </div>
                <p className="text-[11px] text-slate-400">Configure NIM, Gemini, Groq, DeepSeek, or local Ollama.</p>
              </div>
            </Link>

            <Link href="/intelligence" className="block group">
              <div className="p-4 rounded-xl border border-[#232338] bg-[#12121a]/70 hover:border-indigo-500/40 hover:bg-[#161624] transition space-y-1.5">
                <div className="flex items-center gap-2 text-cyan-400 font-semibold text-xs group-hover:text-cyan-300">
                  <Activity className="h-4 w-4" /> Code Intelligence
                </div>
                <p className="text-[11px] text-slate-400">Local symbol index and search for Python and TypeScript/JS.</p>
              </div>
            </Link>
          </div>
        </div>

        {/* Right: Connected Agent Diagnostics & Privacy/Troubleshooting (1 col) */}
        <div className="space-y-4">
          <Card>
            <CardHeader className="pb-3">
              <CardTitle className="text-sm">Agent Health &amp; Safety</CardTitle>
              <CardDescription>Live connection and execution boundaries</CardDescription>
            </CardHeader>
            <CardContent className="space-y-3">
              <div className="flex items-center justify-between text-xs py-1 border-b border-[#1c1c2e]">
                <span className="text-slate-400">Status</span>
                <span className={`font-semibold ${isAgentActive ? "text-emerald-400" : "text-rose-400"}`}>
                  {isAgentActive ? "ONLINE & READY" : "DISCONNECTED"}
                </span>
              </div>
              <div className="flex items-center justify-between text-xs py-1 border-b border-[#1c1c2e]">
                <span className="text-slate-400">OS Target</span>
                <span className="text-slate-200 font-mono text-[11px]">
                  {activeDevice?.device_type || "Not paired"}
                </span>
              </div>
              <div className="flex items-center justify-between text-xs py-1 border-b border-[#1c1c2e]">
                <span className="text-slate-400">File Boundary</span>
                <span className="text-emerald-400 font-medium">Approved Roots + Diff</span>
              </div>
              <div className="flex items-center justify-between text-xs py-1 border-b border-[#1c1c2e]">
                <span className="text-slate-400">Terminal Policy</span>
                <span className="text-indigo-400 font-medium">Approval + Risk Filter</span>
              </div>

              {!isAgentActive && (
                <div className="pt-2">
                  <Button
                    size="sm"
                    className="w-full text-xs"
                    onClick={() => setIsPairingDialogOpen(true)}
                  >
                    Pair Local Workspace
                  </Button>
                </div>
              )}
            </CardContent>
          </Card>

          {/* Privacy & Troubleshooting */}
          <Card>
            <CardHeader className="pb-2">
              <CardTitle className="text-sm">Privacy &amp; Troubleshooting</CardTitle>
              <CardDescription>How credentials and files are handled</CardDescription>
            </CardHeader>
            <CardContent className="space-y-2 text-[11px] text-slate-400">
              <p>
                <span className="text-slate-200 font-medium">BYOK &amp; Local-Only:</span> API keys are encrypted
                server-side and never returned to the browser. Use Ollama in Local-Only mode to keep prompts off cloud
                providers.
              </p>
              <p>
                <span className="text-slate-200 font-medium">Protected files:</span> <span className="font-mono">.env</span>{" "}
                and private key files are blocked by the local agent. Terminal commands are risk-classified and
                approval-gated (not an OS sandbox).
              </p>
              <p>
                <span className="text-slate-200 font-medium">Agent offline?</span> Run{" "}
                <span className="font-mono text-slate-300">python run.py</span> in{" "}
                <span className="font-mono text-slate-300">services/local-agent</span> and verify{" "}
                <span className="font-mono text-slate-300">approved_workspaces</span> in{" "}
                <span className="font-mono text-slate-300">forge-agent.toml</span>.
              </p>
            </CardContent>
          </Card>

          {/* Configured Adapters — the user's actual enabled providers, not a fixed list */}
          <Card>
            <CardHeader className="pb-3">
              <CardTitle className="text-sm">Configured Adapters</CardTitle>
              <CardDescription>Your enabled model providers</CardDescription>
            </CardHeader>
            <CardContent>
              {!hasLoadedProviders || loading ? (
                <div className="flex flex-wrap gap-1.5">
                  {[0, 1, 2].map((i) => (
                    <div key={i} className="h-5 w-16 rounded bg-[#141420] animate-pulse" />
                  ))}
                </div>
              ) : providersError ? (
                <div role="alert" className="text-xs text-rose-300">
                  Could not load providers: {providersError}
                </div>
              ) : providers.filter((p) => p.is_enabled).length === 0 ? (
                <div className="text-xs text-slate-400">
                  No providers configured yet.{" "}
                  <Link href="/models" className="text-ember-hot hover:underline">
                    Add one →
                  </Link>
                </div>
              ) : (
                <div className="flex flex-wrap gap-1.5">
                  {providers
                    .filter((p) => p.is_enabled)
                    .map((p) => (
                      <Badge key={p.id} variant="outline" className="text-[10px] bg-[#141420]">
                        {p.display_name}
                      </Badge>
                    ))}
                </div>
              )}
            </CardContent>
          </Card>
        </div>
      </div>
    </div>
  );
}
