"use client";

import React, { useEffect } from "react";
import { usePathname } from "next/navigation";
import { MotionConfig } from "framer-motion";
import { CommandMenu } from "@/components/layout/command-menu";
import { Sidebar } from "@/components/layout/sidebar";
import { Topbar } from "@/components/layout/topbar";
import { DevicePairingModal } from "@/components/devices/device-pairing-modal";
import { AppBootstrap } from "@/components/providers/app-bootstrap";
import { AuthScreen } from "@/components/auth/auth-screen";
import { ForgeSessionIntro } from "@/components/layout/forge-intro";
import { Toaster } from "@/components/ui/toaster";
import { Button } from "@/components/ui/button";
import { useAuthStore } from "@/stores/auth-store";
import { useDeviceStore } from "@/stores/device-store";
import { useSystemStore } from "@/stores/system-store";
import { useLimitsStore } from "@/stores/limits-store";
import { useUIStore } from "@/stores/ui-store";
import { wsClient } from "@/lib/ws";
import { WifiOff, RotateCw } from "lucide-react";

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

  // Free requests left today: on sign-in, once a minute, and soon after each model call.
  useEffect(() => {
    if (!user?.id || !isAuthenticated) return;
    const refresh = () => void useLimitsStore.getState().refresh();
    refresh();
    let soon: ReturnType<typeof setTimeout> | undefined;
    const timer = setInterval(refresh, 60_000);
    const stop = wsClient.subscribe((message) => {
      if ((message as unknown as { event_type?: string }).event_type !== "model_call") return;
      clearTimeout(soon);
      soon = setTimeout(refresh, 1500);
    });
    return () => {
      clearInterval(timer);
      clearTimeout(soon);
      stop();
    };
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

  // Full-bleed routes (Studio) manage their own internal scroll and padding.
  const isFullBleedRoute = pathname === "/agent-studio";

  let content: React.ReactNode;

  if (!authReady && backendStatus === "offline") {
    content = (
      <main className="grid min-h-dvh place-items-center mat px-4 py-8">
        <div className="w-full max-w-md space-y-6">
          <p className="font-display text-xl font-bold">Forge</p>
          <div className="sheet space-y-4 rounded-lg p-5 sm:p-6">
            <div className="flex items-center gap-2.5">
              <WifiOff className="h-5 w-5 shrink-0 text-danger" aria-hidden="true" />
              <h1 className="text-xl font-semibold text-foreground">Forge is not running</h1>
            </div>
            <p className="break-words text-sm leading-6 text-slate-200">
              {lastError ?? "This page could not reach the Forge server."}
            </p>
            <p className="text-sm leading-6 text-muted-foreground">
              Start Docker Desktop if you installed Forge with Docker, or start the server in{" "}
              <code className="font-mono">apps/api</code>. Then try again.
            </p>
            <Button onClick={() => requestRetry()} size="lg" className="w-full text-sm">
              <RotateCw className="h-4 w-4" aria-hidden="true" />
              Retry connection
            </Button>
          </div>
        </div>
      </main>
    );
  } else if (!authReady) {
    content = <ForgeSessionIntro />;
  } else if (!isAuthenticated || !user) {
    content = <AuthScreen />;
  } else {
    content = (
      <div className="flex h-dvh w-screen overflow-hidden text-foreground">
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
              className="fixed inset-0 bg-[#06281f]/60 backdrop-blur-xs"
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
                : "min-h-0 flex-1 overflow-y-auto px-4 py-6 sm:px-8 sm:py-8"
            }
          >
            {/* A short rise on each page change; CSS only, off with reduced motion. */}
            <div key={pathname} className={isFullBleedRoute ? "forge-page h-full" : "forge-page"}>
              {children}
            </div>
          </main>
        </div>

        <DevicePairingModal />
        <Toaster />
        <CommandMenu />
      </div>
    );
  }

  return (
    <>
      <AppBootstrap />
      {/* Framer animations follow the system's reduced-motion setting. */}
      <MotionConfig reducedMotion="user">{content}</MotionConfig>
    </>
  );
};
