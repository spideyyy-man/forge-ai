"use client";

import React, { useCallback, useEffect, useRef, useState } from "react";
import { Loader2, Monitor, RotateCw, Smartphone, Wrench, X } from "lucide-react";
import { api } from "@/lib/api";
import { buildPreview, resolveInProject, type PreviewPage } from "@/lib/preview";
import { resolveChildPath } from "@/lib/project-defaults";
import { Button } from "@/components/ui/button";

const showAsModal = (dialog: HTMLDialogElement | null) => {
  if (!dialog) return;
  const opener = document.activeElement as HTMLElement | null;
  dialog.showModal();
  return () => {
    dialog.close();
    opener?.focus();
  };
};

/** Shows a web page from the project in a sealed frame. Mount it only while it is open. */
export function LivePreview({
  workspaceId,
  rootPath,
  startAt,
  onClose,
  onFix,
}: {
  workspaceId: string;
  rootPath: string;
  startAt?: string;
  onClose: () => void;
  onFix: (error: string) => void;
}) {
  const [page, setPage] = useState<PreviewPage | null>(null);
  const [loading, setLoading] = useState(true);
  const [failure, setFailure] = useState<string | null>(null);
  const [pageError, setPageError] = useState<string | null>(null);
  const [phone, setPhone] = useState(false);
  const [version, setVersion] = useState(0);
  const frame = useRef<HTMLIFrameElement>(null);
  const request = useRef(0);

  const load = useCallback(
    async (path?: string) => {
      const mine = ++request.current;
      setLoading(true);
      setFailure(null);
      setPageError(null);
      try {
        const next = await buildPreview(async (relative) => {
          try {
            const file = await api.readWorkspaceFile(workspaceId, resolveChildPath(rootPath, relative));
            return file.success ? file.content ?? "" : null;
          } catch (err: unknown) {
            // A protected file is left out of the page; losing the device still fails the preview.
            if ((err as { status?: number }).status === 403) return null;
            throw err;
          }
        }, path);
        if (mine !== request.current) return;
        setPage(next);
        setVersion((n) => n + 1);
      } catch (err: unknown) {
        if (mine === request.current) setFailure(err instanceof Error ? err.message : "Could not read the project files.");
      } finally {
        if (mine === request.current) setLoading(false);
      }
    },
    [workspaceId, rootPath]
  );

  useEffect(() => {
    void load(startAt);
  }, [load, startAt]);

  useEffect(() => {
    const onMessage = (event: MessageEvent) => {
      // The page is untrusted: accept only its own frame, and use what it says as plain text.
      if (!frame.current || event.source !== frame.current.contentWindow) return;
      const message = event.data?.forgePreview;
      if (typeof message?.error === "string") setPageError(message.error.slice(0, 500));
      if (typeof message?.open === "string" && page) {
        const target = resolveInProject(page.path, message.open);
        if (target && /\.html?$/i.test(target)) void load(target);
      }
    };
    window.addEventListener("message", onMessage);
    return () => window.removeEventListener("message", onMessage);
  }, [page, load]);

  const toggle = (active: boolean) =>
    `inline-flex h-8 cursor-pointer items-center gap-1.5 rounded-md px-2.5 text-xs font-medium focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ember/60 ${
      active ? "bg-surface-elevated text-white" : "text-slate-400 hover:text-white"
    }`;

  return (
    <dialog
      ref={showAsModal}
      aria-labelledby="preview-title"
      onCancel={(event) => {
        event.preventDefault();
        onClose();
      }}
      className="m-auto h-[92dvh] max-h-none w-[min(80rem,calc(100%-1rem))] max-w-none overflow-hidden rounded-xl border border-border-strong bg-surface p-0 text-foreground backdrop:bg-black/70"
    >
      <div className="flex h-full flex-col">
        <div className="flex flex-wrap items-center gap-2 border-b border-border px-4 py-2.5">
          <h2 id="preview-title" className="mr-auto min-w-0 truncate text-sm font-semibold text-white">
            Preview{page ? <span className="ml-2 font-mono text-xs font-normal text-muted-foreground">{page.path}</span> : null}
          </h2>
          <div role="group" aria-label="Screen size" className="inline-flex rounded-lg border border-border p-0.5">
            <button type="button" aria-pressed={!phone} onClick={() => setPhone(false)} className={toggle(!phone)}>
              <Monitor aria-hidden className="h-3.5 w-3.5" /> Full
            </button>
            <button type="button" aria-pressed={phone} onClick={() => setPhone(true)} className={toggle(phone)}>
              <Smartphone aria-hidden className="h-3.5 w-3.5" /> Phone
            </button>
          </div>
          <Button type="button" size="sm" variant="outline" disabled={loading} onClick={() => void load(page?.path ?? startAt)}>
            <RotateCw aria-hidden className="h-3.5 w-3.5" /> Reload
          </Button>
          <Button type="button" size="sm" variant="ghost" onClick={onClose} aria-label="Close preview">
            <X aria-hidden className="h-4 w-4" />
          </Button>
        </div>

        {pageError && (
          <div role="alert" className="flex flex-wrap items-center justify-between gap-2 border-b border-danger/40 bg-danger/10 px-4 py-2 text-xs text-rose-200">
            <span className="min-w-0 break-words">The page reported an error: {pageError}</span>
            <Button type="button" size="sm" variant="outline" onClick={() => onFix(pageError)}>
              <Wrench aria-hidden className="h-3.5 w-3.5" /> Ask the agent to fix it
            </Button>
          </div>
        )}

        <div className="flex min-h-0 flex-1 justify-center bg-background">
          {loading ? (
            <p role="status" className="flex items-center gap-2 self-center text-sm text-muted-foreground">
              <Loader2 aria-hidden className="h-4 w-4 animate-spin motion-reduce:animate-none" /> Reading your page…
            </p>
          ) : failure || !page || page.needsBuild ? (
            <div role={failure ? "alert" : "status"} className="max-w-md space-y-2 self-center p-6 text-center">
              <p className="text-base font-semibold text-white">
                {failure ? "The preview could not load" : page ? "This project needs a build first" : "No web page here yet"}
              </p>
              <p className="text-sm leading-6 text-muted-foreground">
                {failure ??
                  (page
                    ? "Its pages are source code that has to be built. Ask the agent to run the project's build, then reload. Or run its dev server yourself and open that address."
                    : "The preview shows index.html from your project. Ask the agent to build a page, approve the change, then reload.")}
              </p>
            </div>
          ) : (
            <iframe
              key={version}
              ref={frame}
              title={`Preview of ${page.path}`}
              sandbox="allow-scripts allow-forms allow-modals"
              srcDoc={page.html}
              className={`h-full border-0 bg-white ${phone ? "w-[390px] max-w-full" : "w-full"}`}
            />
          )}
        </div>

        {page && !page.needsBuild && !loading && (
          <p className="border-t border-border px-4 py-2 text-xs text-muted-foreground">
            Runs sealed off from Forge and the internet; saved data clears on reload.
            {page.skipped.length > 0 && ` Not shown here: ${page.skipped.slice(0, 4).join(", ")}${page.skipped.length > 4 ? ` and ${page.skipped.length - 4} more` : ""}.`}
          </p>
        )}
      </div>
    </dialog>
  );
}
