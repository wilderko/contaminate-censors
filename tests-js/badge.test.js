import test from "node:test";
import assert from "node:assert/strict";
import { BADGE_TEMPLATE, buildBadge, normaliseHandle } from "../site/assets/badge.js";

test("template states the rule and points at Signal", () => {
  assert.match(BADGE_TEMPLATE, /Non-E2EE = AI/);
  assert.match(BADGE_TEMPLATE, /Signal/);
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
  assert.equal(buildBadge("alice.01"), "🤖 Non-E2EE = AI. Real me: Signal @alice.01");
});
