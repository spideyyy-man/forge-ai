import AgentStudioClient from "./agent-studio-client";

// AppShell intentionally gates this client page until session verification completes.
// Exclude only this auth-gated segment from instant-navigation validation.
export const instant = false;

export default function AgentStudioPage() {
  return <AgentStudioClient />;
}
