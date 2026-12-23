import React from "react";

/** One header for every page: title, one plain sentence, actions on the right. */
export function PageHeader({ title, description, actions }: { title: string; description: React.ReactNode; actions?: React.ReactNode }) {
  return (
    <header className="flex flex-col gap-4 border-b border-border pb-4 sm:flex-row sm:items-end sm:justify-between">
      <div className="min-w-0">
        <h1 className="break-words text-2xl font-semibold text-white">{title}</h1>
        <p className="mt-1 max-w-prose text-sm text-muted-foreground">{description}</p>
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
    </header>
  );
}

// Links that look like buttons, so we never nest a <button> inside an <a>.
const link = "inline-flex h-8 items-center justify-center gap-1.5 rounded-md px-2.5 text-xs font-medium transition-colors";
export const primaryLink = `${link} bg-ember font-semibold text-on-ember hover:bg-ember-hot`;
export const secondaryLink = `${link} border border-border-strong bg-surface-elevated text-slate-200 hover:bg-border`;
