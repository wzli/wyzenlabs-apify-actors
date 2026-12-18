"""Domain RDAP, DNS-over-HTTPS, Email-Auth (SPF/DMARC/MX), and TLS/HTTP inspector using stdlib."""

from __future__ import annotations

import json
import re
import socket
import ssl
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from typing import Callable

RDAP_BASE = 'https://rdap.org/domain/'
DOH_BASE = 'https://cloudflare-dns.com/dns-query'
USER_AGENT = 'WyzenLabsDomainIntel/0.1 (+https://apify.com/wyzenlabs)'
MAX_DOMAINS = 500
DOMAIN_RE = re.compile(r'^(?=.{1,253}$)(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}$')


def normalize_domain(raw: str) -> str | None:
    s = (raw or '').strip().lower()
    if not s:
        return None
    if '://' in s:
        s = urllib.parse.urlsplit(s).netloc
    else:
        s = s.split('/')[0]
    s = s.split('@')[-1].split(':')[0].strip('.')
    if s.startswith('www.'):
        s = s[4:]
    return s if DOMAIN_RE.fullmatch(s) else None


def expand_targets(domains: list[str], name_prefixes: list[str], tlds: list[str], max_items: int = MAX_DOMAINS) -> list[str]:
    cap = max(1, min(int(max_items or MAX_DOMAINS), MAX_DOMAINS))
    seen: set[str] = set()
    ordered: list[str] = []

    def add(raw: str) -> None:
        if len(ordered) >= cap:
            return
        d = normalize_domain(raw)
        if d and d not in seen:
            seen.add(d)
            ordered.append(d)

    for raw in domains or ():
        add(raw)
    clean_tlds = [t.strip().lstrip('.').lower() for t in (tlds or ()) if t and t.strip()]
    for prefix in name_prefixes or ():
        p = re.sub(r'[^a-z0-9-]', '', prefix.strip().lower())
        if not p:
            continue
        for tld in clean_tlds:
            add(f'{p}.{tld}')
    return ordered


def _parse_iso_days(ts: str) -> int | None:
    if not ts:
        return None
    try:
        dt = datetime.fromisoformat(ts.replace('Z', '+00:00'))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return int((dt - datetime.now(timezone.utc)).total_seconds() // 86400)
    except ValueError:
        return None


def parse_rdap(payload: dict) -> dict:
    events = {e.get('eventAction'): e.get('eventDate', '') for e in payload.get('events', []) if e.get('eventAction')}
    registrar = ''
    for ent in payload.get('entities', []):
        if 'registrar' in (ent.get('roles') or []):
            vcard = ent.get('vcardArray') or []
            if len(vcard) == 2:
                for row in vcard[1]:
                    if len(row) >= 4 and row[0] == 'fn':
                        registrar = str(row[3])
                        break
            if not registrar:
                registrar = str(ent.get('handle') or '')
            if registrar:
                break
    nameservers = sorted({
        str(ns.get('ldhName', '')).lower().rstrip('.')
        for ns in payload.get('nameservers', [])
        if ns.get('ldhName')
    })
    exp = events.get('expiration', '')
    return {
        'registrationStatus': 'registered',
        'registrar': registrar,
        'createdAt': events.get('registration', ''),
        'updatedAt': events.get('last changed', ''),
        'expiresAt': exp,
        'daysUntilExpiry': _parse_iso_days(exp),
        'eppStatuses': payload.get('status') or [],
        'rdapNameservers': nameservers,
    }


def detect_email_provider(mx_hosts: list[str]) -> str:
    joined = ' '.join(mx_hosts).lower()
    if 'google.com' in joined or 'googlemail.com' in joined:
        return 'Google Workspace'
    if 'outlook.com' in joined or 'protection.outlook.com' in joined:
        return 'Microsoft 365'
    if 'protonmail.ch' in joined or 'proton.me' in joined:
        return 'Proton Mail'
    if 'zoho.' in joined:
        return 'Zoho Mail'
    if 'fastmail.com' in joined:
        return 'Fastmail'
    if 'mx.cloudflare.net' in joined:
        return 'Cloudflare Email Routing'
    if 'pphosted.com' in joined:
        return 'Proofpoint'
    if 'mimecast.com' in joined:
        return 'Mimecast'
    if 'amazonses.com' in joined:
        return 'Amazon SES'
    return 'Other / Custom' if mx_hosts else 'None'


def detect_dns_provider(ns_hosts: list[str]) -> str:
    joined = ' '.join(ns_hosts).lower()
    if 'cloudflare.com' in joined:
        return 'Cloudflare'
    if 'awsdns' in joined:
        return 'AWS Route 53'
    if 'googledomains.com' in joined or 'ns-cloud' in joined:
        return 'Google Cloud DNS'
    if 'domaincontrol.com' in joined:
        return 'GoDaddy'
    if 'registrar-servers.com' in joined:
        return 'Namecheap'
    if 'digitalocean.com' in joined:
        return 'DigitalOcean'
    if 'vercel-dns.com' in joined:
        return 'Vercel'
    return 'Other / Custom' if ns_hosts else 'None'


def parse_email_auth(mx_records: list[str], txt_records: list[str], dmarc_records: list[str], bimi_records: list[str]) -> dict:
    clean_mx = [r.split()[-1].rstrip('.').lower() for r in mx_records if r.strip()]
    clean_txt = [r.strip('"').replace('" "', '') for r in txt_records]
    spf_list = [t for t in clean_txt if t.lower().startswith('v=spf1')]
    spf = spf_list[0] if spf_list else ''
    spf_policy = 'none'
    if spf:
        if ' -all' in spf.lower():
            spf_policy = 'hardfail'
        elif ' ~all' in spf.lower():
            spf_policy = 'softfail'
        elif ' ?all' in spf.lower():
            spf_policy = 'neutral'
        elif ' +all' in spf.lower():
            spf_policy = 'permissive'
        else:
            spf_policy = 'unspecified'

    clean_dmarc = [r.strip('"').replace('" "', '') for r in dmarc_records if 'v=dmarc1' in r.lower()]
    dmarc = clean_dmarc[0] if clean_dmarc else ''
    p_match = re.search(r'\bp\s*=\s*(none|quarantine|reject)\b', dmarc, re.I)
    rua_match = re.search(r'\brua\s*=\s*([^;\s]+)', dmarc, re.I)
    dmarc_policy = p_match.group(1).lower() if p_match else ('present' if dmarc else 'missing')

    has_bimi = any('v=bimi1' in r.lower() for r in bimi_records)

    score = 0
    if clean_mx:
        score += 20
    if spf:
        score += 25 if spf_policy in {'hardfail', 'softfail'} else 10
    if dmarc:
        score += {'reject': 45, 'quarantine': 35, 'none': 15}.get(dmarc_policy, 10)
    if has_bimi:
        score += 10

    return {
        'mxRecords': clean_mx,
        'emailProvider': detect_email_provider(clean_mx),
        'hasSpf': bool(spf),
        'spfPolicy': spf_policy,
        'spfRecord': spf,
        'hasDmarc': bool(dmarc),
        'dmarcPolicy': dmarc_policy,
        'dmarcRua': rua_match.group(1) if rua_match else '',
        'dmarcRecord': dmarc,
        'hasBimi': has_bimi,
        'emailSecurityScore': min(100, score),
    }


def _http_get(url: str, *, accept: str = 'application/json', timeout: float = 8.0) -> tuple[int, dict, bytes]:
    req = urllib.request.Request(url, headers={'User-Agent': USER_AGENT, 'Accept': accept})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, dict(resp.headers), resp.read(250_000)
    except urllib.error.HTTPError as e:
        return e.code, dict(e.headers or {}), e.read(50_000)


def _doh_lookup(name: str, rtype: str) -> list[str]:
    url = f'{DOH_BASE}?{urllib.parse.urlencode({"name": name, "type": rtype})}'
    status, _, raw = _http_get(url, accept='application/dns-json', timeout=6.0)
    if status != 200:
        return []
    data = json.loads(raw.decode('utf-8', 'ignore'))
    return [str(ans.get('data', '')).strip() for ans in data.get('Answer', []) if ans.get('data')]


def _inspect_tls(domain: str, timeout: float = 6.0) -> dict:
    ctx = ssl.create_default_context()
    try:
        with socket.create_connection((domain, 443), timeout=timeout) as sock:
            with ctx.wrap_socket(sock, server_hostname=domain) as ssock:
                cert = ssock.getpeercert() or {}
        issuer_parts = dict(x[0] for x in cert.get('issuer', ()) if x)
        not_after = cert.get('notAfter', '')
        days_rem = None
        if not_after:
            dt = datetime.strptime(not_after, '%b %d %H:%M:%S %Y %Z').replace(tzinfo=timezone.utc)
            days_rem = int((dt - datetime.now(timezone.utc)).total_seconds() // 86400)
        sans = [v for k, v in cert.get('subjectAltName', ()) if k == 'DNS']
        return {
            'tlsValid': True,
            'tlsIssuer': issuer_parts.get('organizationName') or issuer_parts.get('commonName', ''),
            'tlsNotAfter': not_after,
            'tlsDaysRemaining': days_rem,
            'tlsSanCount': len(sans),
        }
    except Exception as e:
        return {
            'tlsValid': False,
            'tlsError': str(e)[:120],
            'tlsIssuer': '',
            'tlsNotAfter': '',
            'tlsDaysRemaining': None,
            'tlsSanCount': 0,
        }


def _inspect_http(domain: str, timeout: float = 6.0) -> dict:
    for scheme in ('https', 'http'):
        url = f'{scheme}://{domain}/'
        req = urllib.request.Request(url, headers={'User-Agent': USER_AGENT}, method='HEAD')
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                hdrs = {k.lower(): v for k, v in resp.headers.items()}
                final_url = resp.geturl()
                return {
                    'httpStatus': resp.status,
                    'httpFinalUrl': final_url,
                    'httpsEnabled': final_url.startswith('https://'),
                    'hasHsts': 'strict-transport-security' in hdrs,
                    'hasCsp': 'content-security-policy' in hdrs,
                    'hasXFrameOptions': 'x-frame-options' in hdrs,
                    'serverHeader': hdrs.get('server', ''),
                }
        except urllib.error.HTTPError as e:
            hdrs = {k.lower(): v for k, v in (e.headers or {}).items()}
            return {
                'httpStatus': e.code,
                'httpFinalUrl': url,
                'httpsEnabled': scheme == 'https',
                'hasHsts': 'strict-transport-security' in hdrs,
                'hasCsp': 'content-security-policy' in hdrs,
                'hasXFrameOptions': 'x-frame-options' in hdrs,
                'serverHeader': hdrs.get('server', ''),
            }
        except Exception:
            continue
    return {'httpStatus': None, 'httpFinalUrl': '', 'httpsEnabled': False, 'hasHsts': False, 'hasCsp': False, 'hasXFrameOptions': False, 'serverHeader': ''}


def inspect_domain(
    domain: str,
    *,
    include_dns: bool = True,
    include_tls_http: bool = True,
    rdap_getter: Callable[[str], tuple[int, bytes]] | None = None,
    doh_getter: Callable[[str, str], list[str]] | None = None,
    tls_getter: Callable[[str], dict] | None = None,
    http_getter: Callable[[str], dict] | None = None,
) -> dict:
    """Inspect a single domain across RDAP, DNS/Email Auth, TLS, and HTTP security headers."""
    if rdap_getter:
        r_status, r_raw = rdap_getter(domain)
    else:
        r_status, _, r_raw = _http_get(f'{RDAP_BASE}{urllib.parse.quote(domain)}', accept='application/rdap+json', timeout=8.0)

    if r_status == 200:
        rdap_info = parse_rdap(json.loads(r_raw.decode('utf-8', 'ignore')))
    elif r_status == 404:
        rdap_info = {
            'registrationStatus': 'available',
            'registrar': '',
            'createdAt': '',
            'updatedAt': '',
            'expiresAt': '',
            'daysUntilExpiry': None,
            'eppStatuses': [],
            'rdapNameservers': [],
        }
    else:
        rdap_info = {
            'registrationStatus': f'unknown_http_{r_status}',
            'registrar': '',
            'createdAt': '',
            'updatedAt': '',
            'expiresAt': '',
            'daysUntilExpiry': None,
            'eppStatuses': [],
            'rdapNameservers': [],
        }

    result: dict = {'domain': domain, **rdap_info}

    doh = doh_getter or _doh_lookup
    if include_dns and rdap_info['registrationStatus'] != 'available':
        a_records = doh(domain, 'A')
        aaaa_records = doh(domain, 'AAAA')
        ns_records = sorted({r.rstrip('.').lower() for r in doh(domain, 'NS')})
        mx_records = doh(domain, 'MX')
        txt_records = doh(domain, 'TXT')
        dmarc_records = doh(f'_dmarc.{domain}', 'TXT')
        bimi_records = doh(f'default._bimi.{domain}', 'TXT')
        email_auth = parse_email_auth(mx_records, txt_records, dmarc_records, bimi_records)
        effective_ns = ns_records or rdap_info['rdapNameservers']
        result.update({
            'aRecords': a_records,
            'aaaaRecords': aaaa_records,
            'nameservers': effective_ns,
            'dnsProvider': detect_dns_provider(effective_ns),
            **email_auth,
        })

    if include_tls_http and rdap_info['registrationStatus'] != 'available':
        result.update((tls_getter or _inspect_tls)(domain))
        result.update((http_getter or _inspect_http)(domain))

    return result


def inspect_many(
    targets: list[str],
    *,
    include_dns: bool = True,
    include_tls_http: bool = True,
    concurrency: int = 8,
) -> list[dict]:
    workers = max(1, min(int(concurrency or 8), 16))
    ordered: dict[str, dict] = {}
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = {
            pool.submit(inspect_domain, d, include_dns=include_dns, include_tls_http=include_tls_http): d
            for d in targets
        }
        for fut in as_completed(futures):
            d = futures[fut]
            try:
                ordered[d] = fut.result()
            except Exception as exc:
                ordered[d] = {'domain': d, 'registrationStatus': 'error', 'error': str(exc)[:160]}
    return [ordered[d] for d in targets]
