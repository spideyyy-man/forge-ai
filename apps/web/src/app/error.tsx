"use client";

import { useEffect } from "react";
import { PageHeader } from "@/components/layout/page-header";
import { Button } from "@/components/ui/button";

export default function ErrorPage({ error, retry }: { error: Error & { digest?: string }; retry: () => void }) {
  useEffect(() => {
    console.error(error);
  }, [error]);

  return (
    <div role="alert" className="mx-auto w-full max-w-3xl space-y-6">
      <PageHeader title="This page hit an error" description="Try loading it again. If it keeps failing, reload the app and check that the API server is running." />
      {error.digest && <p className="font-mono text-xs text-muted-foreground">Reference: {error.digest}</p>}
      <Button size="sm" onClick={() => retry()}>Try again</Button>
    </div>
  );
}
