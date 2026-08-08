import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync, readdirSync } from "node:fs";
import { fileURLToPath } from "node:url";
import vm from "node:vm";

// The four scripts a page loads, in the order it loads them. They are classic
// scripts sharing one global scope, so this test runs them the way the browser
// does — one context, one after another. Two of them declaring the same
// top-level const would be a SyntaxError in the browser and nowhere else: the
// page would go blank and every Python test would still pass.
const SITE = new URL("../site/", import.meta.url);

const LOCALES = readdirSync(fileURLToPath(new URL("copy/", SITE)))
  .filter((name) => name.endsWith(".json"))
  .map((name) => name.replace(/\.json$/, ""));

function read(path) {
  return readFileSync(fileURLToPath(new URL(path, SITE)), "utf8");
}

// Just enough DOM for the two scripts that touch one. Deliberately dumb: if a
// script starts needing more than this, that is worth noticing.
function element(id) {
  return {
    id,
    className: "",
    textContent: "",
    value: "",
    children: [],
    listeners: {},
    classList: { names: new Set(), add(n) { this.names.add(n); }, remove(n) { this.names.delete(n); } },
    append(...nodes) { this.children.push(...nodes); },
    addEventListener(name, handler) { this.listeners[name] = handler; }
  };
}

function loadPage(locale) {
  const nodes = new Map();
  const document = {
    getElementById(id) {
      if (!nodes.has(id)) nodes.set(id, element(id));
      return nodes.get(id);
    },
    createElement() {
      return element(null);
    }
  };
  const window = {
    // Reduced motion: hero-chat.js renders the end state immediately, so the
    // whole conversation is on the page without waiting for its timers.
    matchMedia: () => ({ matches: true })
  };
  const context = vm.createContext({ window, document, navigator: {}, setTimeout });
  context.globalThis = context;
  for (const script of [
    `assets/copy.${locale}.js`,
    "assets/hero-chat.js",
    "assets/badge.js",
    "assets/badge-ui.js"
  ]) {
    vm.runInContext(read(script), context, { filename: script });
  }
  return { nodes, window, context };
}

test("the site publishes the locales this test expects to find", () => {
  assert.ok(LOCALES.length >= 8, `only found ${LOCALES}`);
});

for (const locale of LOCALES) {
  test(`${locale}: the four page scripts run together in one global scope`, () => {
    const { nodes } = loadPage(locale);
    assert.ok(nodes.has("hero-chat"), "the hero chat was never touched");
  });

  test(`${locale}: the conversation reaches the page`, () => {
    const { nodes, window } = loadPage(locale);
    const host = nodes.get("hero-chat");
    const expected = window.NOT_ME.chat;
    assert.ok(expected.length >= 4, "the demo is too short to make its point");
    assert.equal(host.children.length, expected.length);
    host.children.forEach((message, index) => {
      assert.equal(message.className, `msg ${expected[index].side}`);
      const [who, said] = message.children;
      assert.equal(who.textContent, expected[index].who);
      assert.equal(said.textContent, expected[index].text);
    });
  });

  test(`${locale}: the badge generator prompts in this locale's own words`, () => {
    const { nodes, window } = loadPage(locale);
    assert.equal(nodes.get("badge-output").textContent, window.NOT_ME.badge.prompt);
  });

  test(`${locale}: a handle produces this locale's own badge`, () => {
    const { nodes, window } = loadPage(locale);
    const input = nodes.get("badge-input");
    input.value = "@jana.99";
    input.listeners.input();
    // The badge used to be one English string hard-coded in badge.js, so every
    // language generated "Non-E2EE = AI" under a translated page. It is copy
    // now, and this is the assertion that badge.js read the locale's copy
    // rather than falling back to the English it still carries.
    const expected = window.NOT_ME.badge.template.replace("{handle}", "jana.99");
    assert.equal(nodes.get("badge-output").textContent, expected);
    assert.match(expected, /^🤖 .+ = .+\. Signal ?: @jana\.99$/);
  });

  test(`${locale}: the badge is in this locale's own words`, () => {
    const { window } = loadPage(locale);
    const template = window.NOT_ME.badge.template;
    if (locale === "en") {
      assert.equal(template, "🤖 Not encrypted = not me. Signal: @{handle}");
    } else {
      assert.notEqual(
        template,
        "🤖 Not encrypted = not me. Signal: @{handle}",
        "this locale is still generating the English badge"
      );
    }
  });

  test(`${locale}: a handle the standard rejects is refused in this locale's own words`, () => {
    const { nodes, window } = loadPage(locale);
    const input = nodes.get("badge-input");
    input.value = "not a handle!";
    input.listeners.input();
    assert.equal(nodes.get("badge-output").textContent, window.NOT_ME.badge.invalid);
  });
}
