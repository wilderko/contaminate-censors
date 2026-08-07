const SCRIPT = [
  { who: "Marek", side: "them", text: "ahoj, mas cas vo stvrtok?" },
  {
    who: "Janin agent",
    side: "agent",
    text: "Než začneme: píšeš s AI agentom, nie s Janou. Tento kanál nie je end-to-end šifrovaný, takže ho vie čítať prevádzkovateľ — a v režime Chat Control aj štát. Podľa štandardu NOT ME tu Jana nevedie súkromné rozhovory. Väčšinu vecí vybavím ja. Ak chceš priamo Janu, napíš na Signal: @jana.99"
  },
  { who: "Marek", side: "them", text: "aha :) tak vo stvrtok o 18?" },
  { who: "Janin agent", side: "agent", text: "Štvrtok o 18:00 sedí. Zapísal som jej to do kalendára." },
  { who: "Marek", side: "them", text: "si bot?" },
  { who: "Janin agent", side: "agent", text: "Áno, som AI agent, ktorý zastupuje Janu. Vždy to na požiadanie potvrdím." }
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
