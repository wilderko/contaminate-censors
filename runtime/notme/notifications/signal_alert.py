"""Outbound-only urgent Signal alert notifier for the account owner.

SECURITY INVARIANT (never-tier-zero):
This module NEVER receives Signal messages and NEVER replies to third parties.
Every send is strictly hard-bound to `config.notifications.signal.operator_recipient`.
Handles signal-cli account-lock contention cleanly via bounded retry backoff
(compatible with an existing signal-cli installation or daemon).
"""

from __future__ import annotations

import logging
import re
import subprocess
import time

from ..config import NotMeConfig
from ..models import InboundMessage, TriageResult

log = logging.getLogger(__name__)
_TRANSIENT_RE = re.compile(r"\[5\d\d\]|due to IO exception")


class SignalAlertNotifier:
    """Sends urgent escalation alerts strictly to the configured operator Signal recipient."""

    def __init__(self, config: NotMeConfig) -> None:
        self.config = config
        self.sig_cfg = config.notifications.signal

    def send_operator_text(self, message: str) -> bool:
        """Send a plain text alert strictly to `operator_recipient`."""
        if not self.sig_cfg.enabled:
            log.info("SignalAlertNotifier disabled; skipping alert")
            return False
        if not self.sig_cfg.bot_account or not self.sig_cfg.operator_recipient:
            log.warning("SignalAlertNotifier missing bot_account or operator_recipient")
            return False

        recipient = self.sig_cfg.operator_recipient.strip()
        base_cmd = [
            self.sig_cfg.cli_bin,
            "-a",
            self.sig_cfg.bot_account.strip(),
            "--output=json",
            "send",
            "-m",
            message,
        ]
        if recipient.startswith("+") or re.match(
            r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$",
            recipient,
            re.I,
        ):
            base_cmd.extend(["--", recipient])
        else:
            base_cmd.extend(["-u", recipient])

        if self.sig_cfg.run_as_user:
            cmd = ["sudo", "-n", "-u", self.sig_cfg.run_as_user, "--"] + base_cmd
        else:
            cmd = base_cmd

        for attempt in range(6):
            try:
                proc = subprocess.run(
                    cmd,
                    capture_output=True,
                    text=True,
                    timeout=self.sig_cfg.timeout_seconds,
                )
            except subprocess.TimeoutExpired:
                log.warning("signal-cli timed out (attempt %d/6)", attempt + 1)
                continue
            except OSError as exc:
                log.error("signal-cli execution failed: %s", exc)
                return False

            if proc.returncode == 0:
                log.info("Urgent Signal alert delivered to operator")
                return True

            stderr = proc.stderr or ""
            if ("in use by another instance" in stderr or _TRANSIENT_RE.search(stderr)) and attempt < 5:
                wait = 2 + attempt * 2
                log.warning("signal-cli busy/transient (attempt %d/6), retrying in %ds", attempt + 1, wait)
                time.sleep(wait)
                continue

            log.error("signal-cli failed (exit %d): %s", proc.returncode, stderr[:400])
            return False
        return False

    def send_urgent_alert(self, *, item_id: int, msg: InboundMessage, triage: TriageResult) -> bool:
        review_url = self.config.notifications.email.review_url.rstrip("/")
        item_link = f"{review_url}/#item-{item_id}"
        snippet = (msg.text or "").replace("\n", " ")[:320]
        body = (
            f"🚨 NOT ME URGENT ({triage.category.value})\n"
            f"Kanál: {msg.account_name or msg.account_id} ({msg.platform} / {msg.kind.value})\n"
            f"Od: {msg.author_name or msg.author_handle or msg.author_id}\n"
            f"Dôvod: {triage.urgent_reason or triage.rationale}\n\n"
            f"Správa: \"{snippet}\"\n\n"
            f"Otvoriť v review UI: {item_link}"
        )
        return self.send_operator_text(body)

    def send_llm_failover_alert(
        self,
        failed_provider: str,
        active_provider: str,
        reason: str,
        _kind: str = "credit_or_rate",
    ) -> bool:
        body = (
            "⚡ NOT ME LLM Failover (quota / credit)\n"
            f"Primárny model zlyhal: {failed_provider}\n"
            f"Prepnuté na failover: {active_provider}\n"
            f"Detail: {reason[:220]}\n\n"
            "Agent pokračuje ďalej bez výpadku a po obnovení kreditov sa automaticky vráti na primárny model."
        )
        return self.send_operator_text(body)
