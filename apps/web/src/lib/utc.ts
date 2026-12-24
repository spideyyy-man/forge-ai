// SQLite drops the UTC marker, and browsers read an unmarked time as local.
const NAIVE = /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(:\d{2}(\.\d+)?)?$/;

/** JSON.parse reviver: mark unmarked server timestamps (keys "at" and "*_at") as UTC. */
export function asUtc(key: string, value: unknown): unknown {
  return typeof value === "string" && (key === "at" || key.endsWith("_at")) && NAIVE.test(value)
    ? `${value}Z`
    : value;
}
