"""Web access for the KAOS agent: fetch a public page, run a small search.

Standard library only. Two things matter here:

- **No reaching inward.** A model can be talked into fetching
  ``http://169.254.169.254/`` or ``http://localhost:8080/admin``. Only http(s)
  is accepted, the host is resolved and *every* address it resolves to must be
  public, the connection is then made to exactly the address that was checked
  (so a second DNS answer cannot swap it), every redirect goes through the
  same checks, and proxies from the environment are not used.
- **Never raise into the loop.** Both functions return text: the page, the
  results, or one line saying what went wrong and what to do next.
"""

from __future__ import annotations

import http.client
import ipaddress
import re
import socket
import ssl
import urllib.error
import urllib.parse
import urllib.request
from html.parser import HTMLParser

MAX_FETCH_BYTES = 2_000_000        # read from the network at most
MAX_FETCH_CHARS = 20_000           # returned to the model at most
MAX_REDIRECTS = 5
TIMEOUT = 20
SEARCH_URL = "https://html.duckduckgo.com/html/"
USER_AGENT = "Mozilla/5.0 (compatible; kaos-harness; +https://pypi.org/project/kaos-harness/)"
# The keyless search endpoint answers only a form POST from a browser-like
# client (anything else gets its "are you human" page). Used for search only;
# web_fetch always says who it is.
SEARCH_USER_AGENT = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 "
                     "(KHTML, like Gecko) Version/17.4 Safari/605.1.15")


class WebRefused(Exception):
    """The request was refused before anything was sent. ``str()`` is one line."""


# ── address checks ──────────────────────────────────────────────────


_NAT64 = ipaddress.ip_network("64:ff9b::/96")


def _public(addr: str) -> bool:
    try:
        ip = ipaddress.ip_address(addr.split("%", 1)[0])
    except ValueError:
        return False
    if isinstance(ip, ipaddress.IPv6Address):
        inner = ip.ipv4_mapped or ip.sixtofour or (ip.teredo[1] if ip.teredo else None)
        if inner is None and ip in _NAT64:
            inner = ipaddress.IPv4Address(int(ip) & 0xFFFFFFFF)
        if inner is not None and not _public(str(inner)):
            return False
    # is_global is False for loopback, private, link-local (cloud metadata),
    # carrier-grade NAT, multicast, reserved and unspecified addresses
    return ip.is_global and not ip.is_multicast


def resolve_public(host: str, port: int, resolve=socket.getaddrinfo) -> list[tuple]:
    """Address records for ``host`` — or WebRefused when the name does not
    resolve or when *any* of its addresses is not public."""
    try:
        infos = resolve(host, port, type=socket.SOCK_STREAM)
    except (OSError, UnicodeError) as e:
        raise WebRefused(f"could not find the host '{host}' ({e}). Check the address.") from e
    if not infos:
        raise WebRefused(f"could not find the host '{host}'. Check the address.")
    for info in infos:
        if not _public(str(info[4][0])):
            raise WebRefused(
                f"'{host}' is a local or private address ({info[4][0]}); web_fetch only "
                f"reads public pages. Use bash (curl) for a server running on this machine.")
    return infos


def check_url(url: str, resolve=socket.getaddrinfo) -> urllib.parse.SplitResult:
    """Parse and vet one URL (also called for every redirect)."""
    try:
        parts = urllib.parse.urlsplit(url.strip())
        port = parts.port
    except ValueError as e:
        raise WebRefused(f"not a valid URL: {url[:200]}") from e
    if parts.scheme.lower() not in ("http", "https"):
        raise WebRefused(
            f"only http and https URLs can be fetched, not '{parts.scheme or url[:40]}'. "
            f"Use read_file for files in the workspace.")
    if not parts.hostname:
        raise WebRefused(f"the URL has no host: {url[:200]}")
    if parts.username or parts.password:
        raise WebRefused("URLs with a user name or password in them are not fetched.")
    resolve_public(parts.hostname, port or (443 if parts.scheme.lower() == "https" else 80),
                   resolve)
    return parts


def _connect_checked(host: str, port: int, timeout) -> socket.socket:
    """Connect to an address that was itself checked — not to whatever the
    name resolves to a moment later."""
    last: Exception | None = None
    for family, kind, proto, _name, sockaddr in resolve_public(host, port):
        sock = socket.socket(family, kind, proto)
        try:
            if timeout is not None and timeout is not socket._GLOBAL_DEFAULT_TIMEOUT:
                sock.settimeout(timeout)
            sock.connect(sockaddr)
            return sock
        except OSError as e:
            last = e
            sock.close()
    raise last or OSError(f"could not connect to {host}")


class _CheckedHTTPConnection(http.client.HTTPConnection):
    def connect(self):
        self.sock = _connect_checked(self.host, self.port, self.timeout)


class _CheckedHTTPSConnection(http.client.HTTPSConnection):
    def connect(self):
        sock = _connect_checked(self.host, self.port, self.timeout)
        self.sock = ssl.create_default_context().wrap_socket(sock, server_hostname=self.host)


class _CheckedHTTP(urllib.request.HTTPHandler):
    def http_open(self, req):
        return self.do_open(_CheckedHTTPConnection, req)


class _CheckedHTTPS(urllib.request.HTTPSHandler):
    def https_open(self, req):
        return self.do_open(_CheckedHTTPSConnection, req)


class CheckedRedirects(urllib.request.HTTPRedirectHandler):
    """Every hop of a redirect chain is vetted like the first URL."""
    max_redirections = MAX_REDIRECTS

    def __init__(self, resolve=socket.getaddrinfo):
        self._resolve = resolve

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        check_url(newurl, self._resolve)        # WebRefused stops the chain
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def build_opener() -> urllib.request.OpenerDirector:
    """The opener used for real requests: no proxies, checked connections,
    checked redirects."""
    return urllib.request.build_opener(
        urllib.request.ProxyHandler({}), _CheckedHTTP(), _CheckedHTTPS(), CheckedRedirects())


# ── HTML to text ────────────────────────────────────────────────────

_SKIP = {"script", "style", "noscript", "svg", "template", "iframe", "head",
         "nav", "footer", "button", "select"}
_BLOCK = {"p", "div", "section", "article", "main", "header", "aside", "br", "hr", "tr",
          "table", "ul", "ol", "li", "h1", "h2", "h3", "h4", "h5", "h6", "pre",
          "blockquote", "dl", "dt", "dd", "figure", "figcaption"}
_VOID = {"br", "hr", "img", "input", "meta", "link", "area", "base", "col", "embed",
         "source", "track", "wbr"}


class _Text(HTMLParser):
    def __init__(self, base: str):
        super().__init__(convert_charrefs=True)
        self.base = base
        self.out: list[str] = []
        self.title = ""
        self._skip = 0
        self._in_title = False
        self._pre = 0
        self._href: list[str | None] = []

    def handle_starttag(self, tag, attrs):
        if tag == "title":
            self._in_title = True
            return
        if tag in _VOID and tag not in _BLOCK:
            return
        if tag in _SKIP:
            self._skip += 1
            return
        if self._skip:
            return
        if tag in _BLOCK:
            self.out.append("\n")
        if tag == "pre":
            self._pre += 1
        elif tag == "li":
            self.out.append("- ")
        elif tag in ("h1", "h2", "h3", "h4", "h5", "h6"):
            self.out.append("#" * int(tag[1]) + " ")
        elif tag == "a":
            href = dict(attrs).get("href") or ""
            full = urllib.parse.urljoin(self.base, href) if href else ""
            keep = full.startswith(("http://", "https://")) and not href.startswith("#")
            self._href.append(full if keep else None)
            if keep:
                self.out.append("[")

    def handle_endtag(self, tag):
        if tag == "title":
            self._in_title = False
            return
        if tag in _SKIP:
            self._skip = max(0, self._skip - 1)
            return
        if self._skip:
            return
        if tag == "pre":
            self._pre = max(0, self._pre - 1)
        elif tag == "a" and self._href:
            href = self._href.pop()
            if href:
                self.out.append(f"]({href})")
        if tag in _BLOCK:
            self.out.append("\n")

    def handle_data(self, data):
        if self._in_title:
            self.title += data
        elif not self._skip:
            self.out.append(data if self._pre else re.sub(r"\s+", " ", data))


def html_to_text(html: str, base: str = "") -> str:
    """Readable text from an HTML page: headings, paragraphs, lists and links
    (as ``[text](url)``); scripts, styles, navigation and forms are dropped."""
    p = _Text(base)
    try:
        p.feed(html)
        p.close()
    except Exception:  # noqa: BLE001 — keep whatever was parsed
        pass
    text = "".join(p.out)
    text = re.sub(r"\[\s*\]\([^)]*\)", "", text)            # links with no text (icons)
    # keep the indentation of code blocks, drop stray single spaces elsewhere
    lines = [ln.rstrip() if ln.startswith(("  ", "\t")) else ln.strip()
             for ln in text.split("\n")]
    text = re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()
    title = re.sub(r"\s+", " ", p.title).strip()
    if title and not text.startswith(f"# {title}"):
        text = f"# {title}\n\n{text}"
    return text


# ── fetch ───────────────────────────────────────────────────────────


def _read(resp, limit: int) -> tuple[bytes, bool]:
    data = resp.read(limit + 1)
    return data[:limit], len(data) > limit


def _charset(resp, data: bytes) -> str:
    try:
        cs = resp.headers.get_content_charset()
    except Exception:  # noqa: BLE001
        cs = None
    if not cs:
        m = re.search(rb'<meta[^>]+charset=["\']?([\w-]+)', data[:4096], re.IGNORECASE)
        cs = m.group(1).decode("ascii", "replace") if m else "utf-8"
    return cs


def _decode(resp, data: bytes) -> str:
    try:
        return data.decode(_charset(resp, data), "replace")
    except LookupError:
        return data.decode("utf-8", "replace")


def _why(e: Exception) -> str:
    if isinstance(e, urllib.error.HTTPError):
        return f"the site answered {e.code} {e.reason}"
    if isinstance(e, urllib.error.URLError):
        if isinstance(e.reason, WebRefused):
            return str(e.reason)
        return f"could not connect ({e.reason})"
    if isinstance(e, (TimeoutError, socket.timeout)):
        return "the site took too long to answer"
    return f"{type(e).__name__}: {e}"[:300]


def _open(url: str, opener, resolve, timeout: int, data: bytes | None = None,
          agent: str = USER_AGENT):
    check_url(url, resolve)
    req = urllib.request.Request(url, data=data, headers={
        "User-Agent": agent, "Accept": "text/html,text/plain,application/json;q=0.9,*/*;q=0.5",
        "Accept-Language": "en", "Accept-Encoding": "identity"})
    return (opener or build_opener()).open(req, timeout=timeout)


def fetch(url: str, *, max_chars: int = MAX_FETCH_CHARS, timeout: int = TIMEOUT,
          opener=None, resolve=socket.getaddrinfo) -> str:
    """Fetch a public http(s) page and return it as readable text. Never
    raises: a failure comes back as one line starting with ``Could not fetch``.

    ``opener`` and ``resolve`` exist for tests (no network there)."""
    url = (url or "").strip()
    if url and "://" not in url and not url.startswith(("/", ".")):
        url = "https://" + url                   # "example.com/docs" is clear enough
    try:
        resp = _open(url, opener, resolve, timeout)
        with resp:
            final = getattr(resp, "url", None) or url
            ctype = (resp.headers.get("Content-Type") or "").split(";")[0].strip().lower()
            if ctype and not (ctype.startswith("text/") or "json" in ctype or "xml" in ctype
                              or "javascript" in ctype):
                return (f"Could not fetch {url}: it is a {ctype} file, and web_fetch reads "
                        f"only text and HTML pages. Download it with bash (curl -O) instead.")
            data, cut = _read(resp, MAX_FETCH_BYTES)
            body = _decode(resp, data)
    except WebRefused as e:
        return f"Could not fetch {url or '(empty URL)'}: {e}"
    except Exception as e:  # noqa: BLE001 — a tool result, never an exception
        return f"Could not fetch {url}: {_why(e)}. Check the address or try another source."
    looks_html = "html" in ctype or (not ctype and "<html" in body[:2000].lower())
    text = html_to_text(body, final) if looks_html else body.strip()
    if not text:
        return f"Fetched {final}, but the page has no readable text (it may need JavaScript)."
    limit = max(500, min(int(max_chars or MAX_FETCH_CHARS), 100_000))
    if len(text) > limit:
        text = text[:limit] + f"\n… [page cut at {limit} of {len(text)} characters]"
    elif cut:
        text += f"\n… [page cut: only the first {MAX_FETCH_BYTES} bytes were read]"
    head = f"{final}\n" if final == url else f"{final} (redirected from {url})\n"
    return head + "\n" + text


# ── search ──────────────────────────────────────────────────────────


class _Results(HTMLParser):
    """DuckDuckGo's HTML results: ``a.result__a`` is the title and link,
    ``.result__snippet`` the summary that follows it."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.results: list[dict] = []
        self._field: str | None = None
        self._tag: str | None = None
        self._depth = 0

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        classes = (a.get("class") or "").split()
        if self._field:
            if tag == self._tag:
                self._depth += 1
            return
        if tag == "a" and "result__a" in classes:
            self.results.append({"title": "", "url": _target(a.get("href") or ""),
                                 "snippet": ""})
            self._field, self._tag, self._depth = "title", tag, 1
        elif "result__snippet" in classes and self.results:
            self._field, self._tag, self._depth = "snippet", tag, 1

    def handle_endtag(self, tag):
        if self._field and tag == self._tag:
            self._depth -= 1
            if self._depth == 0:
                self._field = None

    def handle_data(self, data):
        if self._field and self.results:
            self.results[-1][self._field] += data


def _target(href: str) -> str:
    """The real address behind DuckDuckGo's ``/l/?uddg=…`` redirect link."""
    if href.startswith("//"):
        href = "https:" + href
    parts = urllib.parse.urlsplit(href)
    if parts.path.startswith("/l/"):
        real = urllib.parse.parse_qs(parts.query).get("uddg")
        if real:
            return real[0]
    return href


def parse_results(html: str, limit: int = 8) -> list[dict]:
    p = _Results()
    try:
        p.feed(html)
        p.close()
    except Exception:  # noqa: BLE001
        pass
    out = []
    for r in p.results:
        title = re.sub(r"\s+", " ", r["title"]).strip()
        if not title or not r["url"].startswith(("http://", "https://")):
            continue
        if "duckduckgo.com/y.js" in r["url"]:        # an advertisement
            continue
        out.append({"title": title, "url": r["url"],
                    "snippet": re.sub(r"\s+", " ", r["snippet"]).strip()})
        if len(out) >= limit:
            break
    return out


def search(query: str, *, max_results: int = 8, timeout: int = TIMEOUT,
           opener=None, resolve=socket.getaddrinfo) -> str:
    """Search the web; returns numbered ``title / url / snippet`` entries.
    Never raises: a failure comes back as one line starting with ``Search failed``."""
    query = re.sub(r"\s+", " ", query or "").strip()
    if not query:
        return "Search failed: the query is empty. Pass a few words to search for."
    n = max(1, min(int(max_results or 8), 20))
    form = urllib.parse.urlencode({"q": query[:400]}).encode()
    try:
        resp = _open(SEARCH_URL, opener, resolve, timeout, form, SEARCH_USER_AGENT)
        with resp:
            data, _ = _read(resp, MAX_FETCH_BYTES)
            page = _decode(resp, data)
    except WebRefused as e:
        return f"Search failed: {e}"
    except Exception as e:  # noqa: BLE001 — a tool result, never an exception
        return (f"Search failed: {_why(e)}. Try again in a moment, or use web_fetch "
                f"on a page you already know.")
    results = parse_results(page, n)
    if not results:
        if "anomaly" in page or "challenge" in page.lower():
            return ("Search failed: the search service is asking for a human check right "
                    "now. Try again later, or use web_fetch on a page you already know.")
        return f"No results for '{query}'. Try fewer or different words."
    lines = []
    for i, r in enumerate(results, 1):
        lines.append(f"{i}. {r['title']}\n   {r['url']}" +
                     (f"\n   {r['snippet']}" if r["snippet"] else ""))
    return "\n".join(lines)
