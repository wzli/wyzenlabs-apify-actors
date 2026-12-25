import asyncio
import sys
import types
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import usaspending
import main as actor_main


class USASpendingTests(unittest.TestCase):
    def test_build_payload_filters(self):
        q = usaspending.AwardQuery(
            award_category='contracts',
            start_date='2026-11-01',
            end_date='2026-12-18',
            keywords=('cloud',),
            naics_codes=('541511',),
            states=('va',),
            min_amount_usd=100000,
            max_items=25,
        )
        p = usaspending.build_search_payload(q, page=1, limit=25)
        self.assertEqual(p['filters']['award_type_codes'], ['A', 'B', 'C', 'D'])
        self.assertEqual(p['filters']['keywords'], ['cloud'])
        self.assertEqual(p['filters']['naics_codes'], {'require': ['541511']})
        self.assertEqual(p['filters']['place_of_performance_locations'], [{'country': 'USA', 'state': 'VA'}])
        self.assertEqual(p['filters']['award_amounts'], [{'lower_bound': 100000.0}])

    def test_iter_awards_with_detail_enrichment(self):
        def fake_req(url, payload):
            if 'spending_by_award' in url:
                return {
                    'results': [{
                        'Award ID': 'FA8702',
                        'generated_internal_id': 'CONT_AWD_FA8702',
                        'Recipient Name': 'ACME CLOUD LLC',
                        'Award Amount': 500000.0,
                        'Awarding Agency': 'Department of Defense',
                        'NAICS Code': '541511',
                    }],
                    'page_metadata': {'hasNext': False},
                }
            return {
                'recipient': {
                    'location': {'city_name': 'Reston', 'state_code': 'VA', 'zip5': '20190'},
                    'business_categories': ['Small Business'],
                },
                'place_of_performance': {'city_name': 'Arlington'},
                'total_outlay': 125000.0,
                'base_and_all_options': 750000.0,
            }

        rows = usaspending.iter_awards(
            usaspending.AwardQuery(include_award_detail=True, max_items=5),
            requester=fake_req,
        )
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['recipientName'], 'ACME CLOUD LLC')
        self.assertEqual(rows[0]['recipientCity'], 'Reston')
        self.assertEqual(rows[0]['recipientBusinessTypes'], ['Small Business'])

    def test_apify_charge_limit_stops(self):
        pushed, charges = [], []

        class FakeCharge:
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
                return FakeCharge(within=len(charges) <= 1)

            async def push_data(self, data):
                pushed.append(data)

        fake_mod = types.ModuleType('apify')
        fake_mod.Actor = FakeActor()
        with patch.dict(sys.modules, {'apify': fake_mod}):
            with patch.object(actor_main, 'iter_awards', return_value=[{'awardId': '1'}, {'awardId': '2'}]):
                asyncio.run(actor_main.run_apify())

        self.assertEqual(charges, ['award-extracted', 'award-extracted'])
        self.assertEqual(pushed, [{'awardId': '1'}])

    def test_regressions_pagination_loans_and_url_encoding(self):
        pages_seen = []
        detail_urls = []

        def fake_req(url, payload):
            if 'spending_by_award' in url:
                pages_seen.append((payload['page'], payload['limit']))
                start = (payload['page'] - 1) * payload['limit']
                rows = [
                    {'Award ID': f'A{i}', 'generated_internal_id': f'ID {i}/X', 'Award Amount': 10.0}
                    for i in range(start, start + 100)
                ]
                return {'results': rows, 'page_metadata': {'hasNext': payload['page'] < 2}}
            detail_urls.append(url)
            return {}

        rows = usaspending.iter_awards(
            usaspending.AwardQuery(include_award_detail=True, max_items=120),
            requester=fake_req,
        )
        self.assertEqual(len(rows), 120)
        self.assertEqual(pages_seen, [(1, 100), (2, 100)])
        self.assertTrue(detail_urls[0].endswith('/ID%200%2FX/'))
        self.assertTrue(rows[0]['usaSpendingUrl'].endswith('/ID%200%2FX'))

        loan_payload = usaspending.build_search_payload(usaspending.AwardQuery(award_category='loans'), page=1, limit=25)
        self.assertIn('Loan Value', loan_payload['fields'])
        self.assertEqual(loan_payload['sort'], 'Loan Value')
        loan_rec = usaspending.normalize_award({'Award ID': 'L1', 'Loan Value': 250000.0, 'Award Amount': None})
        self.assertEqual(loan_rec['awardAmountUsd'], 250000.0)


if __name__ == '__main__':
    unittest.main()
