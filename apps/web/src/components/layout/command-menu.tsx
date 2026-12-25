"use client";

import React, { useEffect, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { Search } from "lucide-react";
import { AUDIT_INTENT, useUIStore, type StudioIntent } from "@/stores/ui-store";
import { useDeviceStore } from "@/stores/device-store";
import { api } from "@/lib/api";
import type { Conversation } from "@/types";

const PAGES: [string, string][] = [
  ["Home", "/"], ["Projects", "/projects"], ["Studio", "/agent-studio"], ["Models and keys", "/models"],
  ["Usage and free limits", "/usage"], ["Skills", "/skills"], ["Transport", "/transport"], ["Settings", "/settings"],
];

/** Ctrl+K / Cmd+K: type where you want to go. The native dialog supplies focus trapping and Escape. */
export function CommandMenu() {
  const router = useRouter();
  const setPairing = useUIStore((s) => s.setIsPairingDialogOpen);
  const dialog = useRef<HTMLDialogElement>(null);
  const [query, setQuery] = useState("");
  const [index, setIndex] = useState(0);
  const [tasks, setTasks] = useState<Conversation[]>([]);
  const projects = useDeviceStore((s) => s.projects);

  useEffect(() => {
    const show = () => {
      setQuery("");
      setIndex(0);
      dialog.current?.showModal();
      // Fetched on each open so new tasks are findable; pages still work if it fails.
      api.getConversations().then(setTasks, () => setTasks([]));
    };
    const onKey = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        if (dialog.current?.open) dialog.current.close();
        else show();
      }
    };
    window.addEventListener("keydown", onKey);
    window.addEventListener("forge:command-menu", show);
    return () => {
      window.removeEventListener("keydown", onKey);
      window.removeEventListener("forge:command-menu", show);
    };
  }, []);

  const openStudio = (intent: StudioIntent) => {
    useUIStore.getState().setStudioIntent(intent);
    router.push("/agent-studio");
  };

  const commands = [
    ...PAGES.map(([label, href]) => ({ label, run: () => router.push(href) })),
    { label: "Connect a device", run: () => setPairing(true) },
    { label: "New task", run: () => openStudio({ draft: "" }) },
    { label: "Audit my uncommitted changes", run: () => openStudio(AUDIT_INTENT) },
    ...projects.map((p) => ({ label: `Project: ${p.name}`, run: () => router.push(`/projects/${p.id}`) })),
    ...tasks.map((t) => ({ label: `Task: ${t.title || "Untitled task"}`, run: () => openStudio({ conversationId: t.id }) })),
  ]
    .map((c, id) => ({ ...c, id }))
    .filter((c) => c.label.toLowerCase().includes(query.trim().toLowerCase()))
    .slice(0, 12); // shortcut: typing narrows the list; no grouping or fuzzy ranking

  const run = (i: number) => {
    const command = commands[i];
    if (!command) return;
    dialog.current?.close();
    command.run();
  };

  return (
    <dialog
      ref={dialog}
      aria-label="Command menu"
      onClick={(e) => e.target === e.currentTarget && e.currentTarget.close()}
      className="forge-plate m-auto mt-[15vh] w-[min(32rem,92vw)] rounded-xl p-0 text-foreground backdrop:bg-[#06281f]/60 backdrop:backdrop-blur-sm"
    >
      <div className="flex items-center gap-2 border-b border-border px-3">
        <Search aria-hidden className="h-4 w-4 text-muted" />
        <input
          autoFocus
          value={query}
          onChange={(e) => {
            setQuery(e.target.value);
            setIndex(0);
          }}
          onKeyDown={(e) => {
            if (e.key === "ArrowDown" || e.key === "ArrowUp") {
              e.preventDefault();
              const step = e.key === "ArrowDown" ? 1 : -1;
              setIndex((i) => (i + step + commands.length) % Math.max(commands.length, 1));
            } else if (e.key === "Enter") run(index);
          }}
          aria-label="Search pages and actions"
          placeholder="Search pages, projects, tasks"
          className="h-12 w-full bg-transparent text-sm outline-none"
        />
      </div>
      <ul className="max-h-72 overflow-y-auto p-1.5">
        {commands.map((c, i) => (
          <li key={c.id}>
            <button
              type="button"
              onClick={() => run(i)}
              onMouseMove={() => setIndex(i)}
              className={`w-full rounded-md px-3 py-2 text-left text-sm ${i === index ? "bg-primary text-on-primary" : "text-slate-200"}`}
            >
              {c.label}
            </button>
          </li>
        ))}
        {!commands.length && <li className="px-3 py-2 text-sm text-muted">No match.</li>}
      </ul>
    </dialog>
  );
}
