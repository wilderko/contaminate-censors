import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import vm from "node:vm";

// site/assets/badge.js is a classic script so that the pages work when opened
// from file:// — a module script would be blocked there. A classic script has
// nothing to import, so the test evaluates the real file and picks up the
// bindings it declares. That keeps one source of truth: the code under test is
// byte-for-byte the code the page runs, not a copy of it.
const SOURCE = readFileSync(
  fileURLToPath(new URL("../site/assets/badge.js", import.meta.url)),
  "utf8"
);
const { BADGE_TEMPLATE, buildBadge, normaliseHandle } = vm.runInNewContext(
  `${SOURCE}\n;({ BADGE_TEMPLATE, buildBadge, normaliseHandle });`
);

// The same file evaluated as a page evaluates it: after copy.<lang>.js has put
// that locale's strings on window. There is no window in the context above, so
// what the tests below exercise is the English fallback.
function withLocaleStrings(template) {
  const window = { NOT_ME: { badge: { template } } };
  return vm.runInNewContext(
    `${SOURCE}\n;({ BADGE_TEMPLATE, buildBadge });`,
    { window }
  );
}

test("the page's own script defines everything the badge UI uses", () => {
  assert.equal(typeof buildBadge, "function");
  assert.equal(typeof normaliseHandle, "function");
  assert.equal(typeof BADGE_TEMPLATE, "string");
});

test("template states the rule and points at Signal", () => {
  // "Non-E2EE" was jargon in the one line meant for everybody, and it was left
  // in English on all eight pages. The badge now compresses the standard's own
  // rule instead, which is what the manifesto opens and closes with.
  assert.match(BADGE_TEMPLATE, /Not encrypted = not me/);
  assert.doesNotMatch(BADGE_TEMPLATE, /E2EE/);
  assert.match(BADGE_TEMPLATE, /Signal/);
});

test("a locale's own badge wording overrides the English fallback", () => {
  const { BADGE_TEMPLATE: sk, buildBadge: build } = withLocaleStrings(
    "🤖 Nešifrované = nie som to ja. Signal: @{handle}"
  );
  assert.equal(sk, "🤖 Nešifrované = nie som to ja. Signal: @{handle}");
  assert.equal(build("jana.99"), "🤖 Nešifrované = nie som to ja. Signal: @jana.99");
});

test("a page with no strings of its own still builds a badge", () => {
  // window.NOT_ME is assigned by copy.<lang>.js. A page that failed to load it
  // should degrade to English rather than to "undefined".
  const { BADGE_TEMPLATE: fallback } = withLocaleStrings(undefined);
  assert.equal(fallback, BADGE_TEMPLATE);
});

test("strips leading at signs and surrounding space", () => {
  assert.equal(normaliseHandle("  @@alice "), "alice");
});

test("accepts dots, underscores, hyphens and digits", () => {
  assert.equal(normaliseHandle("al_ice.01-x"), "al_ice.01-x");
});

test("rejects empty input", () => {
  assert.equal(normaliseHandle("   "), null);
  assert.equal(buildBadge(""), null);
});

test("rejects markup so nothing can be injected downstream", () => {
  assert.equal(buildBadge("<script>alert(1)</script>"), null);
  assert.equal(buildBadge("alice<b>"), null);
});

test("rejects whitespace inside a handle", () => {
  assert.equal(buildBadge("alice smith"), null);
});

test("rejects absurdly long input", () => {
  assert.equal(buildBadge("a".repeat(65)), null);
});

test("accepts exactly 64 characters", () => {
  const handle = "a".repeat(64);
  assert.equal(normaliseHandle(handle), handle);
});

test("rejects unicode look-alikes and control characters", () => {
  // U+0430 CYRILLIC SMALL LETTER A standing in for ASCII "a" (homoglyph).
  assert.equal(buildBadge("\u0430lice"), null);
  // U+202E RIGHT-TO-LEFT OVERRIDE.
  assert.equal(buildBadge("\u202Ealice"), null);
  // U+200B ZERO WIDTH SPACE, embedded mid-string so trim() cannot mask it.
  assert.equal(buildBadge("al\u200Bice"), null);
  // U+1F916 ROBOT FACE emoji.
  assert.equal(buildBadge("alice\u{1F916}"), null);
});

test("rejects non-string input", () => {
  assert.equal(buildBadge(null), null);
  assert.equal(buildBadge(undefined), null);
  assert.equal(buildBadge({}), null);
});

test("builds the badge", () => {
  assert.equal(buildBadge("alice.01"), "🤖 Not encrypted = not me. Signal: @alice.01");
});
