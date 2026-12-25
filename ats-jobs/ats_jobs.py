"""Greenhouse, Lever & Ashby public career-board JSON parser (Python stdlib only)."""

from __future__ import annotations

import html
import json
import re
import urllib.parse
import urllib.request
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Callable, Iterable

MAX_RESPONSE_BYTES = 8_000_000
MAX_ITEMS_LIMIT = 1000
TAG_RE = re.compile(r'<[^>]+>')
WS_RE = re.compile(r'\s+')


@dataclass(frozen=True)
class AtsQuery:
    boards: tuple[str, ...] = ('greenhouse:stripe', 'ashby:linear', 'lever:palantir')
    default_ats: str = 'greenhouse'
    keywords: tuple[str, ...] = ()
    remote_only: bool = False
    include_description: bool = False
    max_items: int = 50

    def bounded_max_items(self) -> int:
        return max(1, min(int(self.max_items), MAX_ITEMS_LIMIT))


def _strip_html(raw: str) -> str:
    if not raw:
        return ''
    text = TAG_RE.sub(' ', html.unescape(raw))
    return WS_RE.sub(' ', text).strip()[:3000]


def _default_get_json(url: str) -> object:
    req = urllib.request.Request(url, headers={'User-Agent': 'WyzenLabsAtsJobs/0.1'})
    with urllib.request.urlopen(req, timeout=15) as resp:
        raw = resp.read(MAX_RESPONSE_BYTES + 1)
        if len(raw) > MAX_RESPONSE_BYTES:
            raise ValueError(f'Response exceeded {MAX_RESPONSE_BYTES} bytes for {url}')
        return json.loads(raw.decode('utf-8'))


def _format_lever_ts(raw: object) -> str:
    if raw is None or raw == '':
        return ''
    ms: float | None = None
    if isinstance(raw, (int, float)) and not isinstance(raw, bool):
        ms = float(raw)
    elif isinstance(raw, str) and raw.strip().isdigit():
        ms = float(raw.strip())
    if ms is None:
        return str(raw)
    try:
        return datetime.fromtimestamp(ms / 1000.0, tz=timezone.utc).isoformat()
    except (ValueError, OverflowError, OSError):
        return str(raw)


def parse_board_spec(spec: str, default_ats: str = 'greenhouse') -> tuple[str, str] | None:
    cleaned = spec.strip()
    if not cleaned:
        return None
    if ':' in cleaned:
        ats, slug = cleaned.split(':', 1)
        ats = ats.strip().lower()
        slug = slug.strip()
    else:
        ats, slug = default_ats.strip().lower(), cleaned
    if ats not in {'greenhouse', 'lever', 'ashby'} or not slug:
        return None
    return ats, slug


def normalize_greenhouse(slug: str, payload: dict, *, include_description: bool = False) -> list[dict]:
    jobs = []
    for j in payload.get('jobs') or []:
        depts = [d.get('name', '') for d in (j.get('departments') or []) if d.get('name')]
        loc = ((j.get('location') or {}).get('name') or '').strip()
        is_rem = 'remote' in loc.lower()
        jobs.append({
            'company': slug,
            'ats': 'greenhouse',
            'jobId': str(j.get('id', '')),
            'title': str(j.get('title') or '').strip(),
            'department': ', '.join(depts),
            'location': loc,
            'isRemote': is_rem,
            'employmentType': '',
            'publishedAt': str(j.get('updated_at') or j.get('first_published') or ''),
            'compensation': '',
            'applyUrl': str(j.get('absolute_url') or ''),
            'descriptionText': _strip_html(str(j.get('content') or '')) if include_description else '',
        })
    return jobs


def normalize_lever(slug: str, payload: list, *, include_description: bool = False) -> list[dict]:
    jobs = []
    for j in payload or []:
        cats = j.get('categories') or {}
        loc = str(cats.get('location') or '').strip()
        wp = str(j.get('workplaceType') or '').lower()
        is_rem = wp == 'remote' or 'remote' in loc.lower()
        comp_obj = j.get('salaryRange') or {}
        comp = ''
        min_raw = comp_obj.get('min')
        max_raw = comp_obj.get('max')
        if min_raw not in (None, '') or max_raw not in (None, ''):
            currency = comp_obj.get('currency') or 'USD'
            min_v = '' if min_raw is None else min_raw
            max_v = '' if max_raw is None else max_raw
            interval = comp_obj.get('interval') or 'yr'
            comp = f'{currency} {min_v}-{max_v}/{interval}'
        jobs.append({
            'company': slug,
            'ats': 'lever',
            'jobId': str(j.get('id', '')),
            'title': str(j.get('text') or '').strip(),
            'department': str(cats.get('department') or cats.get('team') or ''),
            'location': loc,
            'isRemote': is_rem,
            'employmentType': str(cats.get('commitment') or ''),
            'publishedAt': _format_lever_ts(j.get('createdAt')),
            'compensation': comp,
            'applyUrl': str(j.get('hostedUrl') or j.get('applyUrl') or ''),
            'descriptionText': str(j.get('descriptionPlain') or '')[:3000] if include_description else '',
        })
    return jobs


def normalize_ashby(slug: str, payload: dict, *, include_description: bool = False) -> list[dict]:
    jobs = []
    for j in payload.get('jobs') or []:
        loc = str(j.get('location') or '').strip()
        wp = str(j.get('workplaceType') or '').lower()
        is_rem = bool(j.get('isRemote')) or wp == 'remote' or 'remote' in loc.lower()
        comp = ''
        comp_data = j.get('compensation') or {}
        if isinstance(comp_data, dict) and comp_data.get('compensationTierSummary'):
            comp = str(comp_data['compensationTierSummary'])
        jobs.append({
            'company': slug,
            'ats': 'ashby',
            'jobId': str(j.get('id', '')),
            'title': str(j.get('title') or '').strip(),
            'department': str(j.get('department') or j.get('team') or ''),
            'location': loc,
            'isRemote': is_rem,
            'employmentType': str(j.get('employmentType') or ''),
            'publishedAt': str(j.get('publishedAt') or ''),
            'compensation': comp,
            'applyUrl': str(j.get('jobUrl') or j.get('applyUrl') or ''),
            'descriptionText': str(j.get('descriptionPlain') or _strip_html(str(j.get('descriptionHtml') or '')))[:3000] if include_description else '',
        })
    return jobs


def iter_ats_jobs(
    query: AtsQuery,
    *,
    fetcher: Callable[[str], object] = _default_get_json,
) -> Iterable[dict]:
    limit = query.bounded_max_items()
    kw_low = tuple(k.strip().lower() for k in query.keywords if k and k.strip())
    need_desc = query.include_description or bool(kw_low)
    emitted = 0

    for spec in query.boards:
        parsed = parse_board_spec(spec, query.default_ats)
        if parsed is None:
            continue
        ats, slug = parsed
        q_slug = urllib.parse.quote(slug, safe='')
        try:
            if ats == 'greenhouse':
                url = f'https://boards-api.greenhouse.io/v1/boards/{q_slug}/jobs?content={"true" if need_desc else "false"}'
                rows = normalize_greenhouse(slug, fetcher(url), include_description=need_desc)
            elif ats == 'lever':
                url = f'https://api.lever.co/v0/postings/{q_slug}?mode=json'
                rows = normalize_lever(slug, fetcher(url), include_description=need_desc)
            else:
                url = f'https://api.ashbyhq.com/posting-api/job-board/{q_slug}?includeCompensation=true'
                rows = normalize_ashby(slug, fetcher(url), include_description=need_desc)
        except Exception:
            continue

        for row in rows:
            if query.remote_only and not row['isRemote']:
                continue
            if kw_low:
                hay = f"{row['title']} {row['department']} {row['location']} {row['descriptionText']}".lower()
                if not any(k in hay for k in kw_low):
                    continue
            if not query.include_description:
                row['descriptionText'] = ''
            yield row
            emitted += 1
            if emitted >= limit:
                return
