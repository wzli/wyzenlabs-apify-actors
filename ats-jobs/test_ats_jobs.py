"""Unit tests for Greenhouse, Lever & Ashby ATS job parser."""

from __future__ import annotations

import unittest

from ats_jobs import AtsQuery, iter_ats_jobs, parse_board_spec


class AtsJobsTests(unittest.TestCase):
    def test_parse_board_spec(self) -> None:
        self.assertEqual(parse_board_spec('ashby:linear'), ('ashby', 'linear'))
        self.assertEqual(parse_board_spec('stripe', 'greenhouse'), ('greenhouse', 'stripe'))
        self.assertIsNone(parse_board_spec('unknown:foo'))

    def test_iter_ats_jobs_normalizes_and_filters(self) -> None:
        def fake_fetch(url: str):
            if 'greenhouse.io' in url:
                return {'jobs': [
                    {'id': 1, 'title': 'Senior Python Engineer', 'departments': [{'name': 'Infra'}], 'location': {'name': 'Remote - US'}, 'absolute_url': 'https://gh/1', 'content': '<p>Build APIs</p>'},
                    {'id': 2, 'title': 'Office Manager', 'departments': [{'name': 'Ops'}], 'location': {'name': 'NYC'}, 'absolute_url': 'https://gh/2', 'content': ''},
                ]}
            if 'lever.co' in url:
                return [{'id': 'l1', 'text': 'Staff Rust Engineer', 'categories': {'department': 'Core', 'location': 'Remote', 'commitment': 'Full-time'}, 'workplaceType': 'remote', 'hostedUrl': 'https://lv/1', 'salaryRange': {'currency': 'USD', 'min': 180000, 'max': 220000, 'interval': 'yr'}}]
            return {'jobs': [{'id': 'a1', 'title': 'Product Designer', 'department': 'Design', 'location': 'SF', 'isRemote': False, 'jobUrl': 'https://ab/1'}]}

        q = AtsQuery(boards=('greenhouse:stripe', 'lever:palantir', 'ashby:linear'), keywords=('engineer',), remote_only=True, include_description=True, max_items=10)
        rows = list(iter_ats_jobs(q, fetcher=fake_fetch))
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]['ats'], 'greenhouse')
        self.assertEqual(rows[0]['descriptionText'], 'Build APIs')
        self.assertEqual(rows[1]['ats'], 'lever')
        self.assertIn('180000-220000', rows[1]['compensation'])


if __name__ == '__main__':
    unittest.main()
