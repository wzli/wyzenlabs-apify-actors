"""SEC EDGAR Form D search and XML parser using Python stdlib only."""

from __future__ import annotations

import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Callable, Iterable

SEC_SEARCH_URL = 'https://efts.sec.gov/LATEST/search-index'
SEC_ARCHIVES_BASE = 'https://www.sec.gov/Archives/edgar/data'
DEFAULT_USER_AGENT = 'AutoprofitSecFormD/0.1 (contact@wzn.li)'
MAX_RESPONSE_BYTES = 2_000_000
MAX_ITEMS_LIMIT = 500
MIN_REQUEST_DELAY = 0.2  # <= 5 req/s (SEC limit is 10 req/s)
DATE_RANGE_DAYS = {'1d': 1, '7d': 7, '30d': 30, '1y': 365, '5y': 1825}


@dataclass(frozen=True)
class FormDQuery:
    date_range: str = '7d'
    start_date: str = ''
    end_date: str = ''
    query: str = ''
    states: tuple[str, ...] = ()
    industry_groups: tuple[str, ...] = ()
    exclude_pooled_funds: bool = False
    include_amendments: bool = False
    min_offering_usd: int = 0
    min_sold_usd: int = 0
    max_items: int = 25

    def bounded_max_items(self) -> int:
        return max(1, min(int(self.max_items), MAX_ITEMS_LIMIT))


def _text(node: ET.Element | None, path: str, default: str = '') -> str:
    if node is None:
        return default
    el = node.find(path)
    if el is None or el.text is None:
        return default
    return el.text.strip()


def _int_or_none(value: str) -> int | None:
    if not value:
        return None
    cleaned = re.sub(r'[^\d.-]', '', value)
    if not cleaned or cleaned in {'-', '.'}:
        return None
    try:
        return int(float(cleaned))
    except ValueError:
        return None


def _bool_or_none(value: str) -> bool | None:
    low = value.strip().lower()
    if low == 'true':
        return True
    if low == 'false':
        return False
    return None


def parse_form_d_xml(
    xml_bytes: bytes,
    *,
    cik: str = '',
    accession_number: str = '',
    file_date: str = '',
    xml_name: str = 'primary_doc.xml',
) -> dict:
    """Parse an SEC Form D XML payload into a normalized dict."""
    root = ET.fromstring(xml_bytes)
    issuer = root.find('primaryIssuer')
    addr = issuer.find('issuerAddress') if issuer is not None else None
    offering = root.find('offeringData')

    parsed_cik = (_text(issuer, 'cik') or cik).zfill(10) if (_text(issuer, 'cik') or cik) else ''
    cik_num = str(int(parsed_cik)) if parsed_cik.isdigit() else parsed_cik
    adsh_clean = accession_number.replace('-', '')

    exemptions = [el.text.strip() for el in root.findall('offeringData/federalExemptionsExclusions/item') if el.text and el.text.strip()]

    sec_types_node = root.find('offeringData/typesOfSecuritiesOffered')
    securities_offered = []
    if sec_types_node is not None:
        for child in sec_types_node:
            if (child.text or '').strip().lower() == 'true' and child.tag.startswith('is'):
                label = re.sub(r'^is|Type$', '', child.tag)
                label = re.sub(r'([a-z])([A-Z])', r'\1 \2', label)
                securities_offered.append(label)

    related_persons = []
    for person in root.findall('relatedPersonsList/relatedPersonInfo'):
        name_parts = [
            _text(person, 'relatedPersonName/firstName'),
            _text(person, 'relatedPersonName/middleName'),
            _text(person, 'relatedPersonName/lastName'),
        ]
        full_name = ' '.join(p for p in name_parts if p and p != '---')
        rels = [r.text.strip() for r in person.findall('relatedPersonRelationshipList/relationship') if r.text and r.text.strip()]
        related_persons.append({
            'name': full_name,
            'relationships': rels,
            'clarification': _text(person, 'relationshipClarification'),
            'city': _text(person, 'relatedPersonAddress/city'),
            'state': _text(person, 'relatedPersonAddress/stateOrCountry'),
        })

    industry_group = _text(offering, 'industryGroup/industryGroupType')
    industry_sub = _text(offering, 'industryGroup/investmentFundInfo/investmentFundType')
    is_pooled_fund = (
        industry_group.lower() in {'pooled investment fund', 'investing'}
        or bool(industry_sub)
        or 'Pooled Investment Fund' in securities_offered
    )

    total_offering_raw = _text(offering, 'offeringSalesAmounts/totalOfferingAmount')
    total_offering_usd = None if total_offering_raw.lower() == 'indefinite' else _int_or_none(total_offering_raw)

    filing_url = (
        f'{SEC_ARCHIVES_BASE}/{cik_num}/{adsh_clean}/{accession_number}-index.htm'
        if cik_num and adsh_clean and accession_number
        else ''
    )
    xml_url = f'{SEC_ARCHIVES_BASE}/{cik_num}/{adsh_clean}/{xml_name}' if cik_num and adsh_clean else ''
    submission_type = _text(root, 'submissionType')
    is_amendment = _bool_or_none(_text(offering, 'typeOfFiling/newOrAmendment/isAmendment'))
    if is_amendment is None:
        is_amendment = submission_type.upper() == 'D/A'

    return {
        'cik': parsed_cik,
        'accessionNumber': accession_number,
        'fileDate': file_date,
        'submissionType': submission_type,
        'isAmendment': is_amendment,
        'entityName': _text(issuer, 'entityName'),
        'entityType': _text(issuer, 'entityType'),
        'entityTypeOther': _text(issuer, 'entityTypeOtherDesc'),
        'jurisdictionOfInc': _text(issuer, 'jurisdictionOfInc'),
        'yearOfInc': _text(issuer, 'yearOfInc/value'),
        'phone': _text(issuer, 'issuerPhoneNumber'),
        'address': {
            'street1': _text(addr, 'street1'),
            'street2': _text(addr, 'street2'),
            'city': _text(addr, 'city'),
            'state': _text(addr, 'stateOrCountry'),
            'zipCode': _text(addr, 'zipCode'),
        },
        'industryGroup': industry_group,
        'investmentFundType': industry_sub,
        'isPooledFund': is_pooled_fund,
        'revenueRange': _text(offering, 'issuerSize/revenueRange'),
        'federalExemptions': exemptions,
        'securitiesOffered': securities_offered,
        'dateOfFirstSale': _text(offering, 'typeOfFiling/dateOfFirstSale/value'),
        'firstSaleYetToOccur': _bool_or_none(_text(offering, 'typeOfFiling/dateOfFirstSale/yetToOccur')),
        'minimumInvestmentUsd': _int_or_none(_text(offering, 'minimumInvestmentAccepted')),
        'totalOfferingAmountUsd': total_offering_usd,
        'totalOfferingIndefinite': total_offering_raw.lower() == 'indefinite',
        'totalAmountSoldUsd': _int_or_none(_text(offering, 'offeringSalesAmounts/totalAmountSold')),
        'totalRemainingUsd': _int_or_none(_text(offering, 'offeringSalesAmounts/totalRemaining')),
        'totalInvestors': _int_or_none(_text(offering, 'investors/totalNumberAlreadyInvested')),
        'hasNonAccreditedInvestors': _bool_or_none(_text(offering, 'investors/hasNonAccreditedInvestors')),
        'useOfProceeds': _text(offering, 'useOfProceeds/clarificationOfResponse'),
        'relatedPersons': related_persons,
        'signatureName': _text(offering, 'signatureBlock/signature/nameOfSigner'),
        'signatureTitle': _text(offering, 'signatureBlock/signature/signatureTitle'),
        'signatureDate': _text(offering, 'signatureBlock/signature/signatureDate'),
        'filingUrl': filing_url,
        'xmlUrl': xml_url,
    }


def matches_query(record: dict, q: FormDQuery) -> bool:
    if q.exclude_pooled_funds and record.get('isPooledFund'):
        return False
    if q.industry_groups:
        allowed = {g.strip().lower() for g in q.industry_groups if g.strip()}
        if (record.get('industryGroup') or '').lower() not in allowed:
            return False
    if q.states:
        allowed_states = {s.strip().upper() for s in q.states if s.strip()}
        if (record.get('address', {}).get('state') or '').upper() not in allowed_states:
            return False
    if q.min_offering_usd > 0:
        amt = record.get('totalOfferingAmountUsd')
        if amt is None or amt < q.min_offering_usd:
            return False
    if q.min_sold_usd > 0:
        sold = record.get('totalAmountSoldUsd')
        if sold is None or sold < q.min_sold_usd:
            return False
    return True


def build_search_url(q: FormDQuery, *, start: int = 0, size: int = 50) -> str:
    params: dict[str, str] = {
        'forms': 'D,D/A' if q.include_amendments else 'D',
        'from': str(max(0, start)),
        'size': str(max(1, min(size, 100))),
    }
    if q.start_date and q.end_date:
        params['dateRange'] = 'custom'
        params['startdt'] = q.start_date
        params['enddt'] = q.end_date
    elif q.date_range in DATE_RANGE_DAYS:
        end_dt = datetime.now(timezone.utc).date()
        start_dt = end_dt - timedelta(days=DATE_RANGE_DAYS[q.date_range])
        params['dateRange'] = 'custom'
        params['startdt'] = start_dt.isoformat()
        params['enddt'] = end_dt.isoformat()
    if q.query.strip():
        params['q'] = q.query.strip()
    if q.states:
        params['locationCodes'] = ','.join(s.strip().upper() for s in q.states if s.strip())
    return f'{SEC_SEARCH_URL}?{urllib.parse.urlencode(params)}'


class SecClient:
    """Rate-limited SEC EDGAR HTTP fetcher."""

    def __init__(self, user_agent: str = DEFAULT_USER_AGENT, min_delay: float = MIN_REQUEST_DELAY, timeout: float = 15.0):
        self.user_agent = user_agent
        self.min_delay = min_delay
        self.timeout = timeout
        self._last_request_ts = 0.0

    def get_bytes(self, url: str) -> bytes:
        wait = self.min_delay - (time.monotonic() - self._last_request_ts)
        if wait > 0:
            time.sleep(wait)
        req = urllib.request.Request(url, headers={'User-Agent': self.user_agent, 'Accept': '*/*'})
        self._last_request_ts = time.monotonic()
        with urllib.request.urlopen(req, timeout=self.timeout) as resp:
            if resp.status != 200:
                raise RuntimeError(f'Unexpected HTTP status {resp.status} for {url}')
            data = resp.read(MAX_RESPONSE_BYTES + 1)
            if len(data) > MAX_RESPONSE_BYTES:
                raise ValueError(f'Response exceeded {MAX_RESPONSE_BYTES} bytes for {url}')
            return data

    def get_json(self, url: str) -> dict:
        return json.loads(self.get_bytes(url).decode('utf-8'))


def iter_form_d_records(
    q: FormDQuery,
    *,
    fetch_bytes: Callable[[str], bytes] | None = None,
    max_search_pages: int = 10,
) -> Iterable[dict]:
    """Yield parsed Form D records matching `q`, bounded by `q.bounded_max_items()`."""
    client = None if fetch_bytes else SecClient()
    getter = fetch_bytes or client.get_bytes

    limit = q.bounded_max_items()
    yielded = 0
    seen_adsh: set[str] = set()
    page_size = min(100, max(25, limit * 2))

    for page in range(max_search_pages):
        search_url = build_search_url(q, start=page * page_size, size=page_size)
        payload = json.loads(getter(search_url).decode('utf-8'))
        hits = payload.get('hits', {}).get('hits', [])
        if not hits:
            break

        for hit in hits:
            src = hit.get('_source', {})
            ciks = src.get('ciks') or []
            adsh = src.get('adsh') or ''
            if not ciks or not adsh or adsh in seen_adsh:
                continue
            seen_adsh.add(adsh)

            cik_raw = str(ciks[0])
            cik_num = str(int(cik_raw)) if cik_raw.isdigit() else cik_raw
            adsh_clean = adsh.replace('-', '')
            index_url = f'{SEC_ARCHIVES_BASE}/{cik_num}/{adsh_clean}/index.json'
            try:
                idx = json.loads(getter(index_url).decode('utf-8'))
                xml_names = [
                    str(f['name'])
                    for f in idx.get('directory', {}).get('item', [])
                    if isinstance(f, dict) and str(f.get('name', '')).endswith('.xml')
                ]
                if not xml_names:
                    continue
                xml_name = 'primary_doc.xml' if 'primary_doc.xml' in xml_names else xml_names[0]
                xml_url = f'{SEC_ARCHIVES_BASE}/{cik_num}/{adsh_clean}/{xml_name}'
                record = parse_form_d_xml(
                    getter(xml_url),
                    cik=cik_raw,
                    accession_number=adsh,
                    file_date=src.get('file_date') or '',
                    xml_name=xml_name,
                )
            except (urllib.error.URLError, TimeoutError, OSError, ValueError, RuntimeError, ET.ParseError, TypeError, AttributeError):
                continue
            if matches_query(record, q):
                yield record
                yielded += 1
                if yielded >= limit:
                    return
