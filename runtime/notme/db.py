"""SQLite (WAL) persistence layer for NOT ME v0.2 runtime.

Stores:
- Inbound messages & triage decisions (`items`)
- Per-thread disclosure tracking (`disclosures`)
- Learned owner preferences (`learning_rules`)
- Blocked users (`blocked_users`)
- Knowledge base documents + FTS5 full-text search index (`kb_docs`, `kb_docs_fts`)
- Rate-limit events (`rate_events`)
- Web UI sessions (`web_sessions`) & one-time magic links (`magic_links`)
- Persistent runtime state (shadow/live mode toggle, cursors, daily LLM counters)
- Immutable append-only audit log (`audit_log`)
"""

from __future__ import annotations

import json
import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterator

from .models import (
    InboundMessage,
    ItemStatus,
    KnowledgeChunk,
    LearningRule,
    RuntimeMode,
    TriageResult,
    utcnow,
    utcnow_iso,
)

SCHEMA_SQL = """
PRAGMA journal_mode = WAL;
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS kv_state (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    account_id TEXT NOT NULL,
    account_name TEXT NOT NULL DEFAULT '',
    account_group TEXT NOT NULL DEFAULT 'personal',
    platform TEXT NOT NULL,
    tier INTEGER NOT NULL,
    kind TEXT NOT NULL,
    external_id TEXT NOT NULL,
    thread_id TEXT NOT NULL,
    author_id TEXT NOT NULL,
    author_handle TEXT NOT NULL DEFAULT '',
    author_name TEXT NOT NULL DEFAULT '',
    text TEXT NOT NULL,
    parent_post_id TEXT NOT NULL DEFAULT '',
    parent_post_text TEXT NOT NULL DEFAULT '',
    parent_post_url TEXT NOT NULL DEFAULT '',
    permalink TEXT NOT NULL DEFAULT '',
    language TEXT NOT NULL DEFAULT 'sk',
    received_at TEXT NOT NULL,
    thread_history_json TEXT NOT NULL DEFAULT '[]',
    meta_json TEXT NOT NULL DEFAULT '{}',

    action TEXT NOT NULL,
    category TEXT NOT NULL,
    priority INTEGER NOT NULL DEFAULT 2,
    status TEXT NOT NULL,
    draft_reply TEXT NOT NULL DEFAULT '',
    sent_reply TEXT NOT NULL DEFAULT '',
    rationale TEXT NOT NULL DEFAULT '',
    kb_citations_json TEXT NOT NULL DEFAULT '[]',
    applied_rule_ids_json TEXT NOT NULL DEFAULT '[]',
    vulgar_abuse INTEGER NOT NULL DEFAULT 0,
    urgent_reason TEXT NOT NULL DEFAULT '',
    guardrail_notes_json TEXT NOT NULL DEFAULT '[]',
    llm_provider TEXT NOT NULL DEFAULT '',
    llm_model TEXT NOT NULL DEFAULT '',
    signal_notified INTEGER NOT NULL DEFAULT 0,
    digest_included INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,

    UNIQUE(account_id, external_id)
);

CREATE INDEX IF NOT EXISTS idx_items_status ON items(status, priority, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_items_account ON items(account_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_items_thread ON items(account_id, thread_id, created_at DESC);

CREATE TABLE IF NOT EXISTS disclosures (
    account_id TEXT NOT NULL,
    thread_id TEXT NOT NULL,
    locale TEXT NOT NULL,
    disclosed_at TEXT NOT NULL,
    PRIMARY KEY (account_id, thread_id)
);

CREATE TABLE IF NOT EXISTS learning_rules (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    scope_account TEXT NOT NULL DEFAULT '*',
    scope_topic TEXT NOT NULL DEFAULT '*',
    condition_summary TEXT NOT NULL,
    instruction TEXT NOT NULL,
    example_input TEXT NOT NULL DEFAULT '',
    example_output TEXT NOT NULL DEFAULT '',
    enabled INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS blocked_users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    account_id TEXT NOT NULL,
    platform TEXT NOT NULL,
    author_id TEXT NOT NULL,
    author_handle TEXT NOT NULL DEFAULT '',
    author_name TEXT NOT NULL DEFAULT '',
    reason TEXT NOT NULL,
    item_id INTEGER,
    executed INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    UNIQUE(account_id, author_id)
);

CREATE TABLE IF NOT EXISTS rate_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    account_id TEXT NOT NULL,
    thread_id TEXT NOT NULL DEFAULT '',
    event_type TEXT NOT NULL, -- 'reply' | 'block' | 'llm_call' | 'login_fail'
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_rate_events_lookup
    ON rate_events(account_id, event_type, created_at DESC);

CREATE TABLE IF NOT EXISTS kb_docs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    source_id TEXT NOT NULL,
    domain_tag TEXT NOT NULL,
    url TEXT NOT NULL UNIQUE,
    title TEXT NOT NULL,
    content TEXT NOT NULL,
    lang TEXT NOT NULL DEFAULT '',
    content_hash TEXT NOT NULL,
    published_at TEXT NOT NULL DEFAULT '',
    updated_at TEXT NOT NULL
);

CREATE VIRTUAL TABLE IF NOT EXISTS kb_docs_fts USING fts5(
    title,
    content,
    domain_tag,
    url UNINDEXED,
    content='kb_docs',
    content_rowid='id',
    tokenize='unicode61 remove_diacritics 2'
);

CREATE TRIGGER IF NOT EXISTS kb_docs_ai AFTER INSERT ON kb_docs BEGIN
    INSERT INTO kb_docs_fts(rowid, title, content, domain_tag, url)
    VALUES (new.id, new.title, new.content, new.domain_tag, new.url);
END;

CREATE TRIGGER IF NOT EXISTS kb_docs_ad AFTER DELETE ON kb_docs BEGIN
    INSERT INTO kb_docs_fts(kb_docs_fts, rowid, title, content, domain_tag, url)
    VALUES ('delete', old.id, old.title, old.content, old.domain_tag, old.url);
END;

CREATE TRIGGER IF NOT EXISTS kb_docs_au AFTER UPDATE ON kb_docs BEGIN
    INSERT INTO kb_docs_fts(kb_docs_fts, rowid, title, content, domain_tag, url)
    VALUES ('delete', old.id, old.title, old.content, old.domain_tag, old.url);
    INSERT INTO kb_docs_fts(rowid, title, content, domain_tag, url)
    VALUES (new.id, new.title, new.content, new.domain_tag, new.url);
END;

CREATE TABLE IF NOT EXISTS web_sessions (
    token_hash TEXT PRIMARY KEY,
    username TEXT NOT NULL,
    csrf_token TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS magic_links (
    token_hash TEXT PRIMARY KEY,
    username TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    used INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS webauthn_credentials (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT NOT NULL,
    credential_id TEXT NOT NULL UNIQUE,
    public_key_b64 TEXT NOT NULL,
    sign_count INTEGER NOT NULL DEFAULT 0,
    transports_json TEXT NOT NULL DEFAULT '[]',
    device_type TEXT NOT NULL DEFAULT '',
    backed_up INTEGER NOT NULL DEFAULT 0,
    label TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    last_used_at TEXT NOT NULL DEFAULT ''
);

CREATE INDEX IF NOT EXISTS idx_webauthn_creds_user ON webauthn_credentials(username);

CREATE TABLE IF NOT EXISTS webauthn_challenges (
    challenge_id TEXT PRIMARY KEY,
    challenge_b64 TEXT NOT NULL,
    kind TEXT NOT NULL,
    username TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    used INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS audit_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    actor TEXT NOT NULL, -- 'agent' | 'owner' | 'guardrail' | 'system'
    event_type TEXT NOT NULL,
    account_id TEXT NOT NULL DEFAULT '',
    item_id INTEGER,
    summary TEXT NOT NULL,
    details_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_audit_log_created ON audit_log(created_at DESC);
"""


class NotMeDB:
    """Thread-safe SQLite database wrapper."""

    def __init__(self, db_path: str | Path) -> None:
        self.db_path = Path(db_path)
        if str(db_path) != ":memory:":
            self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(
            str(db_path),
            check_same_thread=False,
            timeout=30.0,
        )
        self._conn.row_factory = sqlite3.Row
        with self._lock:
            self._conn.executescript(SCHEMA_SQL)
            self._ensure_schema_migrations()
            self._conn.commit()

    def _ensure_schema_migrations(self) -> None:
        """Apply idempotent additive schema upgrades for existing SQLite databases."""
        cols = {
            row["name"]
            for row in self._conn.execute("PRAGMA table_info(kb_docs)").fetchall()
        }
        if "published_at" not in cols:
            self._conn.execute("ALTER TABLE kb_docs ADD COLUMN published_at TEXT NOT NULL DEFAULT ''")

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    @contextmanager
    def tx(self) -> Iterator[sqlite3.Connection]:
        with self._lock:
            try:
                yield self._conn
                self._conn.commit()
            except Exception:
                self._conn.rollback()
                raise

    # ------------------------------------------------------------------
    # Key-value state & runtime mode
    # ------------------------------------------------------------------

    def get_state(self, key: str, default: str = "") -> str:
        with self._lock:
            row = self._conn.execute("SELECT value FROM kv_state WHERE key = ?", (key,)).fetchone()
            return row["value"] if row else default

    def set_state(self, key: str, value: str) -> None:
        with self.tx() as conn:
            conn.execute(
                """
                INSERT INTO kv_state(key, value, updated_at) VALUES (?, ?, ?)
                ON CONFLICT(key) DO UPDATE SET value=excluded.value, updated_at=excluded.updated_at
                """,
                (key, value, utcnow_iso()),
            )

    def get_runtime_mode(self, default_mode: RuntimeMode) -> RuntimeMode:
        raw = self.get_state("runtime_mode", "")
        if raw in (RuntimeMode.SHADOW.value, RuntimeMode.LIVE.value):
            return RuntimeMode(raw)
        return default_mode

    def set_runtime_mode(self, mode: RuntimeMode, actor: str = "owner") -> None:
        self.set_state("runtime_mode", mode.value)
        self.log_audit(actor, "mode_change", summary=f"Runtime mode switched to {mode.value}")

    def record_account_poll(
        self,
        account_id: str,
        *,
        ok: bool,
        error: str = "",
    ) -> dict[str, Any]:
        """Persist per-account poll telemetry in `kv_state` for dropout detection."""
        now = utcnow_iso()
        prev = self.get_account_poll_health(account_id) or {}
        if ok:
            state = {
                "account_id": account_id,
                "ok": True,
                "last_poll_at": now,
                "last_ok_at": now,
                "last_error": "",
                "last_error_at": prev.get("last_error_at", ""),
                "consecutive_errors": 0,
            }
        else:
            state = {
                "account_id": account_id,
                "ok": False,
                "last_poll_at": now,
                "last_ok_at": prev.get("last_ok_at", ""),
                "last_error": str(error or "poll failed")[:240],
                "last_error_at": now,
                "consecutive_errors": int(prev.get("consecutive_errors") or 0) + 1,
            }
        self.set_state(f"account_health:{account_id}", json.dumps(state, ensure_ascii=False))
        return state

    def get_account_poll_health(self, account_id: str) -> dict[str, Any] | None:
        raw = self.get_state(f"account_health:{account_id}", "")
        if not raw:
            return None
        try:
            data = json.loads(raw)
            return data if isinstance(data, dict) else None
        except Exception:
            return None

    # ------------------------------------------------------------------
    # Items (comments & DMs)
    # ------------------------------------------------------------------

    def item_exists(self, account_id: str, external_id: str) -> bool:
        with self._lock:
            row = self._conn.execute(
                "SELECT 1 FROM items WHERE account_id = ? AND external_id = ?",
                (account_id, external_id),
            ).fetchone()
            return row is not None

    def thread_has_message_text(self, account_id: str, thread_id: str, text: str) -> bool:
        """Return True if `text` already appears as an inbound item or sent reply in this thread."""
        target = " ".join((text or "").split()).strip()
        if not target or not thread_id:
            return False
        with self._lock:
            rows = self._conn.execute(
                "SELECT text, sent_reply FROM items WHERE account_id = ? AND thread_id = ? ORDER BY id DESC LIMIT 50",
                (account_id, thread_id),
            ).fetchall()
            for r in rows:
                if " ".join((r["text"] or "").split()).strip() == target:
                    return True
                if r["sent_reply"] and " ".join((r["sent_reply"] or "").split()).strip() == target:
                    return True
            return False

    def insert_item(
        self,
        msg: InboundMessage,
        triage: TriageResult,
        status: ItemStatus,
        sent_reply: str = "",
    ) -> int:
        now = utcnow_iso()
        with self.tx() as conn:
            cur = conn.execute(
                """
                INSERT INTO items (
                    account_id, account_name, account_group, platform, tier, kind,
                    external_id, thread_id, author_id, author_handle, author_name,
                    text, parent_post_id, parent_post_text, parent_post_url, permalink,
                    language, received_at, thread_history_json, meta_json,
                    action, category, priority, status, draft_reply, sent_reply,
                    rationale, kb_citations_json, applied_rule_ids_json,
                    vulgar_abuse, urgent_reason, guardrail_notes_json,
                    llm_provider, llm_model, created_at, updated_at
                ) VALUES (
                    ?, ?, ?, ?, ?, ?,
                    ?, ?, ?, ?, ?,
                    ?, ?, ?, ?, ?,
                    ?, ?, ?, ?,
                    ?, ?, ?, ?, ?, ?,
                    ?, ?, ?,
                    ?, ?, ?,
                    ?, ?, ?, ?
                )
                """,
                (
                    msg.account_id,
                    msg.account_name,
                    msg.account_group,
                    msg.platform,
                    int(msg.tier),
                    msg.kind.value,
                    msg.external_id,
                    msg.thread_id,
                    msg.author_id,
                    msg.author_handle,
                    msg.author_name,
                    msg.text,
                    msg.parent_post_id,
                    msg.parent_post_text,
                    msg.parent_post_url,
                    msg.permalink,
                    triage.language,
                    msg.timestamp,
                    json.dumps([t.model_dump() for t in msg.thread_history], ensure_ascii=False),
                    json.dumps(msg.meta, ensure_ascii=False),
                    triage.action.value,
                    triage.category.value,
                    triage.priority,
                    status.value,
                    triage.draft_reply,
                    sent_reply,
                    triage.rationale,
                    json.dumps(triage.kb_citations, ensure_ascii=False),
                    json.dumps(triage.applied_rule_ids),
                    1 if triage.vulgar_abuse else 0,
                    triage.urgent_reason,
                    json.dumps(triage.guardrail_notes, ensure_ascii=False),
                    triage.llm_provider,
                    triage.llm_model,
                    now,
                    now,
                ),
            )
            return int(cur.lastrowid)

    def get_item(self, item_id: int) -> dict[str, Any] | None:
        with self._lock:
            row = self._conn.execute("SELECT * FROM items WHERE id = ?", (item_id,)).fetchone()
            return self._deserialize_item(row) if row else None

    def list_items(
        self,
        *,
        statuses: list[str] | None = None,
        account_id: str | None = None,
        group: str | None = None,
        kind: str | None = None,
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        clauses: list[str] = []
        params: list[Any] = []
        if statuses:
            placeholders = ",".join("?" for _ in statuses)
            clauses.append(f"status IN ({placeholders})")
            params.extend(statuses)
        if account_id:
            clauses.append("account_id = ?")
            params.append(account_id)
        if group:
            clauses.append("account_group = ?")
            params.append(group)
        if kind:
            clauses.append("kind = ?")
            params.append(kind)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        sql = f"SELECT * FROM items {where} ORDER BY priority ASC, created_at DESC LIMIT ?"
        params.append(limit)
        with self._lock:
            rows = self._conn.execute(sql, params).fetchall()
            return [self._deserialize_item(r) for r in rows]

    def update_item(
        self,
        item_id: int,
        *,
        status: ItemStatus | None = None,
        draft_reply: str | None = None,
        sent_reply: str | None = None,
        rationale: str | None = None,
        signal_notified: bool | None = None,
        digest_included: bool | None = None,
    ) -> None:
        sets: list[str] = ["updated_at = ?"]
        params: list[Any] = [utcnow_iso()]
        if status is not None:
            sets.append("status = ?")
            params.append(status.value)
        if draft_reply is not None:
            sets.append("draft_reply = ?")
            params.append(draft_reply)
        if sent_reply is not None:
            sets.append("sent_reply = ?")
            params.append(sent_reply)
        if rationale is not None:
            sets.append("rationale = ?")
            params.append(rationale)
        if signal_notified is not None:
            sets.append("signal_notified = ?")
            params.append(1 if signal_notified else 0)
        if digest_included is not None:
            sets.append("digest_included = ?")
            params.append(1 if digest_included else 0)
        params.append(item_id)
        with self.tx() as conn:
            conn.execute(f"UPDATE items SET {', '.join(sets)} WHERE id = ?", params)

    def status_counts(self) -> dict[str, int]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT status, COUNT(*) AS cnt FROM items GROUP BY status"
            ).fetchall()
            return {r["status"]: r["cnt"] for r in rows}

    def items_for_daily_digest(self, since_hours: int = 26) -> dict[str, list[dict[str, Any]]]:
        cutoff = (utcnow() - timedelta(hours=since_hours)).isoformat()
        with self._lock:
            pending = self._conn.execute(
                """
                SELECT * FROM items
                WHERE status IN ('pending_review', 'shadow_auto_reply', 'shadow_block', 'urgent_open')
                ORDER BY priority ASC, created_at DESC LIMIT 200
                """
            ).fetchall()
            auto_sent = self._conn.execute(
                """
                SELECT * FROM items
                WHERE status = 'sent_auto' AND created_at >= ?
                ORDER BY created_at DESC LIMIT 100
                """,
                (cutoff,),
            ).fetchall()
            blocked = self._conn.execute(
                """
                SELECT * FROM items
                WHERE status IN ('blocked_auto', 'blocked_approved', 'shadow_block') AND created_at >= ?
                ORDER BY created_at DESC LIMIT 100
                """,
                (cutoff,),
            ).fetchall()
            return {
                "pending": [self._deserialize_item(r) for r in pending],
                "auto_sent": [self._deserialize_item(r) for r in auto_sent],
                "blocked": [self._deserialize_item(r) for r in blocked],
            }

    @staticmethod
    def _deserialize_item(row: sqlite3.Row) -> dict[str, Any]:
        d = dict(row)
        d["thread_history"] = json.loads(d.pop("thread_history_json", "[]") or "[]")
        d["meta"] = json.loads(d.pop("meta_json", "{}") or "{}")
        d["kb_citations"] = json.loads(d.pop("kb_citations_json", "[]") or "[]")
        d["applied_rule_ids"] = json.loads(d.pop("applied_rule_ids_json", "[]") or "[]")
        d["guardrail_notes"] = json.loads(d.pop("guardrail_notes_json", "[]") or "[]")
        d["vulgar_abuse"] = bool(d.get("vulgar_abuse"))
        d["signal_notified"] = bool(d.get("signal_notified"))
        d["digest_included"] = bool(d.get("digest_included"))
        return d

    # ------------------------------------------------------------------
    # Disclosure state
    # ------------------------------------------------------------------

    def is_thread_disclosed(self, account_id: str, thread_id: str) -> bool:
        with self._lock:
            row = self._conn.execute(
                "SELECT 1 FROM disclosures WHERE account_id = ? AND thread_id = ?",
                (account_id, thread_id),
            ).fetchone()
            return row is not None

    def mark_thread_disclosed(self, account_id: str, thread_id: str, locale: str) -> None:
        with self.tx() as conn:
            conn.execute(
                """
                INSERT OR IGNORE INTO disclosures(account_id, thread_id, locale, disclosed_at)
                VALUES (?, ?, ?, ?)
                """,
                (account_id, thread_id, locale, utcnow_iso()),
            )

    # ------------------------------------------------------------------
    # Learning rules
    # ------------------------------------------------------------------

    def add_learning_rule(self, rule: LearningRule) -> int:
        with self.tx() as conn:
            cur = conn.execute(
                """
                INSERT INTO learning_rules (
                    scope_account, scope_topic, condition_summary, instruction,
                    example_input, example_output, enabled, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    rule.scope_account,
                    rule.scope_topic,
                    rule.condition_summary,
                    rule.instruction,
                    rule.example_input,
                    rule.example_output,
                    1 if rule.enabled else 0,
                    rule.created_at,
                ),
            )
            return int(cur.lastrowid)

    def list_learning_rules(
        self,
        *,
        enabled_only: bool = True,
        account_id: str | None = None,
        account_group: str | None = None,
    ) -> list[LearningRule]:
        clauses: list[str] = []
        params: list[Any] = []
        if enabled_only:
            clauses.append("enabled = 1")
        if account_id or account_group:
            scopes = ["*"]
            if account_id:
                scopes.append(account_id)
            if account_group:
                scopes.append(account_group)
            placeholders = ",".join("?" for _ in scopes)
            clauses.append(f"scope_account IN ({placeholders})")
            params.extend(scopes)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        with self._lock:
            rows = self._conn.execute(
                f"SELECT * FROM learning_rules {where} ORDER BY id DESC",
                params,
            ).fetchall()
            return [
                LearningRule(
                    id=r["id"],
                    scope_account=r["scope_account"],
                    scope_topic=r["scope_topic"],
                    condition_summary=r["condition_summary"],
                    instruction=r["instruction"],
                    example_input=r["example_input"],
                    example_output=r["example_output"],
                    enabled=bool(r["enabled"]),
                    created_at=r["created_at"],
                )
                for r in rows
            ]

    def toggle_learning_rule(self, rule_id: int, enabled: bool) -> None:
        with self.tx() as conn:
            conn.execute(
                "UPDATE learning_rules SET enabled = ? WHERE id = ?",
                (1 if enabled else 0, rule_id),
            )

    def delete_learning_rule(self, rule_id: int) -> None:
        with self.tx() as conn:
            conn.execute("DELETE FROM learning_rules WHERE id = ?", (rule_id,))

    # ------------------------------------------------------------------
    # Blocked users
    # ------------------------------------------------------------------

    def record_blocked_user(
        self,
        *,
        account_id: str,
        platform: str,
        author_id: str,
        author_handle: str,
        author_name: str,
        reason: str,
        item_id: int | None = None,
        executed: bool = True,
    ) -> None:
        with self.tx() as conn:
            conn.execute(
                """
                INSERT INTO blocked_users (
                    account_id, platform, author_id, author_handle, author_name,
                    reason, item_id, executed, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(account_id, author_id) DO UPDATE SET
                    reason=excluded.reason,
                    executed=MAX(blocked_users.executed, excluded.executed)
                """,
                (
                    account_id,
                    platform,
                    author_id,
                    author_handle,
                    author_name,
                    reason,
                    item_id,
                    1 if executed else 0,
                    utcnow_iso(),
                ),
            )

    def is_user_blocked(self, account_id: str, author_id: str) -> bool:
        with self._lock:
            row = self._conn.execute(
                "SELECT 1 FROM blocked_users WHERE account_id = ? AND author_id = ? AND executed = 1",
                (account_id, author_id),
            ).fetchone()
            return row is not None

    # ------------------------------------------------------------------
    # Rate limits & anti-loop counters
    # ------------------------------------------------------------------

    def record_rate_event(self, account_id: str, event_type: str, thread_id: str = "") -> None:
        with self.tx() as conn:
            conn.execute(
                "INSERT INTO rate_events(account_id, thread_id, event_type, created_at) VALUES (?, ?, ?, ?)",
                (account_id, thread_id, event_type, utcnow_iso()),
            )

    def count_rate_events(
        self,
        account_id: str,
        event_type: str,
        *,
        window_seconds: int,
        thread_id: str | None = None,
    ) -> int:
        cutoff = (utcnow() - timedelta(seconds=window_seconds)).isoformat()
        with self._lock:
            if thread_id is not None:
                row = self._conn.execute(
                    """
                    SELECT COUNT(*) AS cnt FROM rate_events
                    WHERE account_id = ? AND event_type = ? AND thread_id = ? AND created_at >= ?
                    """,
                    (account_id, event_type, thread_id, cutoff),
                ).fetchone()
            else:
                row = self._conn.execute(
                    """
                    SELECT COUNT(*) AS cnt FROM rate_events
                    WHERE account_id = ? AND event_type = ? AND created_at >= ?
                    """,
                    (account_id, event_type, cutoff),
                ).fetchone()
            return int(row["cnt"]) if row else 0

    def count_llm_calls_today(self) -> int:
        today_prefix = utcnow().date().isoformat()
        with self._lock:
            row = self._conn.execute(
                """
                SELECT COUNT(*) AS cnt FROM rate_events
                WHERE event_type = 'llm_call' AND created_at LIKE ?
                """,
                (f"{today_prefix}%",),
            ).fetchone()
            return int(row["cnt"]) if row else 0

    # ------------------------------------------------------------------
    # Knowledge base (FTS5)
    # ------------------------------------------------------------------

    def upsert_kb_doc(
        self,
        *,
        source_id: str,
        domain_tag: str,
        url: str,
        title: str,
        content: str,
        lang: str,
        content_hash: str,
        published_at: str = "",
    ) -> bool:
        """Insert or update a KB document. Returns True if written/changed."""
        pub = (published_at or "").strip()[:32]
        with self._lock:
            existing = self._conn.execute(
                "SELECT id, content_hash, published_at FROM kb_docs WHERE url = ?",
                (url,),
            ).fetchone()
            if (
                existing
                and existing["content_hash"] == content_hash
                and (not pub or existing["published_at"] == pub)
            ):
                return False
        now = utcnow_iso()
        with self.tx() as conn:
            conn.execute(
                """
                INSERT INTO kb_docs(
                    source_id, domain_tag, url, title, content, lang,
                    content_hash, published_at, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(url) DO UPDATE SET
                    source_id=excluded.source_id,
                    domain_tag=excluded.domain_tag,
                    title=excluded.title,
                    content=excluded.content,
                    lang=excluded.lang,
                    content_hash=excluded.content_hash,
                    published_at=COALESCE(NULLIF(excluded.published_at, ''), kb_docs.published_at),
                    updated_at=excluded.updated_at
                """,
                (source_id, domain_tag, url, title, content, lang, content_hash, pub, now),
            )
        return True

    def search_kb(
        self,
        fts_query: str,
        *,
        domain_tags: list[str] | None = None,
        limit: int = 5,
    ) -> list[KnowledgeChunk]:
        if not fts_query.strip():
            return []
        clauses = ["kb_docs_fts MATCH ?"]
        params: list[Any] = [fts_query]
        if domain_tags:
            placeholders = ",".join("?" for _ in domain_tags)
            clauses.append(f"d.domain_tag IN ({placeholders})")
            params.extend(domain_tags)
        params.append(limit)
        sql = f"""
            SELECT d.id, d.source_id, d.domain_tag, d.title, d.url, d.published_at,
                   snippet(kb_docs_fts, 1, '', '', ' … ', 64) AS snip,
                   bm25(kb_docs_fts, 4.0, 1.0, 0.5) AS score
            FROM kb_docs_fts
            JOIN kb_docs d ON d.id = kb_docs_fts.rowid
            WHERE {' AND '.join(clauses)}
            ORDER BY score ASC
            LIMIT ?
        """
        with self._lock:
            try:
                rows = self._conn.execute(sql, params).fetchall()
            except sqlite3.OperationalError:
                return []
            return [
                KnowledgeChunk(
                    doc_id=r["id"],
                    source_id=r["source_id"],
                    domain_tag=r["domain_tag"],
                    title=r["title"],
                    url=r["url"],
                    snippet=r["snip"] or "",
                    score=float(r["score"] or 0.0),
                    published_at=r["published_at"] or "",
                )
                for r in rows
            ]

    def kb_stats(self) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT source_id, domain_tag, COUNT(*) AS doc_count,
                       MAX(published_at) AS newest_published,
                       MAX(updated_at) AS last_updated
                FROM kb_docs
                GROUP BY source_id, domain_tag
                ORDER BY source_id
                """
            ).fetchall()
            return [dict(r) for r in rows]

    # ------------------------------------------------------------------
    # Web auth sessions & magic links
    # ------------------------------------------------------------------

    def create_web_session(
        self, token_hash: str, username: str, csrf_token: str, ttl_hours: int
    ) -> None:
        now = utcnow()
        exp = (now + timedelta(hours=ttl_hours)).isoformat()
        with self.tx() as conn:
            conn.execute(
                """
                INSERT INTO web_sessions(token_hash, username, csrf_token, expires_at, created_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (token_hash, username, csrf_token, exp, now.isoformat()),
            )
            conn.execute("DELETE FROM web_sessions WHERE expires_at < ?", (now.isoformat(),))

    def get_web_session(self, token_hash: str) -> dict[str, Any] | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM web_sessions WHERE token_hash = ? AND expires_at >= ?",
                (token_hash, utcnow_iso()),
            ).fetchone()
            return dict(row) if row else None

    def delete_web_session(self, token_hash: str) -> None:
        with self.tx() as conn:
            conn.execute("DELETE FROM web_sessions WHERE token_hash = ?", (token_hash,))

    def create_magic_link(self, token_hash: str, username: str, ttl_minutes: int) -> None:
        now = utcnow()
        exp = (now + timedelta(minutes=ttl_minutes)).isoformat()
        with self.tx() as conn:
            conn.execute(
                """
                INSERT INTO magic_links(token_hash, username, expires_at, used, created_at)
                VALUES (?, ?, ?, 0, ?)
                """,
                (token_hash, username, exp, now.isoformat()),
            )

    def consume_magic_link(self, token_hash: str) -> str | None:
        now = utcnow_iso()
        with self.tx() as conn:
            row = conn.execute(
                """
                SELECT username FROM magic_links
                WHERE token_hash = ? AND used = 0 AND expires_at >= ?
                """,
                (token_hash, now),
            ).fetchone()
            if not row:
                return None
            conn.execute(
                "UPDATE magic_links SET used = 1 WHERE token_hash = ?",
                (token_hash,),
            )
            return str(row["username"])

    # ------------------------------------------------------------------
    # WebAuthn / Passkeys credentials & single-use challenges
    # ------------------------------------------------------------------

    def add_passkey(
        self,
        *,
        username: str,
        credential_id: str,
        public_key_b64: str,
        sign_count: int,
        transports: list[str] | None = None,
        device_type: str = "",
        backed_up: bool = False,
        label: str = "",
    ) -> int:
        now = utcnow_iso()
        with self.tx() as conn:
            cur = conn.execute(
                """
                INSERT INTO webauthn_credentials (
                    username, credential_id, public_key_b64, sign_count,
                    transports_json, device_type, backed_up, label, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    username,
                    credential_id,
                    public_key_b64,
                    int(sign_count),
                    json.dumps(transports or [], ensure_ascii=False),
                    device_type,
                    1 if backed_up else 0,
                    (label or "").strip()[:120],
                    now,
                ),
            )
            return int(cur.lastrowid)

    def list_passkeys(self, username: str) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM webauthn_credentials WHERE username = ? ORDER BY id DESC",
                (username,),
            ).fetchall()
            out = []
            for r in rows:
                d = dict(r)
                d["transports"] = json.loads(d.pop("transports_json", "[]") or "[]")
                d["backed_up"] = bool(d.get("backed_up"))
                out.append(d)
            return out

    def count_passkeys(self, username: str) -> int:
        with self._lock:
            row = self._conn.execute(
                "SELECT COUNT(*) AS cnt FROM webauthn_credentials WHERE username = ?",
                (username,),
            ).fetchone()
            return int(row["cnt"]) if row else 0

    def get_passkey_by_credential_id(self, credential_id: str) -> dict[str, Any] | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM webauthn_credentials WHERE credential_id = ?",
                (credential_id,),
            ).fetchone()
            if not row:
                return None
            d = dict(row)
            d["transports"] = json.loads(d.pop("transports_json", "[]") or "[]")
            d["backed_up"] = bool(d.get("backed_up"))
            return d

    def update_passkey_usage(
        self,
        credential_id: str,
        *,
        sign_count: int,
        backed_up: bool | None = None,
    ) -> None:
        now = utcnow_iso()
        with self.tx() as conn:
            if backed_up is not None:
                conn.execute(
                    """
                    UPDATE webauthn_credentials
                    SET sign_count = ?, backed_up = ?, last_used_at = ?
                    WHERE credential_id = ?
                    """,
                    (int(sign_count), 1 if backed_up else 0, now, credential_id),
                )
            else:
                conn.execute(
                    """
                    UPDATE webauthn_credentials
                    SET sign_count = ?, last_used_at = ?
                    WHERE credential_id = ?
                    """,
                    (int(sign_count), now, credential_id),
                )

    def delete_passkey(self, passkey_id: int, username: str) -> bool:
        with self.tx() as conn:
            cur = conn.execute(
                "DELETE FROM webauthn_credentials WHERE id = ? AND username = ?",
                (int(passkey_id), username),
            )
            return cur.rowcount > 0

    def create_webauthn_challenge(
        self,
        *,
        challenge_id: str,
        challenge_b64: str,
        kind: str,
        username: str,
        ttl_seconds: int = 300,
    ) -> None:
        now = utcnow()
        exp = (now + timedelta(seconds=ttl_seconds)).isoformat()
        with self.tx() as conn:
            conn.execute("DELETE FROM webauthn_challenges WHERE expires_at < ? OR used = 1", (now.isoformat(),))
            conn.execute(
                """
                INSERT INTO webauthn_challenges(challenge_id, challenge_b64, kind, username, expires_at, used, created_at)
                VALUES (?, ?, ?, ?, ?, 0, ?)
                """,
                (challenge_id, challenge_b64, kind, username, exp, now.isoformat()),
            )

    def consume_webauthn_challenge(
        self, challenge_id: str, *, expected_kind: str
    ) -> dict[str, Any] | None:
        now = utcnow_iso()
        with self.tx() as conn:
            row = conn.execute(
                """
                SELECT * FROM webauthn_challenges
                WHERE challenge_id = ? AND kind = ? AND used = 0 AND expires_at >= ?
                """,
                (challenge_id, expected_kind, now),
            ).fetchone()
            if not row:
                return None
            conn.execute(
                "UPDATE webauthn_challenges SET used = 1 WHERE challenge_id = ?",
                (challenge_id,),
            )
            return dict(row)

    # ------------------------------------------------------------------
    # Audit log
    # ------------------------------------------------------------------

    def log_audit(
        self,
        actor: str,
        event_type: str,
        *,
        account_id: str = "",
        item_id: int | None = None,
        summary: str = "",
        details: dict[str, Any] | None = None,
    ) -> None:
        with self.tx() as conn:
            conn.execute(
                """
                INSERT INTO audit_log(actor, event_type, account_id, item_id, summary, details_json, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    actor,
                    event_type,
                    account_id,
                    item_id,
                    summary,
                    json.dumps(details or {}, ensure_ascii=False),
                    utcnow_iso(),
                ),
            )

    def list_audit_log(self, limit: int = 150) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM audit_log ORDER BY id DESC LIMIT ?",
                (limit,),
            ).fetchall()
            out = []
            for r in rows:
                d = dict(r)
                d["details"] = json.loads(d.pop("details_json", "{}") or "{}")
                out.append(d)
            return out
