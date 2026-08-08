// A classic script, deliberately: module scripts are fetched with CORS
// semantics and a file:// document has an opaque origin, so a browser blocks
// both the module and its nested imports when the page is opened from disk.
// README invites people to check the source, which means the source has to run.
// Loaded before badge-ui.js, which reads buildBadge off the global scope.

// The badge is the one line an adopter copies into their bio, so it is
// translated like everything else they read: each locale's wording is in its
// copy file and arrives here on window.NOT_ME, assigned by copy.<lang>.js,
// which every page loads before this script. The English wording below is the
// fallback for a page opened without one — and the value this file states when
// it is read on its own, which is how tests-js/badge.test.js evaluates it.
const DEFAULT_BADGE_TEMPLATE = "🤖 Not encrypted = not me. Signal: @{handle}";

const BADGE_TEMPLATE =
  (typeof window !== "undefined" &&
    window.NOT_ME &&
    window.NOT_ME.badge &&
    window.NOT_ME.badge.template) ||
  DEFAULT_BADGE_TEMPLATE;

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
