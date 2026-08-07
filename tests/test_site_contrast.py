"""Contrast is computed from the stylesheet, not asserted by hand.

The palette is deliberately close to the apparatus it is quoting — EU reflex
blue and a machine magenta — and magenta on a pale ground is exactly the pairing
that looks fine and measures badly. #E5006D reaches only 3.86:1 on the light
paper, so it is allowed to fill chips and draw rules but never to carry small
text; --flag-ink is the darkened form that does. Reading the tokens back out of
style.css keeps that distinction from being undone by a later colour tweak.
"""
import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parents[1]
CSS = (ROOT / "site" / "assets" / "style.css").read_text(encoding="utf-8")

TOKEN = re.compile(r"--([a-z-]+):\s*(#[0-9A-Fa-f]{6})\s*;")

BODY_TEXT_MIN = 4.5  # WCAG 2.1 AA, text below 18.66px bold / 24px
UI_MIN = 3.0  # AA for non-text UI: borders, chip fills, focus rings


def channel(value):
    value = value / 255
    return value / 12.92 if value <= 0.04045 else ((value + 0.055) / 1.055) ** 2.4


def luminance(hex_colour):
    digits = hex_colour.lstrip("#")
    red, green, blue = (int(digits[i : i + 2], 16) for i in (0, 2, 4))
    return 0.2126 * channel(red) + 0.7152 * channel(green) + 0.0722 * channel(blue)


def ratio(foreground, background):
    high, low = sorted((luminance(foreground), luminance(background)), reverse=True)
    return (high + 0.05) / (low + 0.05)


def scope(marker):
    """The token declarations of one :root block, as {name: hex}."""
    after = CSS.split(marker, 1)[1]
    block = after.split(":root {", 1)[1].split("}", 1)[0]
    return dict(TOKEN.findall(block))


THEMES = {
    "light": scope("/* NOT ME"),
    "dark": scope("prefers-color-scheme: dark"),
}

# Every pairing the pages actually put small text on, foreground over background.
TEXT_PAIRS = [
    ("ink", "paper"),
    ("ink", "paper-raised"),
    ("ink-soft", "paper"),
    ("ink-soft", "paper-raised"),
    ("eu", "paper"),
    ("eu", "paper-raised"),
    ("flag-ink", "paper"),
    ("flag-ink", "paper-raised"),
    ("on-flag", "flag"),
    ("paper-raised", "eu"),
]

UI_PAIRS = [("flag", "paper"), ("eu", "paper")]


def test_every_theme_defines_every_token_the_pages_use():
    for name, tokens in THEMES.items():
        for foreground, background in TEXT_PAIRS + UI_PAIRS:
            assert foreground in tokens, f"{name} theme has no --{foreground}"
            assert background in tokens, f"{name} theme has no --{background}"


def test_body_text_clears_four_and_a_half_to_one_in_both_themes():
    for name, tokens in THEMES.items():
        for foreground, background in TEXT_PAIRS:
            measured = ratio(tokens[foreground], tokens[background])
            assert measured >= BODY_TEXT_MIN, (
                f"{name}: --{foreground} on --{background} is {measured:.2f}:1"
            )


def test_flagged_rules_and_focus_rings_clear_three_to_one():
    for name, tokens in THEMES.items():
        for foreground, background in UI_PAIRS:
            measured = ratio(tokens[foreground], tokens[background])
            assert measured >= UI_MIN, (
                f"{name}: --{foreground} on --{background} is {measured:.2f}:1"
            )


def test_the_raw_flag_colour_is_never_used_for_small_text():
    """--flag fails body-text contrast on the light paper, which is why
    --flag-ink exists. This is the assertion that makes the two tokens worth
    having: if --flag ever passed on its own, someone would use it for text."""
    light = THEMES["light"]
    assert ratio(light["flag"], light["paper"]) < BODY_TEXT_MIN
    for rule in re.findall(r"[^{}]+\{[^{}]*\}", CSS):
        selector, body = rule.split("{", 1)
        if "color:" not in body or "--flag-ink" in body:
            continue
        for declaration in body.split(";"):
            declaration = declaration.strip()
            if declaration.startswith("color:"):
                assert "var(--flag)" not in declaration, (
                    f"{selector.strip()} sets text to --flag; use --flag-ink"
                )


def test_no_webfont_is_loaded():
    assert "@font-face" not in CSS
    assert "@import" not in CSS
