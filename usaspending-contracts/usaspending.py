"""USASpending.gov Federal Contracts & Grants Awards Intelligence using Python stdlib."""

from __future__ import annotations

import json
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Callable

USASPENDING_SEARCH_URL = 'https://api.usaspending.gov/api/v2/search/spending_by_award/'
USASPENDING_AWARD_URL = 'https://api.usaspending.gov/api/v2/awards/'
USER_AGENT = 'WyzenLabsUSASpending/0.1 (+https://apify.com/wyzenlabs)'
MAX_ITEMS_LIMIT = 500

AWARD_TYPE_GROUPS = {
    'contracts': ['A', 'B', 'C', 'D'],
    'idvs': ['IDV_A', 'IDV_B', 'IDV_B_A', 'IDV_B_B', 'IDV_B_C', 'IDV_C', 'IDV_D', 'IDV_E'],
    'grants': ['02', '03', '04', '05'],
    'loans': ['07', '08'],
}

SEARCH_FIELDS = [
    'Award ID',
    'Recipient Name',
    'Start Date',
    'End Date',
    'Award Amount',
    'Awarding Agency',
    'Awarding Sub Agency',
    'Contract Award Type',
    'Award Type',
    'Funding Agency',
    'Description',
    'Place of Performance City Code',
    'Place of Performance State Code',
    'Place of Performance Country Code',
    'NAICS Code',
    'PSC Code',
    'Recipient UEI',
]


@dataclass(frozen=True)
class AwardQuery:
    award_category: str = 'contracts'
    days_back: int = 30
    start_date: str = ''
    end_date: str = ''
    keywords: tuple[str, ...] = ()
    naics_codes: tuple[str, ...] = ()
    states: tuple[str, ...] = ()
    min_amount_usd: float = 0.0
    max_amount_usd: float = 0.0
    include_award_detail: bool = False
    max_items: int = 50

    def bounded_max_items(self) -> int:
        return max(1, min(int(self.max_items or 50), MAX_ITEMS_LIMIT))


def build_search_payload(q: AwardQuery, *, page: int = 1, limit: int = 50) -> dict:
    if q.start_date and q.end_date:
        start_dt, end_dt = q.start_date, q.end_date
    else:
        days = max(1, min(int(q.days_back or 30), 3650))
        now = datetime.now(timezone.utc).date()
        start_dt = (now - timedelta(days=days)).isoformat()
        end_dt = now.isoformat()

    codes = AWARD_TYPE_GROUPS.get(q.award_category.lower(), AWARD_TYPE_GROUPS['contracts'])
    filters: dict = {
        'award_type_codes': codes,
        'time_period': [{'start_date': start_dt, 'end_date': end_dt}],
    }
    if q.keywords:
        filters['keywords'] = [k.strip() for k in q.keywords if k and k.strip()]
    if q.naics_codes:
        filters['naics_codes'] = {'require': [c.strip() for c in q.naics_codes if c and c.strip()]}
    if q.states:
        filters['place_of_performance_locations'] = [
            {'country': 'USA', 'state': s.strip().upper()}
            for s in q.states if s and s.strip()
        ]
    if q.min_amount_usd > 0 or q.max_amount_usd > 0:
        bounds: dict = {}
        if q.min_amount_usd > 0:
            bounds['lower_bound'] = float(q.min_amount_usd)
        if q.max_amount_usd > 0:
            bounds['upper_bound'] = float(q.max_amount_usd)
        filters['award_amounts'] = [bounds]

    is_loans = q.award_category.lower() == 'loans'
    amount_field = 'Loan Value' if is_loans else 'Award Amount'
    fields = [amount_field if f == 'Award Amount' else f for f in SEARCH_FIELDS]

    return {
        'fields': fields,
        'filters': filters,
        'page': page,
        'limit': max(1, min(limit, 100)),
        'sort': amount_field,
        'order': 'desc',
        'subawards': False,
    }


def _http_json(url: str, payload: dict | None = None, timeout: float = 20.0) -> dict:
    data = json.dumps(payload).encode() if payload is not None else None
    headers = {'User-Agent': USER_AGENT, 'Accept': 'application/json'}
    if data is not None:
        headers['Content-Type'] = 'application/json'
    req = urllib.request.Request(url, data=data, headers=headers, method='POST' if data is not None else 'GET')
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read(2_000_000).decode('utf-8'))


def normalize_award(row: dict, detail: dict | None = None) -> dict:
    gen_id = row.get('generated_internal_id') or ''
    encoded_id = urllib.parse.quote(str(gen_id), safe='') if gen_id else ''
    amount = row.get('Loan Value') if row.get('Loan Value') is not None else row.get('Award Amount')
    out = {
        'awardId': row.get('Award ID') or '',
        'generatedInternalId': gen_id,
        'recipientName': row.get('Recipient Name') or '',
        'recipientUei': row.get('Recipient UEI') or '',
        'awardAmountUsd': amount,
        'awardingAgency': row.get('Awarding Agency') or '',
        'awardingSubAgency': row.get('Awarding Sub Agency') or '',
        'fundingAgency': row.get('Funding Agency') or '',
        'awardType': row.get('Contract Award Type') or row.get('Award Type') or '',
        'startDate': row.get('Start Date') or '',
        'endDate': row.get('End Date') or '',
        'naicsCode': row.get('NAICS Code') or '',
        'pscCode': row.get('PSC Code') or '',
        'placeState': row.get('Place of Performance State Code') or '',
        'placeCountry': row.get('Place of Performance Country Code') or '',
        'description': row.get('Description') or '',
        'usaSpendingUrl': f'https://www.usaspending.gov/award/{encoded_id}' if encoded_id else '',
    }
    if detail:
        rec = detail.get('recipient') or {}
        loc = rec.get('location') or {}
        pop = detail.get('place_of_performance') or {}
        out.update({
            'recipientCity': loc.get('city_name') or '',
            'recipientState': loc.get('state_code') or '',
            'recipientZip': loc.get('zip5') or '',
            'recipientBusinessTypes': rec.get('business_categories') or [],
            'placeCity': pop.get('city_name') or '',
            'totalOutlaysUsd': detail.get('total_outlay'),
            'baseAndAllOptionsUsd': detail.get('base_and_all_options'),
        })
    return out


def iter_awards(
    q: AwardQuery,
    *,
    requester: Callable[[str, dict | None], dict] | None = None,
) -> list[dict]:
    req_fn = requester or _http_json
    limit = q.bounded_max_items()
    page_limit = min(100, max(10, limit))
    results: list[dict] = []
    seen_ids: set[str] = set()
    page = 1

    while len(results) < limit:
        payload = build_search_payload(q, page=page, limit=page_limit)
        data = req_fn(USASPENDING_SEARCH_URL, payload)
        rows = data.get('results') or []
        if not rows:
            break

        for row in rows:
            uid = row.get('generated_internal_id') or row.get('Award ID') or ''
            if uid and uid in seen_ids:
                continue
            if uid:
                seen_ids.add(uid)
            detail = None
            if q.include_award_detail and row.get('generated_internal_id'):
                try:
                    encoded_id = urllib.parse.quote(str(row['generated_internal_id']), safe='')
                    detail = req_fn(f'{USASPENDING_AWARD_URL}{encoded_id}/', None)
                except Exception:
                    detail = None
            results.append(normalize_award(row, detail))
            if len(results) >= limit:
                return results

        if not data.get('page_metadata', {}).get('hasNext'):
            break
        page += 1
    return results
