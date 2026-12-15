"""Loader for the machine-readable NOT ME standard (`standard/*.json`).

Keeps `standard/tiers.json`, `standard/guardrails.json`, and
`standard/disclosure.json` as the single source of truth for v0.2.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

_PLACEHOLDER_RE = re.compile(r"<[A-Z0-9_]+>")

# Normalized aliases that ALWAYS map to Tier 0 (Sacred — structurally forbidden)
TIER_0_EXTRA_ALIASES = frozenset(
    {
        "signal",
        "signal-cli",
        "signal_dm",
        "simplex",
        "simplex-chat",
        "threema",
        "threema-work",
    }
)


class TierZeroForbiddenError(RuntimeError):
    """Raised whenever code attempts to run an automated reply agent on Tier 0."""


class NotMeStandard:
    """Reads and renders normative NOT ME standard definitions."""

    def __init__(self, standard_dir: Path | str | None = None) -> None:
        if standard_dir is None:
            # Default: <repo_root>/standard relative to runtime/notme/standard.py
            standard_dir = Path(__file__).resolve().parents[2] / "standard"
        self.standard_dir = Path(standard_dir).resolve()
        self.tiers_data: dict[str, Any] = self._load_json("tiers.json")
        self.guardrails_data: dict[str, Any] = self._load_json("guardrails.json")
        self.disclosure_data: dict[str, Any] = self._load_json("disclosure.json")

        self.tier0_names: frozenset[str] = self._extract_tier_names(0) | TIER_0_EXTRA_ALIASES
        self.tier1_names: frozenset[str] = self._extract_tier_names(1)
        self.tier2_names: frozenset[str] = self._extract_tier_names(2)
        self.supported_locales: frozenset[str] = frozenset(
            self.disclosure_data.get("locales", {}).keys()
        )

    def _load_json(self, filename: str) -> dict[str, Any]:
        path = self.standard_dir / filename
        if not path.is_file():
            raise FileNotFoundError(f"NOT ME standard file missing: {path}")
        return json.loads(path.read_text(encoding="utf-8"))

    def _extract_tier_names(self, tier_id: int) -> frozenset[str]:
        names: set[str] = set()
        for tier in self.tiers_data.get("tiers", []):
            if tier.get("id") == tier_id:
                for ch in tier.get("channels", []):
                    norm = self.normalize_platform(ch)
                    names.add(norm)
                    # Also include base token before parentheses/spaces
                    base = norm.split(" ")[0].split("(")[0].strip()
                    if base:
                        names.add(base)
        return frozenset(names)

    @staticmethod
    def normalize_platform(platform: str) -> str:
        return re.sub(r"\s+", " ", (platform or "").strip().lower())

    def assert_not_tier_zero(self, platform: str) -> None:
        """Structurally block Tier 0 messengers from ever acting as reply channels."""
        norm = self.normalize_platform(platform)
        if not norm:
            raise TierZeroForbiddenError("Empty platform identifier is forbidden")
        # Check exact match or prefix/word match against Tier 0 channels
        tokens = set(re.split(r"[\s_\-/:.]+", norm))
        if norm in self.tier0_names or bool(tokens & self.tier0_names):
            raise TierZeroForbiddenError(
                f"Tier 0 channel '{platform}' is sacred and structurally forbidden "
                "from automated NOT ME agent operation (guardrail: never-tier-zero)."
            )

    def resolve_locale(self, lang: str | None, fallback: str = "en") -> str:
        code = (lang or "").strip().lower().split("-")[0].split("_")[0]
        if code in self.supported_locales:
            return code
        fb = (fallback or "en").strip().lower()
        return fb if fb in self.supported_locales else "en"

    def localized_notme_url(self, locale: str | None, fallback: str = "en") -> str:
        """Return localized https://notme.chat/#<locale> URL (e.g. #sk, #en, #es, #cs)."""
        loc = self.resolve_locale(locale, fallback=fallback)
        return f"https://notme.chat/#{loc}"

    def linkify_notme_mentions(self, text: str, locale: str | None, fallback: str = "en") -> str:
        """Replace plain 'NOT ME' / 'NOT.ME' references with localized https://notme.chat/#<locale>."""
        if not text:
            return text
        url = self.localized_notme_url(locale, fallback=fallback)
        return re.sub(r"\bNOT[\s.]ME\b", url, text)

    def render_disclosure(
        self,
        key: str,
        locale: str,
        name: str,
        signal_handle: str,
        name_forms: dict[str, dict[str, str]] | None = None,
        fallback_locale: str = "en",
    ) -> str:
        """Render a normative disclosure string with properly inflected name forms and localized notme.chat URL."""
        loc = self.resolve_locale(locale, fallback=fallback_locale)
        strings = self.disclosure_data.get("strings", {})
        if key not in strings:
            raise KeyError(f"Unknown disclosure string key: {key}")
        template = strings[key].get(loc) or strings[key]["en"]

        forms = (name_forms or {}).get(loc, {})
        replacements = {
            "<NAME>": forms.get("NAME", name),
            "<SIGNAL>": signal_handle,
        }
        for case_key, val in forms.items():
            replacements[f"<{case_key}>"] = val

        rendered = template
        for token, val in replacements.items():
            rendered = rendered.replace(token, val)

        # Fallback any remaining inflected <NAME_*> tokens to plain name so raw
        # placeholders NEVER leak to users even for unconfigured locales.
        rendered = re.sub(r"<NAME_[A-Z]+>", name, rendered)
        if _PLACEHOLDER_RE.search(rendered):
            raise ValueError(f"Unresolved placeholder in disclosure '{key}' ({loc}): {rendered}")
        return self.linkify_notme_mentions(rendered, loc, fallback=fallback_locale)

    def guardrail_ids(self) -> list[str]:
        return [g["id"] for g in self.guardrails_data.get("guardrails", [])]
