"use client";

import React, { useCallback, useEffect, useRef, useState } from "react";
import { Download, Loader2, Monitor, MousePointerClick, RotateCw, Smartphone, Wrench, X } from "lucide-react";
import { api } from "@/lib/api";
import { buildPreview, describePick, resolveInProject, type PreviewPage } from "@/lib/preview";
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
  docked,
  changes,
  onClose,
  onAsk,
}: {
  workspaceId: string;
  rootPath: string;
  startAt?: string;
  /** Beside the conversation on wide screens; a full window over it on small ones. */
  docked: boolean;
  /** Goes up as the agent changes files, so the page follows along. */
  changes: number;
  onClose: () => void;
  /** Puts a request in the message box. Nothing is sent. */
  onAsk: (request: string) => void;
}) {
  const [page, setPage] = useState<PreviewPage | null>(null);
  const [loading, setLoading] = useState(true);
  const [failure, setFailure] = useState<string | null>(null);
  const [pageError, setPageError] = useState<string | null>(null);
  const [phone, setPhone] = useState(false);
  const [picking, setPicking] = useState(false);
  const [version, setVersion] = useState(0);
  const frame = useRef<HTMLIFrameElement>(null);
  const request = useRef(0);
  const shown = useRef<PreviewPage | null>(null);

  const load = useCallback(
    async (path?: string, quiet = false) => {
      const mine = ++request.current;
      setLoading(true);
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
        setFailure(null);
        // A change elsewhere in the project should not restart the page someone is trying out.
        if (quiet && next?.html === shown.current?.html) return;
        shown.current = next;
        setPageError(null);
        setPicking(false);
        setPage(next);
        setVersion((n) => n + 1);
      } catch (err: unknown) {
        if (mine === request.current && !quiet) setFailure(err instanceof Error ? err.message : "Could not read the project files.");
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
    if (!changes) return;
    const soon = setTimeout(() => void load(shown.current?.path, true), 600);
    return () => clearTimeout(soon);
  }, [changes, load]);

  useEffect(() => {
    frame.current?.contentWindow?.postMessage({ forgePick: picking }, "*");
  }, [picking]);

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
      // Only while the user is pointing, so a page cannot write into the message box on its own.
      if (message?.pick && picking && page) {
        setPicking(false);
        onAsk(`In ${page.path}, change ${describePick(message.pick)}: `);
      }
    };
    window.addEventListener("message", onMessage);
    return () => window.removeEventListener("message", onMessage);
  }, [page, load, picking, onAsk]);

  const save = () => {
    if (!page) return;
    const url = URL.createObjectURL(new Blob([page.file], { type: "text/html" }));
    const link = document.createElement("a");
    link.href = url;
    link.download = page.path.split("/").pop() ?? "page.html";
    link.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  };

  const ready = page && !page.needsBuild && !failure;
  const toggle = (active: boolean) =>
    `inline-flex h-8 cursor-pointer items-center gap-1.5 rounded px-2.5 text-xs font-medium ${
      active ? "bg-primary text-on-primary" : "text-muted-foreground hover:text-foreground"
    }`;

  const body = (
    <div className="flex h-full min-w-0 flex-col">
      <div className="flex flex-wrap items-center gap-2 border-b border-border bg-surface px-4 py-2.5">
        <h2 id="preview-title" className="min-w-0 flex-1 basis-20 truncate text-base font-bold">
          Preview{page ? <span className="ml-2 font-sans text-sm font-normal text-muted-foreground">{page.path}</span> : null}
        </h2>
        {ready && (
          <Button type="button" size="sm" variant={picking ? "primary" : "outline"} aria-pressed={picking} onClick={() => setPicking((on) => !on)}>
            <MousePointerClick aria-hidden className="h-3.5 w-3.5" /> Point and change
          </Button>
        )}
        <div role="group" aria-label="Screen size" className="inline-flex rounded-md border border-border p-0.5">
          <button type="button" title="Full width" aria-pressed={!phone} onClick={() => setPhone(false)} className={toggle(!phone)}>
            <Monitor aria-hidden className="h-3.5 w-3.5" /> <span className="max-2xl:sr-only">Full</span>
          </button>
          <button type="button" title="Phone width" aria-pressed={phone} onClick={() => setPhone(true)} className={toggle(phone)}>
            <Smartphone aria-hidden className="h-3.5 w-3.5" /> <span className="max-2xl:sr-only">Phone</span>
          </button>
        </div>
        <Button type="button" size="sm" variant="ghost" disabled={loading} onClick={() => void load(page?.path ?? startAt)} aria-label="Reload" title="Reload">
          <RotateCw aria-hidden className={`h-4 w-4 ${loading ? "animate-spin motion-reduce:animate-none" : ""}`} />
        </Button>
        {ready && (
          <Button type="button" size="sm" variant="ghost" onClick={save} aria-label="Download this page" title="Download this page as one file">
            <Download aria-hidden className="h-4 w-4" />
          </Button>
        )}
        <Button type="button" size="sm" variant="ghost" onClick={onClose} aria-label="Close preview" title="Close preview">
          <X aria-hidden className="h-4 w-4" />
        </Button>
      </div>

      {picking && (
        <p role="status" className="bg-ember px-4 py-2 text-sm font-medium text-on-ember">
          Click the part of the page you want to change.
        </p>
      )}
      {pageError && (
        <div role="alert" className="flex flex-wrap items-center justify-between gap-2 border-b border-danger/40 bg-danger/10 px-4 py-2 text-sm text-danger">
          <span className="min-w-0 break-words">The page reported an error: {pageError}</span>
          <Button type="button" size="sm" variant="outline" onClick={() => onAsk(`The page shows this error in the preview:\n${pageError}\nFind the cause and fix it.`)}>
            <Wrench aria-hidden className="h-3.5 w-3.5" /> Ask the agent to fix it
          </Button>
        </div>
      )}

      <div className="mat flex min-h-0 flex-1 justify-center">
        {loading && !page ? (
          <p role="status" className="flex items-center gap-2 self-center text-sm">
            <Loader2 aria-hidden className="h-4 w-4 animate-spin motion-reduce:animate-none" /> Reading your page…
          </p>
        ) : !ready ? (
          <div role={failure ? "alert" : "status"} className="sheet taped m-6 max-w-md space-y-2 self-center rounded-lg p-6">
            <p className="font-display text-xl font-bold">
              {failure ? "The preview could not load" : page ? "This project needs a build first" : "No web page here yet"}
            </p>
            <p className="text-sm leading-6 text-muted-foreground">
              {failure ??
                (page
                  ? "Its pages are source code that has to be built. Ask the agent to run the project's build, then reload. Or run its dev server yourself and open that address."
                  : "This shows index.html from your project. Ask the agent to build a page and it appears here once you approve it.")}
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

      {ready && (
        <p className="border-t border-border bg-surface px-4 py-2 text-xs text-muted-foreground">
          Runs sealed off from Forge and the internet; saved data clears on reload.
          {page.skipped.length > 0 && ` Not shown here: ${page.skipped.slice(0, 4).join(", ")}${page.skipped.length > 4 ? ` and ${page.skipped.length - 4} more` : ""}.`}
        </p>
      )}
    </div>
  );

  if (docked) {
    return (
      <aside aria-labelledby="preview-title" className="h-full w-1/2 shrink-0 border-l border-border bg-surface">
        {body}
      </aside>
    );
  }
  return (
    <dialog
      ref={showAsModal}
      aria-labelledby="preview-title"
      onCancel={(event) => {
        event.preventDefault();
        onClose();
      }}
      className="m-auto h-[96dvh] max-h-none w-[calc(100%-1rem)] max-w-none overflow-hidden rounded-lg bg-surface p-0 text-foreground backdrop:bg-[#06281f]/60"
    >
      {body}
    </dialog>
  );
}
