import asyncio
import json
import sys
import types
import unittest
import urllib.parse
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import form_d
import main as actor_main


SAMPLE_OPERATING_XML = b"""<?xml version="1.0"?>
<edgarSubmission>
  <submissionType>D</submissionType>
  <primaryIssuer>
    <cik>0001234567</cik>
    <entityName>Acme Robotics Inc.</entityName>
    <issuerAddress>
      <street1>100 Main St</street1>
      <city>San Francisco</city>
      <stateOrCountry>CA</stateOrCountry>
      <zipCode>94105</zipCode>
    </issuerAddress>
    <issuerPhoneNumber>415-555-0100</issuerPhoneNumber>
    <jurisdictionOfInc>DELAWARE</jurisdictionOfInc>
    <entityType>Corporation</entityType>
    <yearOfInc><value>2024</value></yearOfInc>
  </primaryIssuer>
  <relatedPersonsList>
    <relatedPersonInfo>
      <relatedPersonName>
        <firstName>Jane</firstName>
        <lastName>Doe</lastName>
      </relatedPersonName>
      <relatedPersonAddress>
        <city>San Francisco</city>
        <stateOrCountry>CA</stateOrCountry>
      </relatedPersonAddress>
      <relatedPersonRelationshipList>
        <relationship>Executive Officer</relationship>
        <relationship>Director</relationship>
      </relatedPersonRelationshipList>
      <relationshipClarification>CEO</relationshipClarification>
    </relatedPersonInfo>
  </relatedPersonsList>
  <offeringData>
    <industryGroup><industryGroupType>Technology</industryGroupType></industryGroup>
    <issuerSize><revenueRange>$1 - $1,000,000</revenueRange></issuerSize>
    <federalExemptionsExclusions><item>06b</item></federalExemptionsExclusions>
    <typeOfFiling>
      <newOrAmendment><isAmendment>false</isAmendment></newOrAmendment>
      <dateOfFirstSale><value>2026-12-01</value></dateOfFirstSale>
    </typeOfFiling>
    <typesOfSecuritiesOffered><isEquityType>true</isEquityType></typesOfSecuritiesOffered>
    <minimumInvestmentAccepted>25000</minimumInvestmentAccepted>
    <offeringSalesAmounts>
      <totalOfferingAmount>5000000</totalOfferingAmount>
      <totalAmountSold>1250000</totalAmountSold>
      <totalRemaining>3750000</totalRemaining>
    </offeringSalesAmounts>
    <investors>
      <hasNonAccreditedInvestors>false</hasNonAccreditedInvestors>
      <totalNumberAlreadyInvested>4</totalNumberAlreadyInvested>
    </investors>
    <useOfProceeds><clarificationOfResponse>Working capital</clarificationOfResponse></useOfProceeds>
    <signatureBlock>
      <signature>
        <nameOfSigner>Jane Doe</nameOfSigner>
        <signatureTitle>CEO</signatureTitle>
        <signatureDate>2026-12-10</signatureDate>
      </signature>
    </signatureBlock>
  </offeringData>
</edgarSubmission>
"""

SAMPLE_FUND_XML = b"""<?xml version="1.0"?>
<edgarSubmission>
  <submissionType>D</submissionType>
  <primaryIssuer>
    <cik>0007654321</cik>
    <entityName>Alpha Capital Fund LP</entityName>
    <issuerAddress><city>New York</city><stateOrCountry>NY</stateOrCountry></issuerAddress>
  </primaryIssuer>
  <relatedPersonsList/>
  <offeringData>
    <industryGroup>
      <industryGroupType>Pooled Investment Fund</industryGroupType>
      <investmentFundInfo><investmentFundType>Venture Capital Fund</investmentFundType></investmentFundInfo>
    </industryGroup>
    <typesOfSecuritiesOffered><isPooledInvestmentFundType>true</isPooledInvestmentFundType></typesOfSecuritiesOffered>
    <offeringSalesAmounts>
      <totalOfferingAmount>Indefinite</totalOfferingAmount>
      <totalAmountSold>100000</totalAmountSold>
    </offeringSalesAmounts>
  </offeringData>
</edgarSubmission>
"""


class FormDTests(unittest.TestCase):
    def test_parse_operating_company_xml(self):
        rec = form_d.parse_form_d_xml(
            SAMPLE_OPERATING_XML,
            accession_number='0001234567-26-000001',
            file_date='2026-12-11',
        )
        self.assertEqual(rec['entityName'], 'Acme Robotics Inc.')
        self.assertEqual(rec['industryGroup'], 'Technology')
        self.assertFalse(rec['isPooledFund'])
        self.assertEqual(rec['totalOfferingAmountUsd'], 5_000_000)
        self.assertEqual(rec['totalAmountSoldUsd'], 1_250_000)
        self.assertEqual(rec['securitiesOffered'], ['Equity'])
        self.assertEqual(rec['relatedPersons'][0]['name'], 'Jane Doe')
        self.assertEqual(rec['relatedPersons'][0]['relationships'], ['Executive Officer', 'Director'])
        self.assertIn('/1234567/000123456726000001/primary_doc.xml', rec['xmlUrl'])

    def test_parse_indefinite_fund_and_filters(self):
        fund = form_d.parse_form_d_xml(SAMPLE_FUND_XML, accession_number='0007654321-26-000002', file_date='2026-12-12')
        self.assertTrue(fund['isPooledFund'])
        self.assertTrue(fund['totalOfferingIndefinite'])
        self.assertIsNone(fund['totalOfferingAmountUsd'])
        self.assertFalse(form_d.matches_query(fund, form_d.FormDQuery(exclude_pooled_funds=True)))
        self.assertFalse(form_d.matches_query(fund, form_d.FormDQuery(min_offering_usd=1000)))

    def test_iter_form_d_records_with_fake_transport(self):
        search_payload = {
            'hits': {
                'hits': [
                    {'_source': {'ciks': ['0007654321'], 'adsh': '0007654321-26-000002', 'file_date': '2026-12-12'}},
                    {'_source': {'ciks': ['0001234567'], 'adsh': '0001234567-26-000001', 'file_date': '2026-12-11'}},
                ]
            }
        }
        idx_payload = {'directory': {'item': [{'name': 'primary_doc.xml'}]}}

        def fake_fetch(url: str) -> bytes:
            if 'search-index' in url:
                return json.dumps(search_payload).encode()
            if url.endswith('index.json'):
                return json.dumps(idx_payload).encode()
            if '/7654321/' in url:
                return SAMPLE_FUND_XML
            return SAMPLE_OPERATING_XML

        q = form_d.FormDQuery(exclude_pooled_funds=True, min_offering_usd=1_000_000, max_items=10)
        rows = list(form_d.iter_form_d_records(q, fetch_bytes=fake_fetch, max_search_pages=1))
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['entityName'], 'Acme Robotics Inc.')

    def test_max_items_clamped(self):
        self.assertEqual(form_d.FormDQuery(max_items=99999).bounded_max_items(), form_d.MAX_ITEMS_LIMIT)
        self.assertEqual(form_d.FormDQuery(max_items=-5).bounded_max_items(), 1)

    def test_apify_ppe_limit_stops_cleanly(self):
        pushed = []
        charges = []

        class FakeChargeResult:
            def __init__(self, within=True):
                self.chargeable_within_limit = within
                self.event_charge_limitReached = not within

        class FakeActor:
            log = types.SimpleNamespace(info=lambda *a: None, warning=lambda *a: None)

            async def __aenter__(self):
                return self

            async def __aexit__(self, *a):
                return False

            async def get_input(self):
                return {'maxItems': 5}

            async def charge(self, event_name):
                charges.append(event_name)
                # Allow 2 filings, then hit user limit on 3rd filing
                return FakeChargeResult(within=len(charges) <= 2)

            async def push_data(self, data):
                pushed.append(data)

        fake_mod = types.ModuleType('apify')
        fake_mod.Actor = FakeActor()
        with patch.dict(sys.modules, {'apify': fake_mod}):
            with patch.object(actor_main, 'iter_form_d_records', return_value=[{'id': 1}, {'id': 2}, {'id': 3}]):
                asyncio.run(actor_main.run_apify())

        self.assertEqual(charges, ['filing-extracted', 'filing-extracted', 'filing-extracted'])
        self.assertEqual(pushed, [{'id': 1}, {'id': 2}])

    def test_build_search_url_custom_dates_and_location_codes(self):
        q = form_d.FormDQuery(date_range='7d', states=('ca', 'ny'))
        url = form_d.build_search_url(q)
        qs = urllib.parse.parse_qs(urllib.parse.urlsplit(url).query)
        self.assertEqual(qs['dateRange'], ['custom'])
        self.assertIn('startdt', qs)
        self.assertIn('enddt', qs)
        self.assertEqual(qs['locationCodes'], ['CA,NY'])
        self.assertNotIn('locationCode', qs)

    def test_fallback_xml_name_amendment_fallback_and_bad_filing_skip(self):
        amend_xml = b"""<edgarSubmission>
          <submissionType>D/A</submissionType>
          <primaryIssuer><cik>0001234567</cik><entityName>Retry Corp</entityName></primaryIssuer>
          <offeringData><industryGroup><industryGroupType>Technology</industryGroupType></industryGroup></offeringData>
        </edgarSubmission>"""
        parsed = form_d.parse_form_d_xml(amend_xml, accession_number='0001234567-26-000009', xml_name='form_d.xml')
        self.assertTrue(parsed['xmlUrl'].endswith('/form_d.xml'))
        self.assertIs(parsed['isAmendment'], True)

        search_payload = {
            'hits': {
                'hits': [
                    {'_source': {'ciks': ['0000000001'], 'adsh': '0000000001-26-000001', 'file_date': '2026-12-10'}},
                    {'_source': {'ciks': ['0001234567'], 'adsh': '0001234567-26-000009', 'file_date': '2026-12-11'}},
                ]
            }
        }

        def fake_fetch(url: str) -> bytes:
            if 'search-index' in url:
                return json.dumps(search_payload).encode()
            if '/1/' in url:
                return b'{bad json'
            if url.endswith('index.json'):
                return json.dumps({'directory': {'item': [{'name': 'form_d.xml'}]}}).encode()
            return amend_xml

        rows = list(form_d.iter_form_d_records(form_d.FormDQuery(max_items=5), fetch_bytes=fake_fetch, max_search_pages=1))
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['entityName'], 'Retry Corp')
        self.assertTrue(rows[0]['xmlUrl'].endswith('/form_d.xml'))


if __name__ == '__main__':
    unittest.main()
