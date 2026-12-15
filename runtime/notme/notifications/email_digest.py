"""Daily HTML + plain-text email digest pointing to `/socials` review UI."""

from __future__ import annotations

import html
import logging
import os
import smtplib
from email.message import EmailMessage
from typing import Any

from ..config import NotMeConfig
from ..db import NotMeDB

log = logging.getLogger(__name__)


class EmailDigestNotifier:
    """Compiles and emails the daily summary of pending reviews, auto-replies, and blocks."""

    def __init__(self, config: NotMeConfig, db: NotMeDB) -> None:
        self.config = config
        self.db = db
        self.mail_cfg = config.notifications.email

    def render_digest(
        self,
        *,
        since_hours: int = 26,
        login_url: str | None = None,
    ) -> tuple[str, str, str, dict[str, int]]:
        """Build (subject, plain_text, html_body, counts) safely with full HTML escaping."""
        data = self.db.items_for_daily_digest(since_hours=since_hours)
        pending = data["pending"]
        auto_sent = data["auto_sent"]
        blocked = data["blocked"]
        mode = self.db.get_runtime_mode(self.config.runtime.mode).value
        review_url = login_url or self.mail_cfg.review_url

        counts = {
            "pending": len(pending),
            "auto_sent": len(auto_sent),
            "blocked": len(blocked),
        }
        subject = (
            f"{self.mail_cfg.subject_prefix} Denný prehľad ({mode.upper()}): "
            f"{counts['pending']} na reakciu · {counts['auto_sent']} auto-odpovedí · {counts['blocked']} blokovaných"
        )

        # Plain-text version
        lines = [
            f"NOT ME — Denný prehľad sociálnych sietí (režim: {mode.upper()})",
            f"Otvoriť review aplikáciu: {review_url}",
            "",
            f"• Vyžaduje tvoju reakciu / schválenie: {counts['pending']}",
            f"• Automaticky vybavené agentom (24h): {counts['auto_sent']}",
            f"• Zablokované / navrhnuté na blokovanie: {counts['blocked']}",
            "",
        ]
        if pending:
            lines.append("=== ČAKÁ NA TVOJU REAKCIU ===")
            for it in pending[:25]:
                who = it.get("author_name") or it.get("author_handle") or it.get("author_id")
                lines.append(
                    f"- [#{it['id']} | {it['status']} | {it['category']}] "
                    f"{it['account_name']} ({it['platform']}/{it['kind']}) od {who}: "
                    f"\"{(it['text'] or '')[:140]}\""
                )
        if blocked:
            lines.append("")
            lines.append("=== VULGÁRNE / NENÁVISTNÉ (BLOKOVANÉ) ===")
            for it in blocked[:15]:
                who = it.get("author_handle") or it.get("author_name") or it.get("author_id")
                lines.append(f"- {it['account_name']} ({it['platform']}): {who} — {it['rationale'][:120]}")
        plain_text = "\n".join(lines)

        # HTML version (every untrusted string strictly escaped with html.escape!)
        def esc(v: Any) -> str:
            return html.escape(str(v or ""), quote=True)

        pending_rows = ""
        for it in pending[:30]:
            who = it.get("author_name") or it.get("author_handle") or it.get("author_id")
            draft_preview = (it.get("draft_reply") or "")[:200]
            pending_rows += f"""
            <tr>
              <td style="padding:10px;border-bottom:1px solid #e5e7eb;vertical-align:top;">
                <strong>{esc(it['account_name'])}</strong><br>
                <span style="color:#6b7280;font-size:12px;">{esc(it['platform'])} · {esc(it['kind'])} · {esc(it['category'])}</span>
              </td>
              <td style="padding:10px;border-bottom:1px solid #e5e7eb;vertical-align:top;">
                <strong>{esc(who)}</strong>: {esc((it['text'] or '')[:220])}<br>
                <span style="color:#4b5563;font-size:12px;"><em>Dôvod: {esc((it['rationale'] or '')[:160])}</em></span>
                {f'<div style="margin-top:6px;padding:6px 8px;background:#f3f4f6;border-radius:4px;font-size:12px;"><strong>Návrh:</strong> {esc(draft_preview)}</div>' if draft_preview else ''}
              </td>
            </tr>
            """

        blocked_rows = ""
        for it in blocked[:15]:
            who = it.get("author_handle") or it.get("author_name") or it.get("author_id")
            blocked_rows += f"""
            <li><strong>{esc(who)}</strong> ({esc(it['account_name'])} / {esc(it['platform'])}) — {esc((it['rationale'] or '')[:140])}</li>
            """

        html_body = f"""<!doctype html>
<html lang="sk">
<body style="font-family:system-ui,-apple-system,sans-serif;color:#111827;background:#f9fafb;padding:24px;">
  <div style="max-width:740px;margin:0 auto;background:#ffffff;border:1px solid #e5e7eb;border-radius:10px;padding:24px;">
    <h2 style="margin-top:0;">NOT ME — Denný prehľad sociálnych sietí</h2>
    <p style="color:#4b5563;">Režim agenta: <strong>{esc(mode.upper())}</strong></p>
    <p>
      <a href="{esc(review_url)}" style="display:inline-block;padding:12px 20px;background:#111827;color:#ffffff;text-decoration:none;border-radius:6px;font-weight:600;">
        Otvoriť review aplikáciu (/socials) →
      </a>
    </p>
    <table style="width:100%;margin:16px 0;border-collapse:collapse;">
      <tr>
        <td style="padding:12px;background:#fef3c7;border-radius:6px;text-align:center;"><strong>{counts['pending']}</strong><br><span style="font-size:12px;">Na reakciu</span></td>
        <td style="width:12px;"></td>
        <td style="padding:12px;background:#dcfce7;border-radius:6px;text-align:center;"><strong>{counts['auto_sent']}</strong><br><span style="font-size:12px;">Auto-odpovede (24h)</span></td>
        <td style="width:12px;"></td>
        <td style="padding:12px;background:#fee2e2;border-radius:6px;text-align:center;"><strong>{counts['blocked']}</strong><br><span style="font-size:12px;">Blokovaní</span></td>
      </tr>
    </table>
    {'<h3>Čaká na tvoju reakciu</h3><table style="width:100%;border-collapse:collapse;">' + pending_rows + '</table>' if pending_rows else '<p style="color:#059669;">Žiadne položky nevyžadujú manuálnu reakciu.</p>'}
    {'<h3>Vulgárne / nenávistné účty</h3><ul>' + blocked_rows + '</ul>' if blocked_rows else ''}
    <hr style="border:none;border-top:1px solid #e5e7eb;margin:20px 0;">
    <p style="font-size:12px;color:#6b7280;">Odoslané lokálnym NOT ME v0.2 agentom (notme.chat). Všetky cudzie texty sú escapované.</p>
  </div>
</body>
</html>"""
        return subject, plain_text, html_body, counts

    def send_daily_digest(
        self,
        *,
        since_hours: int = 26,
        force: bool = False,
        login_url: str | None = None,
    ) -> dict[str, Any]:
        if not self.mail_cfg.enabled and not force:
            return {"sent": False, "reason": "email_disabled"}
        if not self.mail_cfg.to_address:
            return {"sent": False, "reason": "missing_to_address"}

        subject, plain_text, html_body, counts = self.render_digest(
            since_hours=since_hours,
            login_url=login_url,
        )
        msg = EmailMessage()
        msg["Subject"] = subject
        msg["From"] = self.mail_cfg.from_address
        msg["To"] = self.mail_cfg.to_address
        msg.set_content(plain_text)
        msg.add_alternative(html_body, subtype="html")

        smtp_host = os.environ.get("SMTP_HOST", "127.0.0.1").strip() or "127.0.0.1"
        smtp_port = int(os.environ.get("SMTP_PORT", "25") or "25")
        smtp_user = os.environ.get("SMTP_USERNAME", "").strip()
        smtp_pass = os.environ.get("SMTP_PASSWORD", "").strip()
        use_tls = os.environ.get("SMTP_USE_TLS", "false").lower() in ("1", "true", "yes")

        try:
            with smtplib.SMTP(smtp_host, smtp_port, timeout=20) as server:
                if use_tls:
                    server.starttls()
                if smtp_user and smtp_pass:
                    server.login(smtp_user, smtp_pass)
                server.send_message(msg)
            self.db.log_audit(
                "system",
                "daily_digest_sent",
                summary=f"Digest sent to {self.mail_cfg.to_address} ({counts})",
            )
            return {"sent": True, "counts": counts}
        except Exception as exc:
            log.error("Daily email digest failed: %s", exc)
            return {"sent": False, "error": str(exc), "counts": counts}
