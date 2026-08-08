// The hero conversation, one copy of the logic for every language.
//
// The messages are not here: copy.<lang>.js sets window.NOT_ME.chat and is
// loaded first, so a new language is a new strings file rather than a new fork
// of this one. The human's lines come from site/copy/<lang>.json, the agent's
// from standard/disclosure.json, and tools/build_site.py joins them.
//
// A classic script, deliberately: a module script is fetched with CORS
// semantics and a file:// document has an opaque origin, so the browser would
// block it and the box would render empty.

const HERO_SCRIPT = (window.NOT_ME && window.NOT_ME.chat) || [];

const host = document.getElementById("hero-chat");
const reduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

function addMessage(entry) {
  const wrapper = document.createElement("p");
  wrapper.className = `msg ${entry.side}`;
  const who = document.createElement("span");
  who.className = "who";
  who.textContent = entry.who;
  const body = document.createElement("span");
  body.className = "said";
  body.textContent = entry.text;
  wrapper.append(who, body);
  host.append(wrapper);
}

if (reduced) {
  // End state, immediately: every message present.
  HERO_SCRIPT.forEach(addMessage);
} else {
  let index = 0;
  const tick = () => {
    if (index >= HERO_SCRIPT.length) return;
    addMessage(HERO_SCRIPT[index]);
    index += 1;
    setTimeout(tick, Math.min(2600, 700 + HERO_SCRIPT[index - 1].text.length * 12));
  };
  setTimeout(tick, 400);
}
