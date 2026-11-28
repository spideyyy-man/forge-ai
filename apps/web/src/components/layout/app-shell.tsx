"use client";

import React, { useEffect } from "react";
import { usePathname } from "next/navigation";
import { Sidebar } from "@/components/layout/sidebar";
import { Topbar } from "@/components/layout/topbar";
import { DevicePairingModal } from "@/components/devices/device-pairing-modal";
import { AppBootstrap } from "@/components/providers/app-bootstrap";
import { AuthScreen } from "@/components/auth/auth-screen";
import { Toaster } from "@/components/ui/toaster";
import { Button } from "@/components/ui/button";
import { useAuthStore } from "@/stores/auth-store";
import { useDeviceStore } from "@/stores/device-store";
import { useSystemStore } from "@/stores/system-store";
import { useUIStore } from "@/stores/ui-store";
import { wsClient } from "@/lib/ws";
import { Loader2, WifiOff, RotateCw, Flame } from "lucide-react";

export const AppShell = ({ children }: { children: React.ReactNode }) => {
  const pathname = usePathname();
  const { user, isAuthenticated } = useAuthStore();
  const { backendStatus, authReady, lastError, requestRetry } = useSystemStore();
  const { addToast, mobileNavOpen, setMobileNavOpen } = useUIStore();

  // Close mobile navigation drawer on route change.
  useEffect(() => {
    setMobileNavOpen(false);
  }, [pathname, setMobileNavOpen]);

  // Dismiss mobile navigation drawer on Escape key.
  useEffect(() => {
    if (!mobileNavOpen) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        setMobileNavOpen(false);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [mobileNavOpen, setMobileNavOpen]);

  // Connect authenticated user WebSocket only after verified session.
  useEffect(() => {
    if (user?.id && isAuthenticated) {
      wsClient.connect(user.id);
    }
    return () => {
      wsClient.disconnect();
    };
  }, [user?.id, isAuthenticated]);

  // Load private account data only after a verified user session exists.
  useEffect(() => {
    if (!user?.id || !isAuthenticated) return;
    void useDeviceStore.getState().refreshAll();
  }, [user?.id, isAuthenticated]);

  // Keep agent connection status live across the whole app, and toast on
  // connect/disconnect transitions so "agent connected" has real feedback.
  useEffect(() => {
    if (!user?.id || !isAuthenticated) return;
    let active = true;
    let connectedIds = new Set<string>();
    let initialized = false;

    const poll = async () => {
      await useDeviceStore.getState().fetchDevices();
      if (!active) return;
      const devices = useDeviceStore.getState().devices;
      const nowConnected = new Set(devices.filter((d) => d.is_connected).map((d) => d.id));
      if (initialized) {
        for (const d of devices) {
          if (d.is_connected && !connectedIds.has(d.id)) {
            addToast("success", `Local agent "${d.name}" connected.`);
          }
        }
        for (const id of connectedIds) {
          if (!nowConnected.has(id)) {
            const d = devices.find((x) => x.id === id);
            addToast("info", `Local agent ${d ? `"${d.name}" ` : ""}disconnected.`);
          }
        }
      }
      connectedIds = nowConnected;
      initialized = true;
    };

    const timer = setInterval(poll, 8000);
    return () => {
      active = false;
      clearInterval(timer);
    };
  }, [user?.id, isAuthenticated, addToast]);

  // Full-bleed routes (Agent Studio) manage their own internal scroll and padding.
  const isFullBleedRoute = pathname === "/" || pathname === "/agent-studio";

  let content: React.ReactNode;

  if (!authReady && backendStatus === "offline") {
    content = (
      <main className="grid min-h-screen place-items-center bg-[#09090d] px-6 text-slate-200">
        <div className="w-full max-w-md rounded-2xl border border-white/10 bg-[#111119] p-6 sm:p-8 shadow-2xl space-y-5">
          <div className="flex items-center gap-3">
            <span className="flex h-9 w-9 items-center justify-center rounded-xl bg-gradient-to-br from-orange-400 to-orange-700">
              <Flame className="h-4 w-4 text-white" />
            </span>
            <span className="font-display text-base font-bold tracking-wide text-white">
              FORGE <span className="font-mono text-xs text-orange-400">AI</span>
            </span>
          </div>

          <div className="space-y-2">
            <div className="flex items-center gap-2 text-rose-300">
              <WifiOff className="h-4 w-4 shrink-0" />
              <h1 className="text-lg font-semibold text-white">Backend unavailable</h1>
            </div>
            <p className="text-sm leading-6 text-slate-400">
              {lastError ?? "Could not reach the FORGE AI API server."}
            </p>
            <p className="text-xs leading-5 text-slate-500">
              Make sure the FastAPI server in <code className="font-mono text-slate-300">apps/api</code> is running,
              then retry the connection.
            </p>
          </div>

          <Button onClick={() => requestRetry()} className="w-full">
            <RotateCw className="h-4 w-4" />
            Retry connection
          </Button>
        </div>
      </main>
    );
  } else if (!authReady) {
    content = (
      <main className="grid min-h-screen place-items-center bg-[#09090d] px-4 text-slate-300">
        <div className="flex items-center gap-3 rounded-xl border border-white/10 bg-white/[0.03] px-5 py-4 text-sm">
          <Loader2 className="h-4 w-4 animate-spin text-orange-400" />
          Checking your Forge session…
        </div>
      </main>
    );
  } else if (!isAuthenticated || !user) {
    content = <AuthScreen />;
  } else {
    content = (
      <div className="flex h-screen w-screen overflow-hidden text-foreground">
        {/* Desktop persistent sidebar */}
        <div className="hidden md:flex shrink-0">
          <Sidebar />
        </div>

        {/* Mobile slide-over navigation drawer */}
        {mobileNavOpen && (
          <div className="fixed inset-0 z-40 flex md:hidden" role="dialog" aria-modal="true" aria-label="Navigation menu">
            <div
              aria-hidden="true"
              data-testid="mobile-nav-backdrop"
              className="fixed inset-0 bg-black/70 backdrop-blur-xs"
              onClick={() => setMobileNavOpen(false)}
            />
            <div className="relative z-10 flex h-full">
              <Sidebar mobile />
            </div>
          </div>
        )}

        <div className="flex min-w-0 flex-1 flex-col overflow-hidden">
          <Topbar />
          <main
            className={
              isFullBleedRoute
                ? "min-h-0 flex-1 overflow-hidden"
                : "min-h-0 flex-1 overflow-y-auto px-4 py-5 sm:px-6 sm:py-6"
            }
          >
            {children}
          </main>
        </div>

        <DevicePairingModal />
        <Toaster />
      </div>
    );
  }

  return (
    <>
      <AppBootstrap />
      {content}
    </>
  );
};
