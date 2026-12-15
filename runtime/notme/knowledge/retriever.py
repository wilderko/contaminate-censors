"""Domain-aware FTS5 knowledge retriever."""

from __future__ import annotations

from datetime import date, datetime, timezone
import re
from typing import Sequence

from ..config import KnowledgeSourceConfig
from ..db import NotMeDB
from ..models import KnowledgeChunk

_WORD_RE = re.compile(r"[0-9A-Za-zÀ-ž]{3,}")

_STOPWORDS = frozenset(
    {
        "the", "and", "for", "with", "that", "this", "from", "have", "what", "when", "where",
        "how", "can", "you", "your", "are", "was", "were", "will", "would", "about", "there",
        "ako", "ale", "alebo", "ani", "aby", "pre", "pri", "pro", "nad", "pod", "medzi",
        "ktorý", "ktorá", "ktoré", "ktory", "ktora", "ktore", "som", "sme", "ste", "nie",
        "tak", "tiež", "ešte", "este", "vám", "vam", "nám", "nam", "dobrý", "dobry", "ahoj",
        "prosím", "prosim", "ďakujem", "dakujem", "vďaka", "vdaka", "chcel", "chcem", "môžem",
        "jak", "jsem", "jsou", "proč", "proc", "taky", "ještě", "jeste", "děkuji", "dekuji",
    }
)


def build_fts_query(text: str, max_terms: int = 10) -> str:
    """Convert arbitrary untrusted social text into a safe FTS5 OR query."""
    tokens: list[str] = []
    seen: set[str] = set()
    for match in _WORD_RE.findall(text or ""):
        low = match.lower()
        if low in _STOPWORDS or low in seen:
            continue
        seen.add(low)
        # Double-quote each token so FTS5 operators (AND/OR/NOT/NEAR/:) are harmless literals
        tokens.append(f'"{low}"')
        if len(tokens) >= max_terms:
            break
    return " OR ".join(tokens)


def infer_domain_tags(
    text: str,
    account_group: str = "",
    knowledge_sources: Sequence[KnowledgeSourceConfig] = (),
) -> list[str]:
    """Infer preferred KB domain tags strictly from configured sources and account group."""
    tags: list[str] = []
    seen: set[str] = set()

    def _add(tag: str) -> None:
        t = (tag or "").strip()
        if t and t not in seen:
            seen.add(t)
            tags.append(t)

    query_tokens = {m.lower() for m in _WORD_RE.findall(text or "") if m.lower() not in _STOPWORDS}
    group_norm = (account_group or "").strip().lower()

    for src in knowledge_sources:
        tag = (src.domain_tag or "").strip()
        if not tag:
            continue
        if group_norm and (tag.lower() == group_norm or src.id.lower() == group_norm):
            _add(tag)
            continue
        topic_tokens = {
            m.lower()
            for topic in (src.priority_topics or [])
            for m in _WORD_RE.findall(topic or "")
            if m.lower() not in _STOPWORDS
        }
        if topic_tokens and (query_tokens & topic_tokens):
            _add(tag)

    # Also treat an explicit non-default account_group as a candidate domain_tag
    if group_norm and group_norm not in ("personal", "custom", "*"):
        _add(group_norm)

    return tags


def _rerank_by_recency(candidates: list[KnowledgeChunk], *, today: date) -> list[KnowledgeChunk]:
    """Combine normalized FTS5 BM25 relevance with a bounded recency boost.

    Recent docs (e.g. latest newsletters / updated guides) outrank older articles on the
    same topic, while genuinely irrelevant recent docs cannot beat strong older matches.
    """
    if len(candidates) <= 1:
        return list(candidates)

    best_abs = max((abs(float(c.score or 0.0)) for c in candidates), default=0.0)

    def _key(chunk: KnowledgeChunk) -> tuple[float, str]:
        pub = (chunk.published_at or "").strip()[:10]
        recency = 0.0
        if len(pub) == 10:
            try:
                age_days = max(0, (today - date.fromisoformat(pub)).days)
                if age_days <= 90:
                    recency = 0.35
                elif age_days <= 365:
                    recency = 0.20
                elif age_days <= 730:
                    recency = 0.08
            except ValueError:
                pass
        score = float(chunk.score or 0.0)
        norm_rel = (abs(score) / best_abs) if (best_abs > 1e-9 and score < 0) else 0.5
        inv_date = "".join(
            chr(ord("9") - ord(c) + ord("0")) if c.isdigit() else c
            for c in (pub or "0000-00-00")
        )
        return (-(norm_rel + recency), inv_date)

    return sorted(candidates, key=_key)


class KnowledgeRetriever:
    def __init__(
        self,
        db: NotMeDB,
        knowledge_sources: Sequence[KnowledgeSourceConfig] = (),
    ) -> None:
        self.db = db
        self.knowledge_sources = list(knowledge_sources)

    def retrieve(
        self,
        query_text: str,
        *,
        account_group: str = "",
        limit: int = 4,
    ) -> list[KnowledgeChunk]:
        fts_query = build_fts_query(query_text)
        if not fts_query:
            return []

        today = datetime.now(timezone.utc).date()
        fetch_limit = max(limit * 3, 12)
        preferred_tags = infer_domain_tags(
            query_text,
            account_group=account_group,
            knowledge_sources=self.knowledge_sources,
        )
        chunks: list[KnowledgeChunk] = []
        seen_urls: set[str] = set()

        if preferred_tags:
            candidates = _rerank_by_recency(
                self.db.search_kb(fts_query, domain_tags=preferred_tags, limit=fetch_limit),
                today=today,
            )
            for chunk in candidates:
                if chunk.url not in seen_urls:
                    seen_urls.add(chunk.url)
                    chunks.append(chunk)
                if len(chunks) >= limit:
                    break

        if len(chunks) < limit:
            candidates = _rerank_by_recency(
                self.db.search_kb(fts_query, domain_tags=None, limit=fetch_limit),
                today=today,
            )
            for chunk in candidates:
                if chunk.url not in seen_urls:
                    seen_urls.add(chunk.url)
                    chunks.append(chunk)
                if len(chunks) >= limit:
                    break

        return chunks
