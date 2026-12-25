"""Zero-browser website contacts, social links, JSON-LD, and tech-stack enricher."""

from __future__ import annotations

import html
import ipaddress
import json
import re
import socket
import urllib.error
import urllib.parse
import urllib.request
from typing import Callable

MAX_BYTES = 1_500_000
MAX_URLS_LIMIT = 500
USER_AGENT = 'WyzenLabsWebEnricher/0.1 (+https://wyzenlabs.com)'

EMAIL_RE = re.compile(r'\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,12}\b')
OBFUSCATED_EMAIL_RE = re.compile(r'\b([A-Za-z0-9._%+-]+)\s*(?:\[at\]|\(at\))\s*([A-Za-z0-9.-]+)\s*(?:\[dot\]|\(dot\)|\.)\s*([A-Za-z]{2,10})\b', re.I)
PHONE_RE = re.compile(r'(?:\+1[\s.-]?\(?\d{3}\)?[\s.-]?|\(\d{3}\)[\s.-]?)\d{3}[\s.-]?\d{4}')
TITLE_RE = re.compile(r'<title[^>]*>(.*?)</title>', re.I | re.S)
LINK_RE = re.compile(r'<a\s[^>]*href=["\']([^"\']+)["\']', re.I)
LD_JSON_RE = re.compile(r'<script[^>]+type=["\']application/ld\+json["\'][^>]*>(.*?)</script>', re.I | re.S)

GA4_RE = re.compile(r'gtag/js\?id=G-[A-Z0-9]{6,12}|["\']G-[A-Z0-9]{8,12}["\']')
IGNORE_EMAIL_EXTS = ('.png', '.jpg', '.jpeg', '.gif', '.webp', '.svg', '.css', '.js', '.woff', '.woff2')
IGNORE_EMAIL_DOMAINS = ('example.com', 'example.org', 'sentry.io', 'wixpress.com', 'yourdomain.com', 'domain.com')

TECH_SIGNATURES: dict[str, tuple[str, ...]] = {
    'Shopify': ('cdn.shopify.com', 'shopify-section', 'window.Shopify'),
    'WooCommerce': ('woocommerce', 'wc-ajax='),
    'WordPress': ('wp-content/', 'wp-includes/', 'name="generator" content="WordPress'),
    'Webflow': ('website-files.com', 'data-wf-site', 'webflow.js'),
    'Wix': ('static.wixstatic.com', 'wix-warmup-data'),
    'Squarespace': ('static1.squarespace.com', 'squarespace-cdn'),
    'Magento': ('mage/cookies', 'Magento_'),
    'BigCommerce': ('bigcommerce.com', 'stencil-utils'),
    'Next.js': ('/_next/static', '__NEXT_DATA__'),
    'Nuxt': ('/_nuxt/', '__NUXT__'),
    'Astro': ('astro-island', 'data-astro-'),
    'React': ('data-reactroot', '__reactFiber'),
    'Stripe': ('js.stripe.com', 'checkout.stripe.com'),
    'PayPal': ('paypal.com/sdk', 'paypalobjects.com'),
    'Adyen': ('checkoutshopper', 'adyen.com'),
    'Klarna': ('x.klarnacdn.net', 'klarna-payments'),
    'Google Analytics 4': ('gtag/js?id=G-',),
    'Google Tag Manager': ('googletagmanager.com/gtm.js', 'GTM-'),
    'Meta Pixel': ('connect.facebook.net/en_US/fbevents.js', 'fbq('),
    'HubSpot': ('js.hs-scripts.com', 'hsforms.net'),
    'Intercom': ('widget.intercom.io', 'intercomSettings'),
    'Zendesk': ('static.zdassets.com', 'zE('),
    'Crisp': ('client.crisp.chat', '$crisp'),
    'Segment': ('cdn.segment.com/analytics.js',),
    'Mixpanel': ('cdn.mxpnl.com', 'mixpanel.init'),
    'PostHog': ('app.posthog.com', 'us.i.posthog.com', 'posthog.init'),
    'Sentry': ('browser.sentry-cdn.com', 'sentry.io'),
    'Klaviyo': ('static.klaviyo.com', 'klaviyo.com/onsite'),
}

SOCIAL_HOSTS = {
    'linkedin': ('linkedin.com/company/', 'linkedin.com/in/'),
    'x_twitter': ('x.com/', 'twitter.com/'),
    'github': ('github.com/',),
    'youtube': ('youtube.com/', 'youtu.be/'),
    'instagram': ('instagram.com/',),
    'facebook': ('facebook.com/',),
}


def _is_global_ip(ip: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        return ip.ipv4_mapped.is_global
    return ip.is_global


def _validate_host_literal(host: str) -> None:
    clean = (host or '').strip().strip('[]').rstrip('.')
    if not clean or clean.lower() == 'localhost' or clean.lower().endswith('.localhost'):
        raise ValueError(f'Blocked non-public host: {host}')
    try:
        ip = ipaddress.ip_address(clean)
    except ValueError:
        return
    if not _is_global_ip(ip):
        raise ValueError(f'Blocked non-global IP: {ip}')


def _validate_public_url(url: str) -> None:
    parts = urllib.parse.urlsplit(url)
    scheme = parts.scheme.lower()
    if scheme not in {'http', 'https'} or not parts.hostname:
        raise ValueError(f'Blocked disallowed URL scheme or host: {url}')
    _validate_host_literal(parts.hostname)
    clean = parts.hostname.strip().strip('[]').rstrip('.')
    try:
        ipaddress.ip_address(clean)
        return
    except ValueError:
        pass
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


def normalize_url(raw: str) -> str | None:
    s = raw.strip()
    if not s:
        return None
    if '://' not in s:
        s = 'https://' + s
    p = urllib.parse.urlparse(s)
    if p.scheme.lower() not in {'http', 'https'} or not p.hostname or '.' not in p.netloc:
        return None
    try:
        _validate_host_literal(p.hostname)
    except ValueError:
        return None
    return urllib.parse.urlunparse((p.scheme.lower(), p.netloc.lower(), p.path or '/', '', p.query, ''))


def _default_fetch(url: str) -> tuple[int, str, dict[str, str], str]:
    _validate_public_url(url)
    req = urllib.request.Request(url, headers={'User-Agent': USER_AGENT, 'Accept': 'text/html,application/xhtml+xml'})
    opener = urllib.request.build_opener(_SafeRedirectHandler())
    try:
        with opener.open(req, timeout=12) as resp:
            hdrs = {k.lower(): v for k, v in resp.headers.items()}
            body = resp.read(MAX_BYTES).decode('utf-8', 'ignore')
            return resp.status, resp.geturl() or url, hdrs, body
    except urllib.error.HTTPError as exc:
        hdrs = {k.lower(): v for k, v in (exc.headers.items() if exc.headers else [])}
        body = exc.read(MAX_BYTES).decode('utf-8', 'ignore') if exc.fp else ''
        return exc.code, exc.geturl() or url, hdrs, body


def _unpack_fetch(res: tuple, fallback_url: str) -> tuple[int, str, dict[str, str], str]:
    if len(res) == 4:
        status, final_url, hdrs, body = res
        return status, final_url or fallback_url, hdrs, body
    status, hdrs, body = res
    return status, fallback_url, hdrs, body


def extract_emails(text: str) -> list[str]:
    decoded = html.unescape(text)
    candidates = list(EMAIL_RE.findall(decoded))
    candidates.extend(f'{user}@{host}.{tld}' for user, host, tld in OBFUSCATED_EMAIL_RE.findall(decoded))
    found = set()
    for m in candidates:
        low = m.lower()
        if any(low.endswith(ext) for ext in IGNORE_EMAIL_EXTS):
            continue
        dom = low.split('@', 1)[1]
        if dom in IGNORE_EMAIL_DOMAINS or '..' in dom:
            continue
        found.add(low)
    return sorted(found)[:15]


def detect_tech_stack(body: str, headers: dict[str, str]) -> list[str]:
    detected: list[str] = []
    srv = (headers.get('server') or '').lower()
    powered = (headers.get('x-powered-by') or '').lower()
    if 'cloudflare' in srv or 'cf-ray' in headers:
        detected.append('Cloudflare')
    if 'vercel' in srv or 'x-vercel-id' in headers:
        detected.append('Vercel')
    if 'netlify' in srv or 'x-nf-request-id' in headers:
        detected.append('Netlify')
    if 'cloudfront' in (headers.get('via') or '').lower() or 'x-amz-cf-id' in headers:
        detected.append('AWS CloudFront')
    if 'fastly' in (headers.get('via') or '').lower() or 'x-served-by' in headers:
        detected.append('Fastly')
    if 'express' in powered:
        detected.append('Express')
    if 'php' in powered:
        detected.append('PHP')

    for name, needles in TECH_SIGNATURES.items():
        if name == 'Google Analytics 4':
            if GA4_RE.search(body):
                detected.append(name)
        elif any(n in body for n in needles):
            detected.append(name)
    return sorted(set(detected))


def extract_socials(links: list[str]) -> dict[str, str]:
    socials: dict[str, str] = {}
    for href in links:
        low = href.lower()
        for key, patterns in SOCIAL_HOSTS.items():
            if key not in socials and any(pat in low for pat in patterns):
                socials[key] = href.split('?', 1)[0]
    return socials


def extract_org_jsonld(body: str) -> dict:
    for raw_block in LD_JSON_RE.findall(body):
        try:
            obj = json.loads(raw_block.strip())
        except Exception:
            continue
        items = obj if isinstance(obj, list) else (obj.get('@graph') if isinstance(obj, dict) and isinstance(obj.get('@graph'), list) else [obj])
        for it in items:
            if not isinstance(it, dict):
                continue
            t = str(it.get('@type') or '').lower()
            if 'organization' in t or 'localbusiness' in t or 'corporation' in t:
                return {'name': str(it.get('name') or ''), 'sameAs': it.get('sameAs') if isinstance(it.get('sameAs'), list) else []}
    return {}


def enrich_website(
    raw_url: str,
    *,
    crawl_contact_page: bool = True,
    fetcher: Callable[[str], tuple] = _default_fetch,
) -> dict:
    url = normalize_url(raw_url)
    if not url:
        return {'input': raw_url, 'error': 'invalid_url'}

    parsed = urllib.parse.urlparse(url)
    domain = parsed.netloc
    try:
        status, final_url, hdrs, body = _unpack_fetch(fetcher(url), url)
    except Exception as exc:
        return {'url': url, 'domain': domain, 'statusCode': None, 'error': str(exc)[:180]}
    final_domain = urllib.parse.urlparse(final_url).netloc.lower() or domain

    title_m = TITLE_RE.search(body)
    title = html.unescape(re.sub(r'\s+', ' ', title_m.group(1)).strip())[:160] if title_m else ''
    hrefs = LINK_RE.findall(body)
    emails = extract_emails(body)
    phones = sorted({re.sub(r'^(tel:|href="tel:)', '', p).strip() for p in PHONE_RE.findall(body)})[:10]
    socials = extract_socials(hrefs)
    tech = detect_tech_stack(body, hdrs)
    org = extract_org_jsonld(body)

    contact_page_used = ''
    if crawl_contact_page and not emails and status < 400:
        for href in hrefs:
            low = href.lower()
            if any(k in low for k in ('/contact', 'contact-us', '/about')):
                cand_url = urllib.parse.urljoin(final_url, href)
                cand_parsed = urllib.parse.urlparse(cand_url)
                if cand_parsed.scheme.lower() in {'http', 'https'} and cand_parsed.netloc.lower() == final_domain:
                    try:
                        c_stat, _, _, c_body = _unpack_fetch(fetcher(cand_url), cand_url)
                        if c_stat < 400:
                            contact_page_used = cand_url
                            emails = extract_emails(c_body)
                            if not phones:
                                phones = sorted({re.sub(r'^(tel:|href="tel:)', '', p).strip() for p in PHONE_RE.findall(c_body)})[:10]
                            break
                    except Exception:
                        pass

    return {
        'url': url,
        'domain': domain,
        'statusCode': status,
        'title': title,
        'companyName': org.get('name', ''),
        'emails': emails,
        'phones': phones,
        'socialLinks': socials,
        'techStack': tech,
        'contactPageCrawled': contact_page_used,
    }
