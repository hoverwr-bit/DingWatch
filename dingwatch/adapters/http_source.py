#!/usr/bin/env python3
"""HTTP/HTTPS/API/RSS snapshot & feed collector adapter with SSRF, ETag, and credential guards."""

from __future__ import annotations

import email.utils
import hashlib
import html as _html
import ipaddress
import json
import os
import re
import socket
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

from .. import __version__
from ..store import AppError, assert_write_allowed, atomic_json, local_tz
from .base import BaseAdapter, classify_tags, extract_preview_text

SENSITIVE_QUERY_RE = re.compile(r"(token|secret|password|passwd|api[_-]?key|access[_-]?key|auth)", re.I)


def _check_host_ip(host: str, allow_private_network: bool) -> None:
    try:
        ip_objs = [ipaddress.ip_address(host.strip("[]"))]
    except ValueError:
        try:
            infos = socket.getaddrinfo(host, None, proto=socket.IPPROTO_TCP)
            ip_objs = [ipaddress.ip_address(info[4][0].split("%", 1)[0]) for info in infos]
        except OSError:
            raise AppError(f"Could not resolve host: {host}", 502, "http_dns_failed")
    for ip in ip_objs:
        if ip.is_link_local or ip.is_unspecified or ip.is_multicast:
            raise AppError("Link-local, metadata, and unspecified addresses are blocked", 403, "ssrf_blocked")
        if not allow_private_network and (ip.is_loopback or ip.is_private or ip.is_reserved):
            raise AppError(
                "Loopback/private network HTTP targets are blocked by default (set allow_private_network=true in config to opt in)",
                403,
                "ssrf_blocked",
            )


def validate_http_url(raw: str, *, allow_private_network: bool = False) -> str:
    parsed = urllib.parse.urlsplit((raw or "").strip())
    if parsed.scheme.lower() not in ("http", "https") or not parsed.hostname:
        raise AppError("Only valid HTTP(S) URLs are supported")
    if parsed.username or parsed.password:
        raise AppError("URL must not contain embedded credentials", 403, "credentials_rejected")
    for key, _val in urllib.parse.parse_qsl(parsed.query, keep_blank_values=True):
        if SENSITIVE_QUERY_RE.search(key):
            raise AppError("URL query parameters must not contain credentials", 403, "credentials_rejected")
    if parsed.port is not None and not 1 <= parsed.port <= 65535:
        raise AppError("Invalid URL port")
    _check_host_ip(parsed.hostname, allow_private_network)
    return parsed.geturl()


def _parse_http_date(raw_date: str | None) -> str | None:
    if not raw_date:
        return None
    try:
        parsed = email.utils.parsedate_to_datetime(raw_date.strip())
        if parsed is None:
            return None
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=local_tz())
        return parsed.astimezone(local_tz()).isoformat(timespec="seconds")
    except (TypeError, ValueError, OverflowError):
        return None


class _SafeRedirectHandler(urllib.request.HTTPRedirectHandler):
    max_redirections = 3

    def __init__(self, allow_private_network: bool = False) -> None:
        super().__init__()
        self.allow_private_network = allow_private_network

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        validate_http_url(newurl, allow_private_network=self.allow_private_network)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def fetch_http_snapshot(
    url: str,
    maximum: int,
    timeout: int = 20,
    *,
    allow_private_network: bool = False,
    etag: str | None = None,
    last_modified: str | None = None,
) -> dict[str, Any]:
    clean_url = validate_http_url(url, allow_private_network=allow_private_network)
    headers = {"User-Agent": f"DingWatch/{__version__}"}
    if etag:
        headers["If-None-Match"] = etag
    if last_modified:
        headers["If-Modified-Since"] = last_modified
    request = urllib.request.Request(clean_url, method="GET", headers=headers)
    opener = urllib.request.build_opener(_SafeRedirectHandler(allow_private_network))
    try:
        with opener.open(request, timeout=timeout) as response:
            final = validate_http_url(response.geturl(), allow_private_network=allow_private_network)
            length_raw = response.headers.get("Content-Length")
            if length_raw:
                try:
                    if int(length_raw.split(",", 1)[0].strip()) > maximum:
                        raise AppError("HTTP payload exceeds watcher size limit", 413, "size_limit")
                except ValueError:
                    pass
            data = response.read(maximum + 1)
            if len(data) > maximum:
                raise AppError("HTTP payload exceeds watcher size limit", 413, "size_limit")
            raw_modified = response.headers.get("Last-Modified")
            resp_etag = response.headers.get("ETag")
            content_type = response.headers.get("Content-Type", "").split(";", 1)[0].strip().lower()
    except urllib.error.HTTPError as exc:
        if exc.code == 304:
            return {"not_modified": True, "etag": etag, "raw_modified": last_modified}
        raise AppError(f"HTTP source returned {exc.code}", 502, "http_error")
    except AppError:
        raise
    except (urllib.error.URLError, TimeoutError, ValueError, OSError) as exc:
        raise AppError(f"HTTP fetch failed: {type(exc).__name__}", 502, "http_unavailable")

    parsed_final = urllib.parse.urlsplit(final)
    name = os.path.basename(parsed_final.path) or parsed_final.hostname or "response"
    name = re.sub(r"[^A-Za-z0-9._\-\u4e00-\u9fff]", "_", name)[:200] or "response"
    if "." not in name and content_type:
        ext = {
            "application/json": ".json",
            "text/csv": ".csv",
            "text/plain": ".txt",
            "text/html": ".html",
            "application/xml": ".xml",
            "application/rss+xml": ".xml",
            "application/atom+xml": ".xml",
        }.get(content_type)
        if ext:
            name += ext
    base_url = urllib.parse.urlunsplit(parsed_final._replace(query="", fragment=""))
    if parsed_final.query:
        qhash = hashlib.sha256(parsed_final.query.encode("utf-8")).hexdigest()[:12]
        source_key = f"{base_url}#q={qhash}"
    else:
        source_key = base_url
    return {
        "not_modified": False,
        "data": data,
        "name": name,
        "source_key": source_key,
        "occurred_at": _parse_http_date(raw_modified),
        "raw_modified": raw_modified,
        "etag": resp_etag,
        "content_type": content_type,
        "hostname": parsed_final.hostname or "",
    }


def _strip_html(text: str) -> str:
    s = re.sub(r"<!--.*?-->", " ", text or "", flags=re.S)
    s = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", s, flags=re.I | re.S)
    s = re.sub(r"<[^>]+>", " ", s)
    return re.sub(r"\s+", " ", _html.unescape(s)).strip()


def parse_rss_or_atom(data: bytes, feed_url: str) -> list[dict[str, Any]]:
    """Parse RSS 2.0 or Atom XML feed into structured entry dicts; returns [] if not a feed."""
    if not data or b"<" not in data[:256]:
        return []
    try:
        root = ET.fromstring(data)
    except ET.ParseError:
        return []

    tag_low = root.tag.lower().rsplit("}", 1)[-1]
    entries: list[dict[str, Any]] = []

    if tag_low == "rss" or root.find("channel") is not None:
        channel = root.find("channel") or root
        feed_title = (channel.findtext("title") or "").strip()
        for item in channel.findall("item")[:200]:
            title = _html.unescape((item.findtext("title") or "").strip())
            link = (item.findtext("link") or "").strip()
            guid = (item.findtext("guid") or link or title).strip()
            desc = _strip_html(item.findtext("description") or "")
            author = (item.findtext("author") or item.findtext("{http://purl.org/dc/elements/1.1/}creator") or "").strip()
            pub = _parse_http_date(item.findtext("pubDate"))
            if not (title or desc):
                continue
            entries.append(
                {
                    "source_key": f"feed:{hashlib.sha256((feed_url + '|' + guid).encode('utf-8')).hexdigest()[:20]}",
                    "title": title or link or "Feed Entry",
                    "content": (f"{desc}\n\nLink: {link}" if link else desc).strip(),
                    "channel": feed_title or urllib.parse.urlsplit(feed_url).hostname or "rss",
                    "author": author,
                    "occurred_at": pub,
                    "link": link,
                }
            )
    elif tag_low == "feed":
        ns = ""
        if root.tag.startswith("{"):
            ns = root.tag[: root.tag.index("}") + 1]
        feed_title = (root.findtext(f"{ns}title") or "").strip()
        for entry in root.findall(f"{ns}entry")[:200]:
            title = _html.unescape((entry.findtext(f"{ns}title") or "").strip())
            link_el = entry.find(f"{ns}link")
            link = (link_el.attrib.get("href") if link_el is not None else "") or ""
            eid = (entry.findtext(f"{ns}id") or link or title).strip()
            body_raw = entry.findtext(f"{ns}content") or entry.findtext(f"{ns}summary") or ""
            body = _strip_html(body_raw)
            author_el = entry.find(f"{ns}author")
            author = (author_el.findtext(f"{ns}name") if author_el is not None else "") or ""
            updated = (entry.findtext(f"{ns}updated") or entry.findtext(f"{ns}published") or "").strip() or None
            if not (title or body):
                continue
            entries.append(
                {
                    "source_key": f"feed:{hashlib.sha256((feed_url + '|' + eid).encode('utf-8')).hexdigest()[:20]}",
                    "title": title or link or "Atom Entry",
                    "content": (f"{body}\n\nLink: {link}" if link else body).strip(),
                    "channel": feed_title or urllib.parse.urlsplit(feed_url).hostname or "atom",
                    "author": author.strip(),
                    "occurred_at": updated,
                    "link": link,
                }
            )
    return entries


class HttpAdapter(BaseAdapter):
    name = "http"
    label = "HTTP / API / Feed"
    description = (
        "Fetch snapshots or RSS/Atom entries from HTTP/HTTPS URLs with SSRF guard, ETag caching, "
        "safe redirects, and credential rejection."
    )

    def _cache_path(self, watcher_id: str) -> Path:
        p = Path(self.store.state_dir) / "http"
        p.mkdir(parents=True, exist_ok=True)
        return p / f"{watcher_id}.json"

    def test_source(self, payload: dict[str, Any]) -> dict[str, Any]:
        cfg = payload.get("config") or {}
        maximum = min(int(payload.get("max_bytes") or 64 * 1024 ** 2), 1024 * 1024)
        snap = fetch_http_snapshot(
            payload.get("source") or "",
            maximum,
            allow_private_network=bool(cfg.get("allow_private_network", False)),
        )
        feed_entries = parse_rss_or_atom(snap["data"], snap["source_key"]) if not snap.get("not_modified") else []
        return {
            "ok": True,
            "adapter": self.name,
            "name": snap["name"],
            "source_key": snap["source_key"],
            "content_type": snap["content_type"],
            "bytes": len(snap["data"]),
            "feed_entries": len(feed_entries),
            "stored": False,
        }

    def collect(
        self, watcher: dict[str, Any], *, confirm_large: bool = False
    ) -> tuple[str, dict[str, Any], str | None]:
        cfg = watcher.get("config") or {}
        allow_priv = bool(cfg.get("allow_private_network", False))
        cache_file = self._cache_path(watcher["id"])
        cache: dict[str, Any] = {}
        if cache_file.is_file():
            try:
                cache = json.loads(cache_file.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                cache = {}

        snap = fetch_http_snapshot(
            watcher["source"],
            watcher["max_bytes"],
            allow_private_network=allow_priv,
            etag=cache.get("etag"),
            last_modified=cache.get("raw_modified"),
        )
        if snap.get("not_modified"):
            return "success", {"scanned": 1, "added": 0, "duplicates": 1, "failed": 0, "bytes": 0, "not_modified": True}, None

        data = snap["data"]
        name = snap["name"]
        source_key = snap["source_key"]
        content_type = snap["content_type"]

        # Auto-split RSS / Atom feeds unless explicitly disabled
        feed_entries = (
            parse_rss_or_atom(data, source_key)
            if cfg.get("parse_feed", True) and ("xml" in content_type or "rss" in content_type or "atom" in content_type or b"<rss" in data[:512] or b"<feed" in data[:512])
            else []
        )
        if feed_entries:
            assert_write_allowed(self.store.root, len(data), confirm_large)
            stats = {"scanned": len(feed_entries), "added": 0, "duplicates": 0, "failed": 0, "bytes": 0, "feed": True}
            for entry in feed_entries:
                tags = classify_tags(watcher, entry["title"], entry["channel"], entry["content"][:500], extra_tags=["http", "feed"])
                res = self.store.record_item(
                    watcher,
                    entry["source_key"],
                    entry["title"],
                    item_kind="http",
                    channel=entry["channel"],
                    author=entry["author"],
                    content_text=entry["content"],
                    size=len(entry["content"].encode("utf-8")),
                    occurred_at=entry["occurred_at"],
                    tags=tags,
                    extra={"content_type": content_type, "url": entry["link"] or source_key},
                )
                if res["created"]:
                    stats["added"] += 1
                    stats["bytes"] += len(entry["content"].encode("utf-8"))
                else:
                    stats["duplicates"] += 1
            atomic_json(str(cache_file), {"etag": snap.get("etag"), "raw_modified": snap.get("raw_modified")})
            return "success", stats, None

        assert_write_allowed(self.store.objects_dir, len(data), confirm_large)
        object_path, digest, size = self.objects.ingest_bytes(data)
        if content_type == "text/html":
            content_text = _strip_html(data.decode("utf-8", errors="replace"))[:64000]
        else:
            content_text = extract_preview_text(data, name)
        tags = classify_tags(watcher, name, source_key, content_text[:500], extra_tags=["http"])
        res = self.store.record_item(
            watcher,
            source_key,
            name,
            item_kind="http",
            channel=snap["hostname"],
            relative_path=name,
            content_text=content_text,
            size=size,
            occurred_at=snap["occurred_at"],
            sha256=digest,
            object_path=object_path,
            tags=tags,
            extra={"content_type": content_type, "url": source_key},
        )
        atomic_json(str(cache_file), {"etag": snap.get("etag"), "raw_modified": snap.get("raw_modified")})
        stats = {
            "scanned": 1,
            "added": 1 if res["created"] else 0,
            "duplicates": 0 if res["created"] else 1,
            "failed": 0,
            "bytes": size if res["created"] else 0,
        }
        return "success", stats, None
