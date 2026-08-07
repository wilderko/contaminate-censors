// Slovenská ukážka rozhovoru. Obe strany po slovensky: človek píše tak, ako sa
// naozaj píše na telefóne (bez diakritiky), agent cituje standard/disclosure.json
// doslova. hero-chat.js je anglický náprotivok a texty správ sa nesmú prekrývať.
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
// Výpis skenera vedľa ukážky zadrží svoj verdikt, kým rozhovor nedobehne, takže
// stroj vidno uzavrieť vec, nie ju mať uzavretú skôr, než čokoľvek prečítal.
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
  // Koncový stav hneď: všetky správy sú tam a verdikt je už vydaný.
  SCRIPT.forEach(addMessage);
} else {
  // Verdikt je zapísaný v HTML, aby prežil aj s vypnutými skriptami; zadržanie
  // je to vylepšenie, nie východiskový stav.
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
