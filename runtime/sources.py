"""Bounded public-source adapters. Keep model output out of the request surface."""

import hashlib
import http.client
import ipaddress
import json
import os
import re
import socket
import ssl
import time
from concurrent.futures import ThreadPoolExecutor, TimeoutError, as_completed
from datetime import datetime, timedelta, timezone
from html.parser import HTMLParser
from urllib.parse import urlencode, urlsplit, urlunsplit

FAMILIES = ("official", "technical", "trade", "reviews", "registry", "adoption")
MAX_BYTES = 2_000_000


def now():
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")


def digest(data):
    return hashlib.sha256(data.encode()).hexdigest()


def norm(value):
    return " ".join(value.split())


def public(url):
    u = urlsplit(url)
    if (
        u.scheme != "https"
        or not u.hostname
        or u.username is not None
        or u.port not in (None, 443)
        or "\\" in url
        or any(ord(c) < 33 for c in url)
        or re.search(
            r"(?i)[?&](?:key|token|api_key|access_token|auth|signature|password|x-amz-[^=]+)=", url
        )
    ):
        raise ValueError("public HTTPS URL required")
    return urlunsplit(("https", u.hostname.encode("idna").decode(), u.path or "/", u.query, ""))


def get(url, headers=None):
    """Public TLS only. Pin resolution and reject redirects or any non-global address."""
    u = urlsplit(public(url))
    addresses = socket.getaddrinfo(u.hostname, 443, type=socket.SOCK_STREAM)
    for entry in addresses:
        ip = ipaddress.ip_address(entry[4][0])
        if not ip.is_global or ip.is_multicast or ip.is_reserved:
            raise ValueError("nonpublic address")
    conn = http.client.HTTPSConnection(u.hostname, timeout=9, context=ssl.create_default_context())
    address = addresses[0][4][0]
    conn._create_connection = lambda _addr, timeout, *a: socket.create_connection(
        (address, 443), timeout
    )
    try:
        conn.request(
            "GET",
            u.path + ("?" + u.query if u.query else ""),
            headers={"User-Agent": "PM-Research/8.0", **(headers or {})},
        )
        with conn.getresponse() as r:
            if r.status != 200:
                raise ValueError("HTTP " + str(r.status))
            raw = r.read(MAX_BYTES + 1)
            if len(raw) > MAX_BYTES or r.headers.get_content_maintype() not in (
                "text",
                "application",
            ):
                raise ValueError("unsupported response")
            if r.headers.get_content_type() in ("application/pdf", "application/octet-stream"):
                raise ValueError("use authorized text extract")
            return raw.decode(r.headers.get_content_charset() or "utf-8")
    finally:
        conn.close()


class Visible(HTMLParser):
    def __init__(self):
        super().__init__()
        self.skip = 0
        self.parts = []

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style", "noscript"):
            self.skip += 1

    def handle_endtag(self, tag):
        if tag in ("script", "style", "noscript"):
            self.skip = max(0, self.skip - 1)

    def handle_data(self, data):
        if not self.skip:
            self.parts.append(data)


def plain(raw):
    if re.search(r"(?i)<(?:html|body|!doctype|article|head|p)[ >]", raw):
        page = Visible()
        page.feed(raw)
        raw = " ".join(page.parts)
    return norm(raw)


def search(provider, query):
    """Result titles and links are leads, never evidence for a factual assertion."""
    if provider == "brave":
        key = os.environ.get("BRAVE_SEARCH_API_KEY")
        if not key:
            raise ValueError("no key")
        endpoint = "https://api.search.brave.com/res/v1/web/search?"
        result = json.loads(
            get(
                endpoint + urlencode(dict(q=query, count=5)),
                {"X-Subscription-Token": key, "Accept": "application/json"},
            )
        )
        rows = [(x["title"], x["url"]) for x in result.get("web", {}).get("results", [])]
    elif provider == "github":
        url = "https://api.github.com/search/issues?" + urlencode(
            dict(q=query + " is:issue", per_page=5)
        )
        rows = [(x["title"], x["html_url"]) for x in json.loads(get(url))["items"]]
    elif provider == "releases":
        if not re.fullmatch(r"[\w.-]+/[\w.-]+", query, re.ASCII):
            raise ValueError("owner/repo required")
        url = "https://api.github.com/repos/" + query + "/releases?per_page=5"
        rows = [(x["tag_name"], x["html_url"]) for x in json.loads(get(url))]
    else:
        raise ValueError("unsupported adapter")
    return [{"title": norm(t)[:160], "url": public(u)} for t, u in rows[:5]]


def plan(req):
    for target in req["targets"]:
        tid = target["id"]
        for s in target.get("sources", []):
            yield dict(target=tid, **{k: v for k, v in s.items() if k != "target"})
        if req.get("network") != "public_only":
            continue
        name = target["public_name"]
        providers = req.get(
            "providers", ["github"] + (["brave"] if os.getenv("BRAVE_SEARCH_API_KEY") else [])
        )
        if "github" in providers:
            yield dict(
                target=tid,
                id="_issues",
                family="reviews",
                provider="github",
                query="repo:" + target["public_repo"]
                if target.get("public_repo")
                else '"' + name + '"',
            )
        if target.get("public_repo"):
            yield dict(
                target=tid,
                id="_releases",
                family="official",
                provider="releases",
                query=target["public_repo"],
            )
        if "brave" in providers:
            for family, keywords in zip(
                FAMILIES,
                [
                    ("说明书 版本", "manual release notes"),
                    ("拆解 实测", "teardown benchmark"),
                    ("采购 报价", "pricing bundle"),
                    ("使用 故障 维修", "review issues fixed"),
                    ("注册 认证", "certificate declaration"),
                    ("部署 案例", "deployment case"),
                ],
            ):
                for i, kw in enumerate(keywords):
                    yield dict(
                        target=tid,
                        id=f"_{family}{i}",
                        family=family,
                        provider="brave",
                        query=name + " " + kw,
                    )


def fetch(spec, online):
    started = now()
    row = {
        k: spec[k]
        for k in (
            "target",
            "id",
            "family",
            "provider",
            "query",
            "url",
            "origin",
            "published",
            "locator",
            "scope",
        )
        if k in spec
    }
    row.update(start=started, attempted=False, state="BLOCKED", mode="network")
    try:
        if spec.get("text"):
            row.update(mode="import", attempted=True)
            raw = spec["text"]
            row["url"] = public(spec["url"]) if spec.get("url") else "local:" + row["id"]
        elif spec.get("provider") == "host":
            row.update(mode="host", state=spec["result"], attempted=True, end=now())
            return row
        elif not online:
            return dict(row, reason="offline", end=now())
        elif spec.get("provider"):
            row["attempted"] = True
            leads = search(spec["provider"], spec["query"])
            return dict(row, state="LEADS" if leads else "EMPTY", leads=leads, end=now())
        else:
            row["url"] = public(spec["url"])
            row["attempted"] = True
            raw = get(row["url"])
            if re.fullmatch(r"https://api.github.com/repos/[\w.-]+/[\w.-]+/issues/\d+", row["url"]):
                issue = json.loads(raw)
                raw = issue["title"] + " " + (issue.get("body") or "")
                row["published"] = issue["created_at"]
        text = plain(raw)
        if not text:
            return dict(row, state="EMPTY", end=now())
        row.update(state="OPEN", hash=digest(text), text=text)
        if row["mode"] == "network":
            row["last_verified_at"] = now()
            row["fresh_until"] = (
                datetime.now(timezone.utc) + timedelta(hours=spec.get("ttl_hours", 24))
            ).isoformat()
    except Exception as exc:
        detail = str(exc)
        row["reason"] = (
            detail
            if re.fullmatch(
                r"HTTP \d+|no key|nonpublic address|use authorized text extract", detail
            )
            else type(exc).__name__
        )
    row["end"] = now()
    return row


def collect(req, stop, checkpoint=None):
    tasks = list(plan(req))
    pool = ThreadPoolExecutor(max_workers=4)
    jobs = {
        pool.submit(fetch, s, req.get("network") == "public_only"): i for i, s in enumerate(tasks)
    }
    rows = {}
    try:
        for f in as_completed(jobs, timeout=max(0, stop - time.monotonic())):
            rows[jobs[f]] = f.result()
            if checkpoint:
                checkpoint(len(rows), len(tasks))
    except TimeoutError:
        pass
    finally:
        pool.shutdown(wait=False, cancel_futures=True)
    for i, spec in enumerate(tasks):
        if i not in rows:
            rows[i] = dict(
                target=spec["target"],
                id=spec["id"],
                family=spec["family"],
                state="NOT_RUN",
                reason="deadline",
                attempted=False,
            )
    return [rows[i] for i in range(len(tasks))]
