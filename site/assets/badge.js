// A classic script, deliberately: module scripts are fetched with CORS
// semantics and a file:// document has an opaque origin, so a browser blocks
// both the module and its nested imports when the page is opened from disk.
// README invites people to check the source, which means the source has to run.
// Loaded before badge-ui.js, which reads buildBadge off the global scope.

const BADGE_TEMPLATE = "🤖 Non-E2EE = AI. Real me: Signal @{handle}";

const HANDLE = /^[A-Za-z0-9._-]{1,64}$/;

function normaliseHandle(raw) {
  if (typeof raw !== "string") return null;
  const handle = raw.trim().replace(/^@+/, "");
  return HANDLE.test(handle) ? handle : null;
}

function buildBadge(raw) {
  const handle = normaliseHandle(raw);
  // Safe as a plain string replacement only because HANDLE excludes "$": a
  // handle containing "$" would otherwise be read as a $-pattern by replace().
  return handle === null ? null : BADGE_TEMPLATE.replace("{handle}", handle);
}
