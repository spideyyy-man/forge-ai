import React, { Suspense } from "react";
import ProjectDetailsClient from "./project-details-client";

export const instant = false;

export default function ProjectDetailsPage() {
  return (
    <Suspense
      fallback={
        <div className="mx-auto w-full max-w-5xl py-16 text-center text-sm text-slate-400">
          Loading project details…
        </div>
      }
    >
      <ProjectDetailsClient />
    </Suspense>
  );
}
