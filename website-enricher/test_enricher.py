"""Unit tests for website contact, social, and tech-stack enricher."""

from __future__ import annotations

import unittest

from enricher import enrich_website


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


if __name__ == '__main__':
    unittest.main()
