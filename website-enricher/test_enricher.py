"""Unit tests for website contact, social, and tech-stack enricher."""

from __future__ import annotations

import io
import json
import sys
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import enricher
import main as actor_main
from enricher import detect_tech_stack, enrich_website, extract_emails, normalize_url


class EnricherTests(unittest.TestCase):
    def test_enrich_extracts_tech_socials_and_follows_contact_page(self) -> None:
        pages = {
            'https://acme.test/': (
                200,
                {'server': 'cloudflare', 'cf-ray': '123'},
                '<html><head><title>Acme Corp</title>'
                '<script type="application/ld+json">{"@type":"Organization","name":"Acme Inc"}</script>'
                '<script src="https://js.stripe.com/v3/"></script>'
                '<script src="/_next/static/app.js"></script></head>'
                '<body><a href="https://github.com/acme">GH</a><a href="/contact">Contact</a>'
                '<img src="logo@2x.png"></body></html>',
            ),
            'https://acme.test/contact': (
                200,
                {},
                '<html><body>Reach us at sales@acme.test or support [at] acme [dot] test, +1-415-555-0199</body></html>',
            ),
        }

        res = enrich_website('acme.test', fetcher=lambda u: pages[u])
        self.assertEqual(res['domain'], 'acme.test')
        self.assertEqual(res['companyName'], 'Acme Inc')
        self.assertEqual(res['emails'], ['sales@acme.test', 'support@acme.test'])
        self.assertIn('+1-415-555-0199', res['phones'])
        self.assertEqual(res['socialLinks']['github'], 'https://github.com/acme')
        self.assertIn('Cloudflare', res['techStack'])
        self.assertIn('Stripe', res['techStack'])
        self.assertIn('Next.js', res['techStack'])
        self.assertEqual(res['contactPageCrawled'], 'https://acme.test/contact')

    def test_regressions_ga4_ssrf_obfuscated_emails_redirect_and_cli_max_items(self) -> None:
        self.assertNotIn('Google Analytics 4', detect_tech_stack('<div>DEBUG-123</div>', {}))
        self.assertIn('Google Analytics 4', detect_tech_stack('<script src="https://www.googletagmanager.com/gtag/js?id=G-ABC1234567"></script>', {}))
        self.assertIn('Google Analytics 4', detect_tech_stack("gtag('config', 'G-ABC1234567')", {}))

        self.assertIsNone(normalize_url('http://169.254.169.254/latest/meta-data/'))
        self.assertIsNone(normalize_url('http://127.0.0.1/'))
        self.assertIsNone(normalize_url('http://localhost/'))
        self.assertIsNone(normalize_url('file:///etc/passwd'))
        with self.assertRaises(ValueError):
            enricher._validate_public_url('http://127.0.0.1/')

        self.assertEqual(extract_emails('contact me [at] example [dot] com or real [at] acme [dot] test'), ['real@acme.test'])

        def redirect_fetch(url: str):
            if url == 'https://acme.test/':
                return 200, 'https://www.acme.test/home', {}, '<a href="/contact">Contact</a>'
            if url == 'https://www.acme.test/contact':
                return 200, url, {}, 'hello@acme.test'
            raise AssertionError(f'Unexpected URL: {url}')

        res = enrich_website('acme.test', fetcher=redirect_fetch)
        self.assertEqual(res['contactPageCrawled'], 'https://www.acme.test/contact')
        self.assertEqual(res['emails'], ['hello@acme.test'])

        with patch.object(actor_main, 'enrich_website', side_effect=lambda u, **kw: {'url': u}) as mock_enrich:
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = actor_main.run_cli([json.dumps({'urls': ['a.test', 'b.test', 'c.test'], 'maxItems': 1})])
        self.assertEqual(rc, 0)
        self.assertEqual(mock_enrich.call_count, 1)
        self.assertEqual(json.loads(buf.getvalue()), [{'url': 'a.test'}])


if __name__ == '__main__':
    unittest.main()
