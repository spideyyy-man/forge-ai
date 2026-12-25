export const REASONS: Record<string, string> = {
  rate_limited: "hit its rate limit",
  daily_limit: "has no free requests left for now",
  authentication: "rejected the key",
  insufficient_credits: "is out of credits",
  timeout: "timed out",
  upstream_unavailable: "is unavailable",
  transport_unavailable: "could not be reached",
  model_or_endpoint_not_found: "does not offer that model",
};

export const describeFailure = (provider: string, reason?: string | null) =>
  `${provider} ${(reason && REASONS[reason]) || "failed"}`;
