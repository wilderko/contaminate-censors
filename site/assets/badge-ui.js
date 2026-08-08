// The badge generator's UI, one copy of the logic for every language.
//
// buildBadge comes from badge.js and the wording from copy.<lang>.js, both
// loaded as classic scripts above this one. No import, because a file:// page
// cannot fetch a module.

const input = document.getElementById("badge-input");
const output = document.getElementById("badge-output");
const copy = document.getElementById("badge-copy");
const form = document.getElementById("badge-form");

const BADGE_TEXT = (window.NOT_ME && window.NOT_ME.badge) || {};
// The label the button goes back to after "Copied" is the label the page was
// built with, read off the button itself rather than restated in the strings.
const COPY_LABEL = copy.textContent;

function render() {
  const badge = buildBadge(input.value);
  if (badge !== null) {
    output.textContent = badge;
    return;
  }
  output.textContent = input.value.trim() === "" ? BADGE_TEXT.prompt : BADGE_TEXT.invalid;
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
        copy.textContent = BADGE_TEXT.copied;
        setTimeout(() => {
          copy.textContent = COPY_LABEL;
        }, 1500);
      },
      () => {
        copy.textContent = BADGE_TEXT.select;
      }
    );
  } else {
    copy.textContent = BADGE_TEXT.select;
  }
}

form.addEventListener("submit", (event) => event.preventDefault());
input.addEventListener("input", render);
copy.addEventListener("click", copyBadge);
render();
