import { redirect } from "next/navigation";

// Workstream settings are edited on each project's page. The editor that lived here saved a
// legacy `full_stack` key that the API ignores once a project has canonical settings.
export default function FullStackPage() {
  redirect("/projects");
}
