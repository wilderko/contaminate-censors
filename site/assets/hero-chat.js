// English demo conversation. Both sides are in English: the human types the way
// people actually type on a phone, the agent quotes standard/disclosure.json
// word for word. hero-chat.sk.js is the Slovak counterpart and the two must not
// share message text.
const SCRIPT = [
  { who: "Marek", side: "them", text: "hey, u free thursday?" },
  {
    who: "Jana's agent",
    side: "agent",
    text: "Before we start: you're talking to an AI agent, not Jana. This channel is not end-to-end encrypted, so its operator can read it — and under EU Chat Control, so can the state. Under the NOT ME standard, Jana holds no private conversations here. I can handle most things. If you want Jana personally, use Signal: @jana.99"
  },
  { who: "Marek", side: "them", text: "ah ok :) thursday 6ish?" },
  { who: "Jana's agent", side: "agent", text: "Thursday 18:00 works. I've put it in her calendar." },
  { who: "Marek", side: "them", text: "r u a bot?" },
  { who: "Jana's agent", side: "agent", text: "Yes — I'm an AI agent acting for Jana. I'll always confirm that when asked." }
];

const host = document.getElementById("hero-chat");
// The scan gutter beside the hero holds its verdict back until the conversation
// has finished arriving, so the machine is seen to conclude rather than to have
// concluded before it read anything.
const verdict = document.getElementById("scan-verdict-hero");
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

function settle() {
  if (verdict) verdict.classList.remove("is-pending");
}

if (reduced) {
  // End state, immediately: every message present, verdict already filed.
  SCRIPT.forEach(addMessage);
} else {
  // The verdict is written into the HTML so it survives with scripting off;
  // withholding it is the enhancement, not the default.
  if (verdict) verdict.classList.add("is-pending");
  let index = 0;
  const tick = () => {
    if (index >= SCRIPT.length) {
      setTimeout(settle, 900);
      return;
    }
    addMessage(SCRIPT[index]);
    index += 1;
    setTimeout(tick, Math.min(2600, 700 + SCRIPT[index - 1].text.length * 12));
  };
  setTimeout(tick, 400);
}
