"""Knowledge base indexer for WordPress sites, newsletters/archives, RSS feeds, sitemaps, web pages, and Markdown."""

from __future__ import annotations

import email.utils
import hashlib
import html
import ipaddress
import logging
import re
import socket
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urljoin, urlparse

import httpx

from ..config import KnowledgeSourceConfig
from ..db import NotMeDB

log = logging.getLogger(__name__)

_SCRIPT_STYLE_RE = re.compile(r"<(script|style|noscript)[^>]*>.*?</\1>", re.S | re.I)
_COMMENT_RE = re.compile(r"<!--.*?-->", re.S)
_TAG_RE = re.compile(r"<[^>]+>")
_WS_RE = re.compile(r"\s+")
_MAX_DOC_CHARS = 120_000

_ISO_DATE_RE = re.compile(r"(?<!\d)(20\d{2})-(\d{2})-(\d{2})(?!\d)")
_MONTH_YEAR_RE = re.compile(r"(?<!\d)(0?[1-9]|1[0-2])/(20\d{2})(?!\d)")
_META_DATE_RE = re.compile(
    r'(?:property|name)=["\'](?:article:published_time|article:modified_time|og:updated_time|date|pubdate)["\']'
    r'[^>]*content=["\']([^"\']+)["\']|'
    r'content=["\']([^"\']+)["\'][^>]*'
    r'(?:property|name)=["\'](?:article:published_time|article:modified_time|og:updated_time|date|pubdate)["\']|'
    r'"datePublished"\s*:\s*"([^"]+)"|'
    r'<time[^>]+datetime=["\']([^"\']+)["\']',
    re.I,
)


def strip_html(raw: str) -> str:
    text = _SCRIPT_STYLE_RE.sub(" ", raw or "")
    text = _COMMENT_RE.sub(" ", text)
    text = _TAG_RE.sub(" ", text)
    text = html.unescape(text)
    return _WS_RE.sub(" ", text).strip()


def normalize_published_date(raw: str) -> str:
    """Normalize an ISO-8601, RFC-2822, or MM/YYYY date string to YYYY-MM-DD."""
    s = (raw or "").strip()
    if not s:
        return ""
    m = _ISO_DATE_RE.search(s)
    if m:
        return f"{m.group(1)}-{m.group(2)}-{m.group(3)}"
    m_my = _MONTH_YEAR_RE.search(s)
    if m_my:
        return f"{m_my.group(2)}-{int(m_my.group(1)):02d}-01"
    try:
        dt = email.utils.parsedate_to_datetime(s)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc).strftime("%Y-%m-%d")
    except Exception:
        return ""


def extract_published_date(
    raw_html: str = "",
    *,
    title: str = "",
    header_last_modified: str = "",
) -> str:
    """Best-effort publication date (YYYY-MM-DD) from title, HTML metadata, or HTTP header."""
    for candidate in (title,):
        norm = normalize_published_date(candidate)
        if norm:
            return norm
    if raw_html:
        m = _META_DATE_RE.search(raw_html[:50_000])
        if m:
            for grp in m.groups():
                if grp:
                    norm = normalize_published_date(grp)
                    if norm:
                        return norm
    if header_last_modified:
        norm = normalize_published_date(header_last_modified)
        if norm:
            return norm
    return ""


def validate_public_http_url(url: str) -> bool:
    """SSRF defense: allow only http/https URLs pointing to public IP space."""
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        return False
    host = parsed.hostname.lower()
    if host in ("localhost", "127.0.0.1", "::1", "0.0.0.0") or host.endswith(".local"):
        return False
    try:
        infos = socket.getaddrinfo(host, parsed.port or (443 if parsed.scheme == "https" else 80))
        for info in infos:
            ip = ipaddress.ip_address(info[4][0])
            if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast:
                return False
    except OSError:
        return False
    return True


def _ssrf_request_hook(request: httpx.Request) -> None:
    """Validate every outbound HTTP request (including redirect targets) against SSRF."""
    if not validate_public_http_url(str(request.url)):
        raise ValueError(f"SSRF protection blocked request to non-public URL: {request.url}")


class KnowledgeIndexer:
    """Fetches configured knowledge sources and upserts them into SQLite FTS5."""

    def __init__(self, db: NotMeDB, timeout_seconds: float = 20.0) -> None:
        self.db = db
        self.timeout = timeout_seconds

    def _safe_client(self, headers: dict[str, str]) -> httpx.Client:
        return httpx.Client(
            timeout=self.timeout,
            follow_redirects=True,
            max_redirects=5,
            headers=headers,
            event_hooks={"request": [_ssrf_request_hook]},
        )

    def index_all(self, sources: list[KnowledgeSourceConfig]) -> dict[str, dict[str, int]]:
        stats: dict[str, dict[str, int]] = {}
        for src in sources:
            try:
                if src.kind == "wordpress_api":
                    stats[src.id] = self._index_wordpress(src)
                elif src.kind == "sitemap":
                    stats[src.id] = self._index_sitemap(src)
                elif src.kind == "markdown_dir":
                    stats[src.id] = self._index_markdown_dir(src)
                elif src.kind == "html_link_archive":
                    stats[src.id] = self._index_html_link_archive(src)
                elif src.kind == "web_pages":
                    stats[src.id] = self._index_web_pages(src)
                elif src.kind == "rss_feed":
                    stats[src.id] = self._index_rss_feed(src)
            except Exception as exc:
                log.exception("Failed indexing knowledge source '%s': %s", src.id, exc)
                stats[src.id] = {"fetched": 0, "updated": 0, "errors": 1}
        return stats

    def _index_wordpress(self, src: KnowledgeSourceConfig) -> dict[str, int]:
        base = src.base_url.rstrip("/")
        if not validate_public_http_url(base):
            raise ValueError(f"Refusing non-public knowledge source URL: {base}")

        fetched = 0
        updated = 0
        errors = 0
        headers = {"User-Agent": "notme-agent-kb/0.2 (+https://notme.chat)"}

        with self._safe_client(headers) as client:
            for endpoint in ("posts", "pages"):
                page = 1
                while fetched < src.max_items:
                    per_page = min(50, src.max_items - fetched)
                    url = (
                        f"{base}/wp-json/wp/v2/{endpoint}"
                        f"?per_page={per_page}&page={page}&_fields=id,link,title,content,excerpt,date_gmt,modified_gmt"
                    )
                    resp = client.get(url)
                    if resp.status_code in (400, 404):
                        break
                    if resp.status_code != 200:
                        log.warning("WP API %s returned %d", url, resp.status_code)
                        errors += 1
                        break
                    items = resp.json()
                    if not isinstance(items, list) or not items:
                        break
                    for item in items:
                        link = str(item.get("link") or "").strip()
                        title = strip_html((item.get("title") or {}).get("rendered", ""))
                        body = strip_html((item.get("content") or {}).get("rendered", ""))
                        if not body:
                            body = strip_html((item.get("excerpt") or {}).get("rendered", ""))
                        if not link or not body:
                            continue
                        published_at = normalize_published_date(
                            str(item.get("date_gmt") or item.get("modified_gmt") or "")
                        )
                        content = body[:_MAX_DOC_CHARS]
                        digest = hashlib.sha256(f"{title}\n{content}".encode("utf-8")).hexdigest()
                        changed = self.db.upsert_kb_doc(
                            source_id=src.id,
                            domain_tag=src.domain_tag,
                            url=link,
                            title=title or link,
                            content=content,
                            lang="",
                            content_hash=digest,
                            published_at=published_at,
                        )
                        fetched += 1
                        if changed:
                            updated += 1
                    total_pages = int(resp.headers.get("X-WP-TotalPages", "1") or "1")
                    if page >= total_pages:
                        break
                    page += 1
        return {"fetched": fetched, "updated": updated, "errors": errors}

    def _index_sitemap(self, src: KnowledgeSourceConfig) -> dict[str, int]:
        sitemap_url = src.base_url.strip()
        if not validate_public_http_url(sitemap_url):
            raise ValueError(f"Refusing non-public sitemap URL: {sitemap_url}")

        fetched = 0
        updated = 0
        errors = 0
        headers = {"User-Agent": "notme-agent-kb/0.2 (+https://notme.chat)"}

        with self._safe_client(headers) as client:
            entries = self._collect_sitemap_entries(client, sitemap_url, limit=src.max_items)
            for page_url, lastmod in entries[: src.max_items]:
                if not validate_public_http_url(page_url):
                    continue
                try:
                    resp = client.get(page_url)
                    if resp.status_code != 200 or "text/html" not in resp.headers.get("content-type", ""):
                        continue
                    raw_html = resp.text
                    title_m = re.search(r"<title[^>]*>(.*?)</title>", raw_html, re.S | re.I)
                    title = strip_html(title_m.group(1)) if title_m else page_url
                    content = strip_html(raw_html)[:_MAX_DOC_CHARS]
                    if len(content) < 80:
                        continue
                    published_at = normalize_published_date(lastmod) or extract_published_date(
                        raw_html,
                        title=title,
                        header_last_modified=resp.headers.get("last-modified", ""),
                    )
                    digest = hashlib.sha256(f"{title}\n{content}".encode("utf-8")).hexdigest()
                    changed = self.db.upsert_kb_doc(
                        source_id=src.id,
                        domain_tag=src.domain_tag,
                        url=page_url,
                        title=title,
                        content=content,
                        lang="",
                        content_hash=digest,
                        published_at=published_at,
                    )
                    fetched += 1
                    if changed:
                        updated += 1
                except Exception as exc:
                    log.debug("Sitemap page fetch failed (%s): %s", page_url, exc)
                    errors += 1
        return {"fetched": fetched, "updated": updated, "errors": errors}

    def _collect_sitemap_entries(
        self, client: httpx.Client, url: str, *, limit: int, depth: int = 0
    ) -> list[tuple[str, str]]:
        if depth > 2:
            return []
        resp = client.get(url)
        if resp.status_code != 200:
            return []
        root = ET.fromstring(resp.text)
        ns = {"sm": "http://www.sitemaps.org/schemas/sitemap/0.9"}
        # Nested sitemap index?
        sitemaps = [el.text.strip() for el in root.findall("sm:sitemap/sm:loc", ns) if el.text]
        if sitemaps:
            collected: list[tuple[str, str]] = []
            for child in sitemaps:
                if len(collected) >= limit:
                    break
                if validate_public_http_url(child):
                    collected.extend(
                        self._collect_sitemap_entries(
                            client, child, limit=limit - len(collected), depth=depth + 1
                        )
                    )
            return collected[:limit]
        out: list[tuple[str, str]] = []
        for url_el in root.findall("sm:url", ns):
            loc_el = url_el.find("sm:loc", ns)
            if loc_el is None or not loc_el.text:
                continue
            lm_el = url_el.find("sm:lastmod", ns)
            out.append((loc_el.text.strip(), (lm_el.text.strip() if lm_el is not None and lm_el.text else "")))
            if len(out) >= limit:
                break
        return out

    def _index_markdown_dir(self, src: KnowledgeSourceConfig) -> dict[str, int]:
        root = Path(src.path).expanduser().resolve()
        if not root.is_dir():
            return {"fetched": 0, "updated": 0, "errors": 1}
        fetched = 0
        updated = 0
        for md_file in sorted(root.rglob("*.md"))[: src.max_items]:
            text = md_file.read_text(encoding="utf-8", errors="ignore").strip()
            if not text:
                continue
            title_line = next((ln.lstrip("# ").strip() for ln in text.splitlines() if ln.strip()), md_file.stem)
            content = text[:_MAX_DOC_CHARS]
            doc_url = f"local://{src.id}/{md_file.relative_to(root).as_posix()}"
            published_at = normalize_published_date(title_line) or datetime.fromtimestamp(
                md_file.stat().st_mtime, tz=timezone.utc
            ).strftime("%Y-%m-%d")
            digest = hashlib.sha256(content.encode("utf-8")).hexdigest()
            changed = self.db.upsert_kb_doc(
                source_id=src.id,
                domain_tag=src.domain_tag,
                url=doc_url,
                title=title_line,
                content=content,
                lang="",
                content_hash=digest,
                published_at=published_at,
            )
            fetched += 1
            if changed:
                updated += 1
        return {"fetched": fetched, "updated": updated, "errors": 0}

    def _index_html_link_archive(self, src: KnowledgeSourceConfig) -> dict[str, int]:
        """Index documents linked from an HTML archive page (e.g. newsletter archive)."""
        index_url = src.base_url.strip()
        if not validate_public_http_url(index_url):
            raise ValueError(f"Refusing non-public archive URL: {index_url}")

        base_host = (urlparse(index_url).hostname or "").lower()
        link_pat = re.compile(src.link_regex, re.I) if src.link_regex else None
        headers = {"User-Agent": "notme-agent-kb/0.2 (+https://notme.chat)"}

        fetched = 0
        updated = 0
        errors = 0

        with self._safe_client(headers) as client:
            resp = client.get(index_url)
            if resp.status_code != 200:
                log.warning("Archive index %s returned HTTP %d", index_url, resp.status_code)
                return {"fetched": 0, "updated": 0, "errors": 1}

            raw_index = resp.text
            anchors = re.findall(r'<a[^>]+href=["\']([^"\']+)["\'][^>]*>(.*?)</a>', raw_index, re.I | re.S)
            seen_urls: dict[str, str] = {}
            for raw_href, raw_label in anchors:
                href = html.unescape(raw_href).strip()
                if not href or href.startswith(("#", "mailto:", "javascript:")):
                    continue
                full_url = urljoin(index_url, href)
                if full_url in seen_urls or full_url.rstrip("/") == index_url.rstrip("/"):
                    continue
                parsed = urlparse(full_url)
                if (parsed.hostname or "").lower() != base_host:
                    continue
                if link_pat and not link_pat.search(full_url):
                    continue
                if not validate_public_http_url(full_url):
                    continue
                label = strip_html(raw_label)
                seen_urls[full_url] = label

            for page_url, anchor_label in list(seen_urls.items())[: src.max_items]:
                try:
                    page_resp = client.get(page_url)
                    if page_resp.status_code != 200 or "text/html" not in page_resp.headers.get("content-type", ""):
                        continue
                    page_html = page_resp.text
                    title_m = re.search(r"<title[^>]*>(.*?)</title>", page_html, re.S | re.I)
                    title = strip_html(title_m.group(1)) if title_m else ""
                    if not title or len(title) < 3:
                        title = anchor_label or page_url
                    content = strip_html(page_html)[:_MAX_DOC_CHARS]
                    if len(content) < 80:
                        continue
                    published_at = extract_published_date(
                        page_html,
                        title=title or anchor_label,
                        header_last_modified=page_resp.headers.get("last-modified", ""),
                    )
                    digest = hashlib.sha256(f"{title}\n{content}".encode("utf-8")).hexdigest()
                    changed = self.db.upsert_kb_doc(
                        source_id=src.id,
                        domain_tag=src.domain_tag,
                        url=page_url,
                        title=title,
                        content=content,
                        lang="",
                        content_hash=digest,
                        published_at=published_at,
                    )
                    fetched += 1
                    if changed:
                        updated += 1
                except Exception as exc:
                    log.debug("Archive item fetch failed (%s): %s", page_url, exc)
                    errors += 1

        return {"fetched": fetched, "updated": updated, "errors": errors}

    def _index_web_pages(self, src: KnowledgeSourceConfig) -> dict[str, int]:
        """Index an explicit list of public web pages (SSRF-guarded)."""
        targets = [u.strip() for u in (src.urls or []) if u and u.strip()]
        if src.base_url.strip() and src.base_url.strip() not in targets:
            targets.insert(0, src.base_url.strip())
        headers = {"User-Agent": "notme-agent-kb/0.2 (+https://notme.chat)"}
        fetched = 0
        updated = 0
        errors = 0
        with self._safe_client(headers) as client:
            for page_url in targets[: src.max_items]:
                if not validate_public_http_url(page_url):
                    errors += 1
                    continue
                try:
                    resp = client.get(page_url)
                    if resp.status_code != 200 or "text/html" not in resp.headers.get("content-type", ""):
                        errors += 1
                        continue
                    raw_html = resp.text
                    title_m = re.search(r"<title[^>]*>(.*?)</title>", raw_html, re.S | re.I)
                    title = strip_html(title_m.group(1)) if title_m else page_url
                    content = strip_html(raw_html)[:_MAX_DOC_CHARS]
                    if len(content) < 80:
                        continue
                    published_at = extract_published_date(
                        raw_html,
                        title=title,
                        header_last_modified=resp.headers.get("last-modified", ""),
                    )
                    digest = hashlib.sha256(f"{title}\n{content}".encode("utf-8")).hexdigest()
                    changed = self.db.upsert_kb_doc(
                        source_id=src.id,
                        domain_tag=src.domain_tag,
                        url=page_url,
                        title=title,
                        content=content,
                        lang="",
                        content_hash=digest,
                        published_at=published_at,
                    )
                    fetched += 1
                    if changed:
                        updated += 1
                except Exception as exc:
                    log.debug("Web page fetch failed (%s): %s", page_url, exc)
                    errors += 1
        return {"fetched": fetched, "updated": updated, "errors": errors}

    def _index_rss_feed(self, src: KnowledgeSourceConfig) -> dict[str, int]:
        """Index items from an RSS 2.0 or Atom feed (SSRF-guarded)."""
        feed_url = src.base_url.strip()
        if not validate_public_http_url(feed_url):
            raise ValueError(f"Refusing non-public RSS feed URL: {feed_url}")

        headers = {"User-Agent": "notme-agent-kb/0.2 (+https://notme.chat)"}
        fetched = 0
        updated = 0
        errors = 0

        with self._safe_client(headers) as client:
            resp = client.get(feed_url)
            if resp.status_code != 200:
                log.warning("RSS feed %s returned HTTP %d", feed_url, resp.status_code)
                return {"fetched": 0, "updated": 0, "errors": 1}

            root = ET.fromstring(resp.text)
            atom_ns = "{http://www.w3.org/2005/Atom}"
            content_ns = "{http://purl.org/rss/1.0/modules/content/}"

            entries = root.findall(".//item")
            is_atom = False
            if not entries:
                entries = root.findall(f".//{atom_ns}entry")
                is_atom = True

            for entry in entries[: src.max_items]:
                try:
                    if is_atom:
                        title = strip_html((entry.findtext(f"{atom_ns}title") or "").strip())
                        link = ""
                        for link_el in entry.findall(f"{atom_ns}link"):
                            rel = (link_el.attrib.get("rel") or "alternate").lower()
                            href = (link_el.attrib.get("href") or "").strip()
                            if href and rel == "alternate":
                                link = href
                                break
                            if href and not link:
                                link = href
                        raw_body = (
                            entry.findtext(f"{atom_ns}content")
                            or entry.findtext(f"{atom_ns}summary")
                            or ""
                        )
                        raw_date = (
                            entry.findtext(f"{atom_ns}published")
                            or entry.findtext(f"{atom_ns}updated")
                            or ""
                        )
                    else:
                        title = strip_html((entry.findtext("title") or "").strip())
                        link = (entry.findtext("link") or "").strip()
                        raw_body = (
                            entry.findtext(f"{content_ns}encoded")
                            or entry.findtext("description")
                            or ""
                        )
                        raw_date = entry.findtext("pubDate") or entry.findtext("dc:date") or ""

                    if not link or not validate_public_http_url(link):
                        continue
                    content = strip_html(raw_body)[:_MAX_DOC_CHARS]
                    if len(content) < 40:
                        continue
                    published_at = normalize_published_date(raw_date) or normalize_published_date(title)
                    digest = hashlib.sha256(f"{title}\n{content}".encode("utf-8")).hexdigest()
                    changed = self.db.upsert_kb_doc(
                        source_id=src.id,
                        domain_tag=src.domain_tag,
                        url=link,
                        title=title or link,
                        content=content,
                        lang="",
                        content_hash=digest,
                        published_at=published_at,
                    )
                    fetched += 1
                    if changed:
                        updated += 1
                except Exception as exc:
                    log.debug("RSS entry parse failed (%s): %s", feed_url, exc)
                    errors += 1
        return {"fetched": fetched, "updated": updated, "errors": errors}
