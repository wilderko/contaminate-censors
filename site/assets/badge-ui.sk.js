// buildBadge comes from badge.js, loaded as a classic script just above this
// one. No import, because a file:// page cannot fetch a module.

const input = document.getElementById("badge-input");
const output = document.getElementById("badge-output");
const copy = document.getElementById("badge-copy");
const form = document.getElementById("badge-form");

const PROMPT = "Zadaj svoj Signal handle vyššie.";
const INVALID = "Iba písmená, číslice, bodka, podčiarkovník a spojovník.";

function render() {
  const badge = buildBadge(input.value);
  if (badge !== null) {
    output.textContent = badge;
    return;
  }
  output.textContent = input.value.trim() === "" ? PROMPT : INVALID;
}

function copyBadge() {
  const badge = buildBadge(input.value);
  if (badge === null) {
    render();
    return;
  }
  if (navigator.clipboard && navigator.clipboard.writeText) {
    navigator.clipboard.writeText(badge).then(
      () => {
        copy.textContent = "Skopírované";
        setTimeout(() => {
          copy.textContent = "Kopírovať";
        }, 1500);
      },
      () => {
        copy.textContent = "Označ a skopíruj";
      }
    );
  } else {
    copy.textContent = "Označ a skopíruj";
  }
}

form.addEventListener("submit", (event) => event.preventDefault());
input.addEventListener("input", render);
copy.addEventListener("click", copyBadge);
render();
