"use client";

import React, { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { ArrowRight, History, ShieldCheck } from "lucide-react";
import { api } from "@/lib/api";
import { AUDIT_INTENT, useUIStore, type StudioIntent } from "@/stores/ui-store";
import { Button } from "@/components/ui/button";
import type { Conversation } from "@/types";

// Label on the chip, then the full request. Starters stay in one plain page so the preview can show them.
const IDEAS = [
  ["Landing page", "Build a landing page for a small business in index.html, with a menu, three services and a contact form. Plain HTML, CSS and JavaScript, no external libraries. Make it work well on phones."],
  ["Quiz game", "Build a 10-question quiz game in index.html with a score and a play-again button. Plain HTML, CSS and JavaScript, no external libraries."],
  ["To-do app", "Build a to-do app in index.html where I can add, tick off and delete tasks, and they are still there after a reload. Plain HTML, CSS and JavaScript, no external libraries."],
  ["Explain this project", "Explain how this project is put together, in plain words. Change nothing."],
  ["Find and fix a bug", "Find and fix one bug, then show me the diff."],
];

const CHAT_IDEAS = [
  ["Plan a first project", "Help me choose a small first coding project. Ask me what I like, then suggest three ideas."],
  ["Explain a concept", "Explain what an API is with an everyday example."],
  ["Understand an error", "I got this error message. Explain what it means and how to fix it:\n\n"],
];

/** Say what you want, or pick up a recent task. Without a project it starts a chat. Nothing is sent from here. */
export function HomeStart({ projectName }: { projectName: string | null }) {
  const router = useRouter();
  const [text, setText] = useState("");
  const [recent, setRecent] = useState<Conversation[]>([]);

  useEffect(() => {
    api.getConversations().then((list) => setRecent(list.slice(0, 4)), () => setRecent([]));
  }, []);

  const open = (intent: StudioIntent) => {
    useUIStore.getState().setStudioIntent(intent);
    router.push("/agent-studio");
  };

  return (
    <div className="space-y-6">
      <form
        onSubmit={(event) => {
          event.preventDefault();
          if (text.trim()) open({ draft: text.trim(), chat: !projectName });
        }}
        className="forge-plate space-y-3 rounded-xl p-4"
      >
        <label htmlFor="home-task" className="block text-base font-semibold text-white">
          {projectName ? `What should we build in ${projectName}?` : "Ask Forge anything"}
        </label>
        <textarea
          id="home-task"
          rows={3}
          value={text}
          onChange={(event) => setText(event.target.value)}
          className="w-full resize-none rounded-lg border border-border bg-background px-3 py-2 text-sm text-slate-100 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ember/60"
        />
        <div className="flex flex-wrap items-center justify-between gap-3">
          <ul className="flex flex-wrap gap-2" aria-label="Example tasks">
            {(projectName ? IDEAS : CHAT_IDEAS).map(([label, request]) => (
              <li key={label}>
                <button
                  type="button"
                  onClick={() => setText(request)}
                  className="cursor-pointer rounded-full border border-border px-3 py-1 text-xs text-slate-300 hover:border-ember/50 hover:text-white focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ember/60"
                >
                  {label}
                </button>
              </li>
            ))}
            {projectName && <li>
              <button
                type="button"
                onClick={() => open(AUDIT_INTENT)}
                className="inline-flex cursor-pointer items-center gap-1 rounded-full border border-iris/40 bg-iris/10 px-3 py-1 text-xs text-iris-bright hover:border-iris focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ember/60"
              >
                <ShieldCheck aria-hidden className="h-3 w-3" /> Audit my uncommitted changes
              </button>
            </li>}
          </ul>
          <Button type="submit" size="sm" disabled={!text.trim()}>
            Continue in Studio <ArrowRight aria-hidden className="h-3.5 w-3.5" />
          </Button>
        </div>
        <p className="text-xs text-muted-foreground">{projectName ? "You can pick the model and mode there before sending." : "Chat answers questions. To let the agent work on files, finish the setup below."}</p>
      </form>

      {recent.length > 0 && (
        <section aria-labelledby="recent-tasks" className="space-y-2">
          <h2 id="recent-tasks" className="text-sm font-semibold text-white">Pick up where you left off</h2>
          <ul className="grid gap-2 sm:grid-cols-2">
            {recent.map((task) => (
              <li key={task.id}>
                <button
                  type="button"
                  onClick={() => open({ conversationId: task.id })}
                  className="flex w-full cursor-pointer items-center gap-2 rounded-lg border border-border bg-surface px-3 py-2.5 text-left text-sm text-slate-200 hover:border-border-strong hover:text-white focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ember/60"
                >
                  <History aria-hidden className="h-4 w-4 shrink-0 text-muted" />
                  <span className="truncate">{task.title || "Untitled task"}</span>
                </button>
              </li>
            ))}
          </ul>
        </section>
      )}
    </div>
  );
}
