// buildBadge comes from badge.js, loaded as a classic script just above this
// one. No import, because a file:// page cannot fetch a module.

const input = document.getElementById("badge-input");
const output = document.getElementById("badge-output");
const copy = document.getElementById("badge-copy");
const form = document.getElementById("badge-form");

const PROMPT = "Enter your Signal handle above.";
const INVALID = "Letters, digits, dot, underscore and hyphen only.";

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
        copy.textContent = "Copied";
        setTimeout(() => {
          copy.textContent = "Copy";
        }, 1500);
      },
      () => {
        copy.textContent = "Select it";
      }
    );
  } else {
    copy.textContent = "Select it";
  }
}

form.addEventListener("submit", (event) => event.preventDefault());
input.addEventListener("input", render);
copy.addEventListener("click", copyBadge);
render();
