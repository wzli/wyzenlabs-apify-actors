"""Zero-browser website contacts, social links, JSON-LD, and tech-stack enricher."""

from __future__ import annotations

import html
import json
import re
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
    'Google Analytics 4': ('gtag/js?id=G-', 'G-'),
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


def normalize_url(raw: str) -> str | None:
    s = raw.strip()
    if not s:
        return None
    if not s.startswith(('http://', 'https://')):
        s = 'https://' + s
    p = urllib.parse.urlparse(s)
    if p.scheme not in {'http', 'https'} or not p.netloc or '.' not in p.netloc:
        return None
    return urllib.parse.urlunparse((p.scheme, p.netloc.lower(), p.path or '/', '', p.query, ''))


def _default_fetch(url: str) -> tuple[int, dict[str, str], str]:
    req = urllib.request.Request(url, headers={'User-Agent': USER_AGENT, 'Accept': 'text/html,application/xhtml+xml'})
    try:
        with urllib.request.urlopen(req, timeout=12) as resp:
            hdrs = {k.lower(): v for k, v in resp.headers.items()}
            body = resp.read(MAX_BYTES).decode('utf-8', 'ignore')
            return resp.status, hdrs, body
    except urllib.error.HTTPError as exc:
        hdrs = {k.lower(): v for k, v in (exc.headers.items() if exc.headers else [])}
        body = exc.read(MAX_BYTES).decode('utf-8', 'ignore') if exc.fp else ''
        return exc.code, hdrs, body


def extract_emails(text: str) -> list[str]:
    found = set()
    for m in EMAIL_RE.findall(html.unescape(text)):
        low = m.lower()
        if any(low.endswith(ext) for ext in IGNORE_EMAIL_EXTS):
            continue
        dom = low.split('@', 1)[1]
        if dom in IGNORE_EMAIL_DOMAINS or '..' in dom:
            continue
        found.add(low)
    for user, host, tld in OBFUSCATED_EMAIL_RE.findall(text):
        cand = f'{user}@{host}.{tld}'.lower()
        if not any(cand.endswith(ext) for ext in IGNORE_EMAIL_EXTS):
            found.add(cand)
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
        if any(n in body for n in needles):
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
    fetcher: Callable[[str], tuple[int, dict[str, str], str]] = _default_fetch,
) -> dict:
    url = normalize_url(raw_url)
    if not url:
        return {'input': raw_url, 'error': 'invalid_url'}

    parsed = urllib.parse.urlparse(url)
    domain = parsed.netloc
    try:
        status, hdrs, body = fetcher(url)
    except Exception as exc:
        return {'url': url, 'domain': domain, 'statusCode': None, 'error': str(exc)[:180]}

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
                cand_url = urllib.parse.urljoin(url, href)
                if urllib.parse.urlparse(cand_url).netloc == domain:
                    try:
                        c_stat, _, c_body = fetcher(cand_url)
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
