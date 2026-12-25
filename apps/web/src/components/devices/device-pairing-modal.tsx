"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { useDeviceStore } from "@/stores/device-store";
import { useUIStore } from "@/stores/ui-store";
import { api } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { CheckCircle, Copy, AlertCircle, Loader2, Trash2, X } from "lucide-react";

const showAsModal = (dialog: HTMLDialogElement | null) => {
  if (!dialog) return;
  const opener = document.activeElement as HTMLElement | null;
  dialog.showModal();
  return () => {
    dialog.close();
    opener?.focus();
  };
};

export const DevicePairingModal = () => {
  const { isPairingDialogOpen, setIsPairingDialogOpen } = useUIStore();
  const { registerDevice, isLoading, devices, fetchDevices, revokeDevice } = useDeviceStore();
  const [deviceName, setDeviceName] = useState("Local-Machine");
  const [generatedPairingCode, setGeneratedPairingCode] = useState<string | null>(null);
  const [deviceId, setDeviceId] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);
  const [copiedCmd, setCopiedCmd] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [connected, setConnected] = useState(false);

  // Load the device list whenever the dialog opens, so existing/stale devices show.
  useEffect(() => {
    if (isPairingDialogOpen) fetchDevices();
  }, [isPairingDialogOpen, fetchDevices]);

  // After a code is shown, poll the device until the agent actually connects — this
  // turns the blind copy-paste-and-hope into a confirmed "Agent connected".
  useEffect(() => {
    if (!deviceId || connected) return;
    let stop = false;
    const tick = async () => {
      try {
        const d = await api.getDevice(deviceId);
        if (!stop && d.is_connected) {
          setConnected(true);
          fetchDevices();
        }
      } catch {
        /* keep polling */
      }
    };
    const id = setInterval(tick, 2500);
    tick();
    return () => {
      stop = true;
      clearInterval(id);
    };
  }, [deviceId, connected, fetchDevices]);

  // Close on Escape key for practical keyboard navigation.
  useEffect(() => {
    if (!isPairingDialogOpen) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        setIsPairingDialogOpen(false);
        setGeneratedPairingCode(null);
        setDeviceId(null);
        setError(null);
        setConnected(false);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [isPairingDialogOpen, setIsPairingDialogOpen]);

  if (!isPairingDialogOpen) return null;

  // Absolute path (from .env.local) so the command runs from ANY directory. Falls back to
  // the repo-root-relative path if the env var isn't set.
  const agentScript = process.env.NEXT_PUBLIC_AGENT_SCRIPT || "scripts\\run-agent.ps1";
  // Repo-relative agent dir for the manual fallback, derived from the script path.
  const agentDir = agentScript.replace(/[\\/]scripts[\\/]run-agent\.ps1$/i, "\\services\\local-agent");
  // The agent defaults to port 8000, so always tell it where this site's API really is.
  const apiUrl = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000/api";
  const server = apiUrl.replace(/^http/, "ws").replace(/\/api\/?$/, "/ws/agent");
  const runCommand =
    generatedPairingCode && deviceId
      ? `powershell -ExecutionPolicy Bypass -File "${agentScript}" -PairingCode ${generatedPairingCode} -DeviceId ${deviceId} -Api ${apiUrl} -Server ${server}`
      : "";

  const handleCopyCommand = () => {
    if (runCommand) {
      navigator.clipboard.writeText(runCommand);
      setCopiedCmd(true);
      setTimeout(() => setCopiedCmd(false), 2000);
    }
  };

  const handleGenerateCode = async () => {
    setError(null);
    try {
      const dev = await registerDevice(deviceName, "WINDOWS");
      setGeneratedPairingCode(dev.pairing_code || "PENDING");
      setDeviceId(dev.id);
    } catch (err: any) {
      setError(err.message || "Failed to generate pairing code");
    }
  };

  const handleCopy = () => {
    if (generatedPairingCode) {
      navigator.clipboard.writeText(generatedPairingCode);
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    }
  };

  const handleClose = () => {
    setIsPairingDialogOpen(false);
    setGeneratedPairingCode(null);
    setDeviceId(null);
    setError(null);
    setConnected(false);
  };

  const handleRevoke = async (id: string, name: string) => {
    if (!window.confirm(`Revoke "${name}"? The agent on that machine will be disconnected and must be paired again.`)) return;
    try {
      await revokeDevice(id);
    } catch (err: any) {
      setError(err.message || "Could not revoke device.");
    }
  };

  const paired = devices.filter((d) => d.status !== "REVOKED");

  return (
    <dialog
      ref={showAsModal}
      aria-labelledby="pair-agent-title"
      onCancel={(e) => e.preventDefault()}
      className="m-auto w-[calc(100%-2rem)] max-w-lg rounded-lg border border-border-strong bg-surface p-0 text-foreground shadow-2xl backdrop:bg-[#06281f]/60"
    >
      <div className="flex max-h-[90vh] flex-col overflow-hidden">
        <div className="flex items-start justify-between gap-3 border-b border-border px-5 py-4">
          <div>
            <h2 id="pair-agent-title" className="text-lg font-semibold text-foreground">Connect your local agent</h2>
            <p className="mt-1 text-sm leading-6 text-muted-foreground">
              Pair this machine so Forge can work in the folders you approve.
            </p>
          </div>
          <button type="button" onClick={handleClose} aria-label="Close device pairing" className="cursor-pointer rounded-md p-1.5 text-slate-400 hover:bg-surface-elevated hover:text-foreground">
            <X className="h-4 w-4" aria-hidden="true" />
          </button>
        </div>

        <div className="flex-1 space-y-5 overflow-y-auto px-5 py-5">
          {error && (
            <div role="alert" className="flex items-start gap-2 rounded-md border border-danger/40 bg-danger/10 p-3 text-sm text-rose-200">
              <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-danger" aria-hidden="true" />
              <span>{error}</span>
            </div>
          )}

          {!generatedPairingCode ? (
            <>
              <form
                onSubmit={(e) => {
                  e.preventDefault();
                  if (!isLoading && deviceName.trim()) void handleGenerateCode();
                }}
              >
                <label htmlFor="device-label" className="mb-1.5 block text-sm font-medium">Device name</label>
                <div className="flex flex-col gap-2 sm:flex-row">
                  <input
                    id="device-label"
                    type="text"
                    value={deviceName}
                    onChange={(e) => setDeviceName(e.target.value)}
                    placeholder="e.g. My-Windows-Workstation"
                    className="h-9 min-w-0 flex-1 rounded-md border border-border-strong bg-background px-3 text-sm placeholder:text-muted focus:border-iris"
                  />
                  <Button type="submit" disabled={isLoading || !deviceName.trim()}>
                    {isLoading && <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden="true" />}
                    {isLoading ? "Generating…" : "Generate code"}
                  </Button>
                </div>
                <p className="mt-2 text-xs text-muted">You get a one-time pairing code to run on that machine.</p>
              </form>

              {paired.length > 0 && (
                <div>
                  <h3 className="text-sm font-semibold text-foreground">Paired devices</h3>
                  <ul className="mt-2 divide-y divide-border border-y border-border">
                    {paired.map((d) => (
                      <li key={d.id} className="flex items-center justify-between gap-3 py-2.5">
                        <div className="min-w-0">
                          <p className="truncate text-sm">{d.name}</p>
                          <p className={`text-xs ${d.is_connected ? "text-success" : d.status === "ACTIVE" ? "text-ember-hot" : "text-muted"}`}>
                            {d.is_connected ? "Connected" : d.status === "ACTIVE" ? "Paired, not running" : "Awaiting pairing"}
                          </p>
                        </div>
                        <Button type="button" size="sm" variant="ghost" onClick={() => handleRevoke(d.id, d.name)} aria-label={`Revoke ${d.name}`}>
                          <Trash2 className="h-3.5 w-3.5" aria-hidden="true" /> Revoke
                        </Button>
                      </li>
                    ))}
                  </ul>
                </div>
              )}
            </>
          ) : (
            <>
              <div className="flex flex-wrap items-center justify-between gap-3">
                <div>
                  <p className="text-sm text-muted-foreground">Pairing code</p>
                  <p className="font-mono text-3xl font-semibold tracking-widest text-foreground">{generatedPairingCode}</p>
                </div>
                <Button type="button" variant="outline" size="sm" onClick={handleCopy}>
                  {copied ? <CheckCircle className="h-3.5 w-3.5 text-success" aria-hidden="true" /> : <Copy className="h-3.5 w-3.5" aria-hidden="true" />}
                  {copied ? "Copied" : "Copy code"}
                </Button>
              </div>

              <div className="space-y-2">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <h3 className="text-sm font-semibold text-foreground">Run this in PowerShell</h3>
                  <Button type="button" variant="secondary" size="sm" onClick={handleCopyCommand}>
                    {copiedCmd ? <CheckCircle className="h-3.5 w-3.5 text-success" aria-hidden="true" /> : <Copy className="h-3.5 w-3.5" aria-hidden="true" />}
                    {copiedCmd ? "Copied" : "Copy command"}
                  </Button>
                </div>
                <code className="block select-all whitespace-pre-wrap break-all rounded-md border border-border bg-background p-3 font-mono text-xs leading-5">
                  {runCommand}
                </code>
                <p className="text-xs leading-5 text-muted">
                  {!process.env.NEXT_PUBLIC_AGENT_SCRIPT && "Run it from the Forge folder. "}Keep the window open while you work. The first launch can take around 40 seconds.
                </p>
                <details className="text-xs text-muted-foreground">
                  <summary className="cursor-pointer py-1 hover:text-foreground">Run it manually instead</summary>
                  <code className="mt-1.5 block select-all overflow-x-auto whitespace-pre rounded-md border border-border bg-background p-3 font-mono">
                    {`cd "${agentDir}"\n.\\venv\\Scripts\\python.exe run.py --pair ${generatedPairingCode} --device-id ${deviceId} --api ${apiUrl} --server ${server}`}
                  </code>
                </details>
              </div>

              <div role="status">
                {connected ? (
                  <div className="flex flex-wrap items-center justify-between gap-2 rounded-md border border-success/40 bg-success/10 p-3 text-sm">
                    <span className="flex items-center gap-2">
                      <CheckCircle className="h-4 w-4 shrink-0 text-success" aria-hidden="true" />
                      Device connected. Next, add a model.
                    </span>
                    <Link href="/models" onClick={handleClose} className="font-semibold text-foreground underline underline-offset-4">
                      Add a model
                    </Link>
                  </div>
                ) : (
                  <p className="flex items-center gap-2 text-sm text-muted-foreground">
                    <Loader2 className="h-4 w-4 animate-spin text-iris-bright" aria-hidden="true" /> Waiting for the agent to connect…
                  </p>
                )}
              </div>
            </>
          )}
        </div>

        {generatedPairingCode && (
          <div className="flex justify-end border-t border-border px-5 py-3.5">
            <Button type="button" size="sm" variant={connected ? "primary" : "secondary"} onClick={handleClose}>
              Done
            </Button>
          </div>
        )}
      </div>
    </dialog>
  );
};
