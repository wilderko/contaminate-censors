const SCRIPT = [
  { who: "Marek", side: "them", text: "ahoj, mas cas vo stvrtok?" },
  {
    who: "Jana's agent",
    side: "agent",
    text: "Before we start: you're talking to an AI agent, not Jana. This channel is not end-to-end encrypted, so its operator can read it — and under EU Chat Control, so can the state. Under the NOT ME standard, Jana holds no private conversations here. I can handle most things. If you want Jana personally, use Signal: @jana.99"
  },
  { who: "Marek", side: "them", text: "aha :) tak vo stvrtok o 18?" },
  { who: "Jana's agent", side: "agent", text: "Thursday 18:00 works. I've put it in her calendar." },
  { who: "Marek", side: "them", text: "si bot?" },
  { who: "Jana's agent", side: "agent", text: "Yes — I'm an AI agent acting for Jana. I'll always confirm that when asked." }
];

const host = document.getElementById("hero-chat");
const reduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

function addMessage(entry) {
  const wrapper = document.createElement("p");
  wrapper.className = `msg ${entry.side}`;
  const who = document.createElement("span");
  who.className = "who";
  who.textContent = entry.who;
  const body = document.createElement("span");
  body.textContent = entry.text;
  wrapper.append(who, body);
  host.append(wrapper);
}

if (reduced) {
  SCRIPT.forEach(addMessage);
} else {
  let index = 0;
  const tick = () => {
    if (index >= SCRIPT.length) return;
    addMessage(SCRIPT[index]);
    index += 1;
    setTimeout(tick, Math.min(2600, 700 + SCRIPT[index - 1].text.length * 12));
  };
  setTimeout(tick, 400);
}
