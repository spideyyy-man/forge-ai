"use client";

import React, { useEffect, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { ArrowRight, History, ShieldCheck } from "lucide-react";
import { api } from "@/lib/api";
import { AUDIT_INTENT, useUIStore, type StudioIntent } from "@/stores/ui-store";
import { IDEA_ART } from "@/components/overview/idea-art";
import { FreeLeft } from "@/components/usage/free-left";
import { Button } from "@/components/ui/button";
import type { Conversation } from "@/types";

// Label, then the full request. These stay in one plain page so the preview can show them.
const PLAIN = "Plain HTML, CSS and JavaScript in index.html, no external libraries. Make it work well on phones.";
const MAKE = [
  ["Landing page", `Build a landing page for a small business, with a menu, three services and a contact form. ${PLAIN}`],
  ["Quiz game", `Build a 10-question quiz game with a score and a play-again button. ${PLAIN}`],
  ["To-do app", `Build a to-do app where I can add, tick off and delete tasks, and they are still there after a reload. ${PLAIN}`],
  ["Drawing pad", `Build a drawing pad with a few colours, three brush sizes, undo and a clear button. It should work with a mouse and with a finger. ${PLAIN}`],
  ["Budget tracker", `Build a budget tracker where I add income and expenses by category and see the total and a simple bar chart. Keep the data after a reload. ${PLAIN}`],
  ["Focus timer", `Build a focus timer: 25 minutes of work, 5 of break, with start, pause and reset, and a count of finished rounds. ${PLAIN}`],
];

const EXISTING = [
  ["Explain this project", "Explain how this project is put together, in plain words. Change nothing."],
  ["Find and fix a bug", "Find and fix one bug, then show me the diff."],
];

const CHAT_IDEAS = [
  ["Plan a first project", "Help me choose a small first coding project. Ask me what I like, then suggest three ideas."],
  ["Explain a concept", "Explain what an API is with an everyday example."],
  ["Understand an error", "I got this error message. Explain what it means and how to fix it:\n\n"],
];

const chip = "inline-flex cursor-pointer items-center gap-1.5 rounded-md border border-on-mat/35 bg-mat px-3 py-1.5 text-sm text-on-mat transition-colors hover:border-on-mat hover:bg-on-mat/10";

/** The idea goes on a sheet on the mat. Without a project it starts a chat. Nothing is sent from here. */
export function HomeStart({ projectName }: { projectName: string | null }) {
  const router = useRouter();
  const box = useRef<HTMLTextAreaElement>(null);
  const [text, setText] = useState("");

  const open = (intent: StudioIntent) => {
    useUIStore.getState().setStudioIntent(intent);
    router.push("/agent-studio");
  };
  const fill = (request: string) => {
    setText(request);
    box.current?.focus();
  };

  return (
    <section aria-label="Start something" className="mat -mx-4 -mt-6 px-4 pb-8 pt-10 sm:-mx-8 sm:-mt-8 sm:px-8 sm:pb-10 sm:pt-14">
      <div className="mx-auto max-w-4xl">
        <label htmlFor="home-task" className="block break-words font-display text-3xl font-extrabold leading-tight sm:text-5xl">
          {projectName ? `What should we build in ${projectName}?` : "Ask Forge anything"}
        </label>

        <form
          onSubmit={(event) => {
            event.preventDefault();
            if (text.trim()) open({ draft: text.trim(), chat: !projectName });
          }}
          className="sheet taped mt-8 rounded-lg p-3 sm:p-4"
        >
          <textarea
            ref={box}
            id="home-task"
            rows={3}
            value={text}
            onChange={(event) => setText(event.target.value)}
            onKeyDown={(event) => {
              if (event.key === "Enter" && (event.ctrlKey || event.metaKey)) event.currentTarget.form?.requestSubmit();
            }}
            placeholder={projectName ? "A page for my band with tour dates and a mailing list…" : "Type a question…"}
            className="block w-full resize-none rounded-md bg-transparent px-2 py-1.5 text-lg leading-7 placeholder:text-muted"
          />
          <div className="mt-2 flex flex-wrap items-center justify-between gap-3 border-t border-border pt-3">
            <p className="text-sm text-muted-foreground">
              {projectName ? "You choose the model and mode before anything is sent." : "Chat only answers. Finish the setup below to let Forge build."}
            </p>
            <Button type="submit" size="lg" disabled={!text.trim()}>
              Continue in Studio <ArrowRight aria-hidden className="h-4 w-4" />
            </Button>
          </div>
        </form>

        {projectName ? (
          <>
            <ul aria-label="Things to make" className="mt-6 grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-6">
              {MAKE.map(([label, request]) => (
                <li key={label}>
                  <button
                    type="button"
                    onClick={() => fill(request)}
                    className="sheet flex w-full cursor-pointer flex-col items-center gap-2 rounded-md px-2 py-3 text-sm font-medium transition-transform hover:-translate-y-1 hover:rotate-[-0.8deg]"
                  >
                    <svg aria-hidden viewBox="0 0 80 56" className="h-12 w-auto text-foreground">{IDEA_ART[label]}</svg>
                    {label}
                  </button>
                </li>
              ))}
            </ul>
            <ul aria-label="With the code already here" className="mt-4 flex flex-wrap gap-2">
              {EXISTING.map(([label, request]) => (
                <li key={label}>
                  <button type="button" onClick={() => fill(request)} className={chip}>{label}</button>
                </li>
              ))}
              <li>
                <button type="button" onClick={() => open(AUDIT_INTENT)} className={chip}>
                  <ShieldCheck aria-hidden className="h-3.5 w-3.5" /> Audit my uncommitted changes
                </button>
              </li>
            </ul>
          </>
        ) : (
          <ul aria-label="Example questions" className="mt-5 flex flex-wrap gap-2">
            {CHAT_IDEAS.map(([label, request]) => (
              <li key={label}>
                <button type="button" onClick={() => fill(request)} className={chip}>{label}</button>
              </li>
            ))}
          </ul>
        )}
        <FreeLeft className="mt-5 text-sm text-on-mat lg:hidden" />
      </div>
    </section>
  );
}

/** The last few conversations; hidden when there are none. */
export function RecentTasks() {
  const router = useRouter();
  const [recent, setRecent] = useState<Conversation[]>([]);

  useEffect(() => {
    api.getConversations().then((list) => setRecent(list.slice(0, 6)), () => setRecent([]));
  }, []);
  if (!recent.length) return null;

  return (
    <section aria-labelledby="recent-tasks" className="space-y-3">
      <h2 id="recent-tasks" className="text-xl font-bold">Pick up where you left off</h2>
      <ul className="grid gap-x-8 sm:grid-cols-2">
        {recent.map((task) => (
          <li key={task.id} className="border-b border-border">
            <button
              type="button"
              onClick={() => {
                useUIStore.getState().setStudioIntent({ conversationId: task.id });
                router.push("/agent-studio");
              }}
              className="flex w-full cursor-pointer items-center gap-3 py-3 text-left text-[15px] hover:text-primary"
            >
              <History aria-hidden className="h-4 w-4 shrink-0 text-muted" />
              <span className="min-w-0 flex-1 truncate">{task.title || "Untitled task"}</span>
              <ArrowRight aria-hidden className="h-4 w-4 shrink-0 text-muted" />
            </button>
          </li>
        ))}
      </ul>
    </section>
  );
}
