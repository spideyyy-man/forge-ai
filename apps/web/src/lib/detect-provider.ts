// Guess the provider from a key's published prefix. Order matters: "sk-" is the catch-all.
const PREFIXES: [string, string][] = [
  ["sk-ant-", "ANTHROPIC"],
  ["sk-or-", "OPENROUTER"],
  ["sk-proj-", "OPENAI"],
  ["gsk_", "GROQ"],
  ["AIza", "GOOGLE"],
  ["nvapi-", "NVIDIA"],
  ["csk-", "CEREBRAS"],
  ["ghp_", "GITHUB"],
  ["github_pat_", "GITHUB"],
];

/** Returns a ProviderType, or null when the prefix is missing or shared (plain "sk-" is used by several). */
export function detectProvider(key: string): string | null {
  const k = key.trim();
  return PREFIXES.find(([prefix]) => k.startsWith(prefix) && k.length > prefix.length + 8)?.[1] ?? null;
}
