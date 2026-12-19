"""Fetch each business's own website, so that what it says about itself can be read next to what its customers say.

  python -m townread.sites singapore

Takes the home page and up to three pages it links to that look like they describe the business (about, services,
prices, hours, emergency), keeps the sentences, and writes them per business to the market's raw folder.
"""
import concurrent.futures as cf, html, ipaddress, json, re, socket, sys, urllib.parse, urllib.request

from . import market_dir

SOCIAL = ("facebook.", "instagram.", "linktr.ee", "wa.me", "whatsapp", "tiktok.", "shopee.", "line.me", "zalo.", "google.", "goo.gl", "bit.ly", "youtube.", "twitter.", "x.com")
WANTED = re.compile(r"about|service|price|pricing|fee|rate|hour|emergenc|why|our-|team|faq", re.I)
AGENT = "Mozilla/5.0 (compatible; market-research-fetch)"
PAGES, LIMIT, KEEP = 3, 600_000, 9_000


def public(url) -> bool:
    """True for an http(s) address on the public internet. A listing's website is whatever its owner typed, and may point, or redirect,
    at this machine or its network (127.0.0.1, 10.x, 192.168.x, a cloud's 169.254.169.254): those are never fetched."""
    try:
        u = urllib.parse.urlparse(url)
        return u.scheme in ("http", "https") and all(ipaddress.ip_address(a[4][0].split("%")[0]).is_global for a in socket.getaddrinfo(u.hostname, None))
    except (OSError, ValueError, TypeError):
        return False


class PublicOnly(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return super().redirect_request(req, fp, code, msg, headers, newurl) if public(newurl) else None


OPEN = urllib.request.build_opener(PublicOnly).open


def fetch(url):
    try:
        if not public(url):
            return "", url
        req = urllib.request.Request(url, headers={"User-Agent": AGENT, "Accept": "text/html"})
        with OPEN(req, timeout=12) as r:
            if "html" not in (r.headers.get("Content-Type") or "html"):
                return "", url
            return r.read(LIMIT).decode(r.headers.get_content_charset() or "utf-8", "replace"), r.geturl()
    except Exception:
        return "", url


def sentences(page: str) -> list[str]:
    """The sentences of a page: text with at least eight words, which drops menus, buttons and footers."""
    page = re.sub(r"(?is)<(script|style|noscript|svg|template|head)\b.*?(?:</\1>|\Z)", " ", page)  # one never closed takes the rest, as in a browser, and costs one pass
    page = re.sub(r"(?i)<(br|/p|/div|/li|/h[1-6]|/section|/tr|/td)\b[^<>]*>", "\n", page)  # [^<>] here and below: a tag never closed
    text = html.unescape(re.sub(r"<[^<>]+>", " ", page))                                    # ends at the next one, not at the end of the page
    out = []
    for line in text.split("\n"):
        line = re.sub(r"\s+", " ", line).strip()
        if len(line.split()) >= 8 and len(line) <= 1200:
            out.append(line)
    return out


def links(page: str, base: str) -> list[str]:
    host, out = urllib.parse.urlparse(base).netloc, []
    for href in re.findall(r'(?i)<a\b[^<>]*\bhref=["\']([^"\'#]+)', page):  # [^<>]: a tag never closed is not searched to the end of the page
        url = urllib.parse.urljoin(base, href)
        u = urllib.parse.urlparse(url)
        if u.scheme in ("http", "https") and u.netloc == host and WANTED.search(u.path) and url not in out and url.rstrip("/") != base.rstrip("/"):
            out.append(url)
    return out[:PAGES]


def read_site(url: str) -> str:
    """What a business says about itself: the sentences of its home page and a few pages about it, each kept once."""
    home, landed = fetch(url)
    seen, kept, size = set(), [], 0
    for page in [home] + [fetch(link)[0] for link in links(home, landed)]:
        for s in sentences(page):
            if s not in seen and size + len(s) <= KEEP:
                seen.add(s); kept.append(s); size += len(s)
    return "\n".join(kept)


def real(url) -> bool:
    return bool(url) and url.startswith("http") and not any(s in url.lower() for s in SOCIAL)


if __name__ == "__main__":
    raw = market_dir(sys.argv[1]) / "raw"
    places = [p for p in json.loads((raw / "places.json").read_text()) if real(p.get("website"))]
    with cf.ThreadPoolExecutor(24) as ex:
        texts = list(ex.map(lambda p: read_site(p["website"]), places))
    got = {p["place_id"]: t for p, t in zip(places, texts) if len(t) >= 200}
    (raw / "sites.json").write_text(json.dumps(got, ensure_ascii=False))
    print(f"{sys.argv[1]}: {len(places)} businesses with a website, {len(got)} read, {sum(map(len, got.values())):,} characters kept")
