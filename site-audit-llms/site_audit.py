"""Site Sitemap, llms.txt, Broken-Link & SEO/GEO Technical Audit engine using stdlib."""

from __future__ import annotations

import gzip
import io
import ipaddress
import json
import re
import socket
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor, as_completed
from html.parser import HTMLParser
from typing import Callable

USER_AGENT = 'WyzenLabsSiteAudit/0.1 (+https://apify.com/wyzenlabs)'
MAX_RESPONSE_BYTES = 1_500_000
MAX_DECOMPRESSED_BYTES = 10_000_000
MAX_URLS_LIMIT = 500
MAX_SITEMAP_DEPTH = 3


class _HtmlExtractor(HTMLParser):
    def __init__(self, base_url: str):
        super().__init__(convert_charrefs=True)
        self.base_url = base_url
        self.title = ''
        self.lang = ''
        self.meta_description = ''
        self.robots_meta = ''
        self.canonical_url = ''
        self.og: dict[str, str] = {}
        self.twitter_card = ''
        self.h1s: list[str] = []
        self.json_ld_types: list[str] = []
        self.links: list[str] = []
        self._in_title = False
        self._in_h1 = False
        self._in_json_ld = False
        self._in_svg = 0
        self._in_ignored = 0
        self._title_buf: list[str] = []
        self._h1_buf: list[str] = []
        self._json_ld_buf: list[str] = []
        self._text_parts: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        t = tag.lower()
        attr = {k.lower(): (v or '') for k, v in attrs}
        if t == 'html' and attr.get('lang'):
            self.lang = attr['lang'].strip()
        elif t == 'svg':
            self._in_svg += 1
        elif t == 'title' and self._in_svg == 0:
            self._in_title = True
            self._title_buf = []
        elif t == 'h1':
            self._in_h1 = True
            self._h1_buf = []
        elif t in {'script', 'style', 'noscript'}:
            self._in_ignored += 1
            if t == 'script' and attr.get('type', '').lower() == 'application/ld+json':
                self._in_json_ld = True
                self._json_ld_buf = []
        elif t == 'meta':
            name = attr.get('name', '').lower()
            prop = attr.get('property', '').lower()
            content = attr.get('content', '').strip()
            if name == 'description' and content:
                self.meta_description = content
            elif name == 'robots' and content:
                self.robots_meta = content
            elif name == 'twitter:card' and content:
                self.twitter_card = content
            elif prop.startswith('og:') and content:
                self.og[prop] = content
        elif t == 'link':
            rels = {r.lower() for r in attr.get('rel', '').split()}
            if 'canonical' in rels and attr.get('href'):
                self.canonical_url = urllib.parse.urljoin(self.base_url, attr['href'].strip())
        elif t == 'a' and attr.get('href'):
            href = attr['href'].strip()
            if href and not href.startswith(('#', 'mailto:', 'tel:', 'javascript:')):
                self.links.append(urllib.parse.urljoin(self.base_url, href))

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        if t == 'svg':
            self._in_svg = max(0, self._in_svg - 1)
        elif t == 'title' and self._in_title:
            if not self.title:
                self.title = ' '.join(''.join(self._title_buf).split())
            self._title_buf = []
            self._in_title = False
        elif t == 'h1' and self._in_h1:
            txt = ' '.join(''.join(self._h1_buf).split())
            if txt:
                self.h1s.append(txt)
            self._h1_buf = []
            self._in_h1 = False
        elif t in {'script', 'style', 'noscript'}:
            if t == 'script' and self._in_json_ld:
                self._parse_json_ld(''.join(self._json_ld_buf))
                self._json_ld_buf = []
                self._in_json_ld = False
            self._in_ignored = max(0, self._in_ignored - 1)

    def handle_data(self, data: str) -> None:
        if self._in_json_ld:
            self._json_ld_buf.append(data)
            return
        if self._in_svg > 0:
            return
        if self._in_title:
            self._title_buf.append(data)
        if self._in_h1:
            self._h1_buf.append(data)
        if not self._in_title and not self._in_h1 and self._in_ignored == 0:
            self._text_parts.append(data)

    def _parse_json_ld(self, raw: str) -> None:
        try:
            obj = json.loads(raw)
        except Exception:
            return
        nodes = obj if isinstance(obj, list) else [obj]
        for node in nodes:
            if isinstance(node, dict):
                if '@type' in node:
                    val = node['@type']
                    self.json_ld_types.extend(val if isinstance(val, list) else [str(val)])
                for item in node.get('@graph', []) if isinstance(node.get('@graph'), list) else []:
                    if isinstance(item, dict) and '@type' in item:
                        val = item['@type']
                        self.json_ld_types.extend(val if isinstance(val, list) else [str(val)])

    def word_count(self) -> int:
        return len(re.findall(r'\b\w+\b', ' '.join(self._text_parts)))


def _is_global_ip(ip: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        return ip.ipv4_mapped.is_global
    return ip.is_global


def _validate_public_url(url: str) -> None:
    parts = urllib.parse.urlsplit(url)
    scheme = parts.scheme.lower()
    host = parts.hostname
    if scheme not in {'http', 'https'} or not host:
        raise ValueError(f'Blocked disallowed URL scheme or host: {url}')
    clean = host.strip().strip('[]').rstrip('.')
    if not clean or clean.lower() == 'localhost' or clean.lower().endswith('.localhost'):
        raise ValueError(f'Blocked non-public host: {host}')
    try:
        ip = ipaddress.ip_address(clean)
    except ValueError:
        ip = None
    if ip is not None:
        if not _is_global_ip(ip):
            raise ValueError(f'Blocked non-global IP: {ip}')
        return
    port = parts.port or (443 if scheme == 'https' else 80)
    infos = socket.getaddrinfo(clean, port, type=socket.SOCK_STREAM)
    if not infos:
        raise ValueError(f'Host did not resolve: {clean}')
    for info in infos:
        resolved_ip = ipaddress.ip_address(info[4][0].split('%', 1)[0])
        if not _is_global_ip(resolved_ip):
            raise ValueError(f'Blocked non-global IP for {clean}: {resolved_ip}')


class _SafeRedirectHandler(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        resolved = urllib.parse.urljoin(req.full_url, newurl)
        _validate_public_url(resolved)
        return super().redirect_request(req, fp, code, msg, headers, resolved)


def _default_fetch(url: str, *, method: str = 'GET', timeout: float = 10.0) -> tuple[int, str, dict, bytes, float]:
    t0 = time.monotonic()
    req = urllib.request.Request(url, headers={'User-Agent': USER_AGENT, 'Accept': 'text/html,application/xml,text/plain,*/*'}, method=method)
    try:
        _validate_public_url(url)
        opener = urllib.request.build_opener(_SafeRedirectHandler())
        with opener.open(req, timeout=timeout) as resp:
            body = b'' if method == 'HEAD' else resp.read(MAX_RESPONSE_BYTES)
            return resp.status, resp.geturl() or url, {k.lower(): v for k, v in resp.headers.items()}, body, round((time.monotonic() - t0) * 1000, 1)
    except urllib.error.HTTPError as e:
        return e.code, e.geturl() or url, {k.lower(): v for k, v in (e.headers or {}).items()}, b'', round((time.monotonic() - t0) * 1000, 1)
    except Exception:
        return 0, url, {}, b'', round((time.monotonic() - t0) * 1000, 1)


def parse_sitemap_urls(xml_bytes: bytes) -> tuple[list[str], list[str]]:
    """Return (sub_sitemaps, page_urls) from XML or gzipped XML sitemap."""
    if xml_bytes[:2] == b'\x1f\x8b':
        with gzip.GzipFile(fileobj=io.BytesIO(xml_bytes)) as gz:
            xml_bytes = gz.read(MAX_DECOMPRESSED_BYTES + 1)
        if len(xml_bytes) > MAX_DECOMPRESSED_BYTES:
            raise ValueError(f'Decompressed sitemap exceeded {MAX_DECOMPRESSED_BYTES} bytes')
    root = ET.fromstring(xml_bytes)
    tag = root.tag.split('}')[-1].lower()
    locs = [
        el.text.strip()
        for el in root.iter()
        if el.tag.split('}')[-1].lower() == 'loc' and el.text and el.text.strip()
    ]
    if tag == 'sitemapindex':
        return locs, []
    return [], locs


def _is_valid_text_file(status: int, headers: dict, body: bytes) -> bool:
    if status != 200 or not body.strip():
        return False
    ctype = (headers.get('content-type') or '').lower()
    if 'html' in ctype:
        return False
    head = body.lstrip()[:64].lower()
    return not head.startswith((b'<!doctype html', b'<html'))


def inspect_site_root(origin: str, *, fetcher: Callable[..., tuple[int, str, dict, bytes, float]] = _default_fetch) -> dict:
    """Check robots.txt, llms.txt, llms-full.txt, and discover sitemap URLs."""
    robots_url = f'{origin}/robots.txt'
    r_code, _, r_hdrs, r_body, _ = fetcher(robots_url)
    has_robots = _is_valid_text_file(r_code, r_hdrs, r_body)
    robots_text = r_body.decode('utf-8', 'ignore') if has_robots else ''
    sitemap_hints = re.findall(r'(?im)^sitemap:\s*(\S+)', robots_text)

    llms_code, _, llms_hdrs, llms_body, _ = fetcher(f'{origin}/llms.txt')
    llms_full_code, _, llms_full_hdrs, llms_full_body, _ = fetcher(f'{origin}/llms-full.txt')
    has_llms = _is_valid_text_file(llms_code, llms_hdrs, llms_body)
    has_llms_full = _is_valid_text_file(llms_full_code, llms_full_hdrs, llms_full_body)

    sitemap_candidates = list(dict.fromkeys(sitemap_hints + [f'{origin}/sitemap.xml', f'{origin}/sitemap_index.xml']))
    discovered_urls: list[str] = []
    seen_sitemaps: set[str] = set()
    queue = [(u, 0) for u in sitemap_candidates if urllib.parse.urlsplit(u).scheme.lower() in {'http', 'https'}]

    while queue and len(discovered_urls) < MAX_URLS_LIMIT:
        sm_url, depth = queue.pop(0)
        if sm_url in seen_sitemaps or depth > MAX_SITEMAP_DEPTH:
            continue
        if urllib.parse.urlsplit(sm_url).scheme.lower() not in {'http', 'https'}:
            continue
        seen_sitemaps.add(sm_url)
        code, _, _, body, _ = fetcher(sm_url)
        if code != 200 or not body:
            continue
        try:
            subs, pages = parse_sitemap_urls(body)
        except Exception:
            continue
        for sub in subs[:10]:
            if urllib.parse.urlsplit(sub).scheme.lower() in {'http', 'https'}:
                queue.append((sub, depth + 1))
        for p in pages:
            if urllib.parse.urlsplit(p).scheme.lower() not in {'http', 'https'}:
                continue
            if p not in discovered_urls:
                discovered_urls.append(p)
                if len(discovered_urls) >= MAX_URLS_LIMIT:
                    break

    return {
        'origin': origin,
        'hasRobotsTxt': has_robots,
        'hasLlmsTxt': has_llms,
        'llmsTxtBytes': len(llms_body) if has_llms else 0,
        'hasLlmsFullTxt': has_llms_full,
        'sitemapCount': len(discovered_urls),
        'sitemapUrls': discovered_urls,
    }


def audit_url(
    url: str,
    *,
    site_meta: dict | None = None,
    check_broken_links: bool = True,
    max_links_to_check: int = 15,
    fetcher: Callable[..., tuple[int, str, dict, bytes, float]] = _default_fetch,
) -> dict:
    status, final_url, hdrs, body, ms = fetcher(url)
    ctype = hdrs.get('content-type', '')
    site = site_meta or {}

    base = {
        'url': url,
        'finalUrl': final_url,
        'httpStatus': status,
        'responseTimeMs': ms,
        'contentType': ctype,
        'contentBytes': len(body),
        'hasRobotsTxt': bool(site.get('hasRobotsTxt')),
        'hasLlmsTxt': bool(site.get('hasLlmsTxt')),
        'hasLlmsFullTxt': bool(site.get('hasLlmsFullTxt')),
        'sitemapUrlsDiscovered': int(site.get('sitemapCount', 0)),
    }

    if status == 0 or status >= 400 or ('html' not in ctype.lower() and not body.lstrip().startswith((b'<!', b'<html', b'<HTML'))):
        return {**base, 'seoGeoScore': 0 if status >= 400 or status == 0 else 50}

    parser = _HtmlExtractor(final_url)
    parser.feed(body.decode('utf-8', 'ignore'))

    host = urllib.parse.urlsplit(final_url).netloc.lower()
    unique_links = list(dict.fromkeys(
        u for u in parser.links if urllib.parse.urlsplit(u).scheme.lower() in {'http', 'https'}
    ))
    internal = [u for u in unique_links if urllib.parse.urlsplit(u).netloc.lower() == host]
    external = [u for u in unique_links if urllib.parse.urlsplit(u).netloc.lower() != host]

    broken: list[dict] = []
    sample: list[str] = []
    if check_broken_links and unique_links:
        sample = unique_links[:max(0, min(max_links_to_check, 30))]
        for link in sample:
            l_code, _, _, _, _ = fetcher(link, method='HEAD', timeout=6.0)
            if l_code in {400, 403, 405, 501}:
                l_code, _, _, _, _ = fetcher(link, method='GET', timeout=6.0)
            if l_code == 0 or l_code >= 400:
                broken.append({'url': link, 'status': l_code})

    score = 0
    if 200 <= status < 300:
        score += 20
    if parser.title:
        score += 15
    if parser.meta_description:
        score += 15
    if parser.canonical_url:
        score += 10
    if len(parser.h1s) == 1:
        score += 10
    if parser.json_ld_types:
        score += 15
    if site.get('hasLlmsTxt'):
        score += 10
    if not broken:
        score += 5

    return {
        **base,
        'lang': parser.lang,
        'title': parser.title,
        'titleLength': len(parser.title),
        'metaDescription': parser.meta_description,
        'metaDescriptionLength': len(parser.meta_description),
        'canonicalUrl': parser.canonical_url,
        'robotsMeta': parser.robots_meta,
        'h1Count': len(parser.h1s),
        'h1Texts': parser.h1s[:5],
        'wordCount': parser.word_count(),
        'ogTitle': parser.og.get('og:title', ''),
        'ogImage': parser.og.get('og:image', ''),
        'twitterCard': parser.twitter_card,
        'jsonLdTypes': sorted(set(parser.json_ld_types)),
        'internalLinksCount': len(internal),
        'externalLinksCount': len(external),
        'brokenLinksChecked': len(sample),
        'brokenLinksCount': len(broken),
        'brokenLinks': broken,
        'seoGeoScore': min(100, score),
    }


def run_audit(
    start_urls: list[str],
    *,
    discover_from_sitemap: bool = True,
    check_broken_links: bool = True,
    max_urls: int = 50,
    concurrency: int = 6,
    fetcher: Callable[..., tuple[int, str, dict, bytes, float]] = _default_fetch,
) -> list[dict]:
    cap = max(1, min(int(max_urls or 50), MAX_URLS_LIMIT))
    targets: list[tuple[str, dict]] = []
    seen_urls: set[str] = set()
    site_cache: dict[str, dict] = {}

    for raw in start_urls or ():
        u = (raw or '').strip()
        if not u:
            continue
        if '://' not in u:
            u = 'https://' + u
        parts = urllib.parse.urlsplit(u)
        if parts.scheme.lower() not in {'http', 'https'} or not parts.netloc:
            continue
        origin = f'{parts.scheme.lower()}://{parts.netloc}'
        if origin not in site_cache:
            site_cache[origin] = inspect_site_root(origin, fetcher=fetcher)
        site_meta = site_cache[origin]

        if u not in seen_urls and len(targets) < cap:
            seen_urls.add(u)
            targets.append((u, site_meta))
        if discover_from_sitemap:
            for sm_u in site_meta.get('sitemapUrls', []):
                if sm_u not in seen_urls and len(targets) < cap:
                    seen_urls.add(sm_u)
                    targets.append((sm_u, site_meta))

    ordered: dict[str, dict] = {}
    workers = max(1, min(int(concurrency or 6), 12))
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futs = {
            pool.submit(audit_url, u, site_meta=meta, check_broken_links=check_broken_links, fetcher=fetcher): u
            for u, meta in targets
        }
        for fut in as_completed(futs):
            u = futs[fut]
            try:
                ordered[u] = fut.result()
            except Exception as exc:
                ordered[u] = {'url': u, 'httpStatus': 0, 'error': str(exc)[:160]}
    return [ordered[u] for u, _ in targets]
