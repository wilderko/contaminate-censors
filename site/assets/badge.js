export const BADGE_TEMPLATE = "🤖 Non-E2EE = AI. Real me: Signal @{handle}";

const HANDLE = /^[A-Za-z0-9._-]{1,64}$/;

export function normaliseHandle(raw) {
  if (typeof raw !== "string") return null;
  const handle = raw.trim().replace(/^@+/, "");
  return HANDLE.test(handle) ? handle : null;
}

export function buildBadge(raw) {
  const handle = normaliseHandle(raw);
  // Safe as a plain string replacement only because HANDLE excludes "$": a
  // handle containing "$" would otherwise be read as a $-pattern by replace().
  return handle === null ? null : BADGE_TEMPLATE.replace("{handle}", handle);
}
