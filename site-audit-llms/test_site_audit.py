import asyncio
import gzip
import json
import sys
import tempfile
import types
import unittest
import urllib.error
from io import BytesIO
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import site_audit
import main as actor_main


SAMPLE_HTML = b"""<!doctype html>
<html lang="en">
<head>
  <title>Example Product Page</title>
  <meta name="description" content="Fast deterministic tooling.">
  <link rel="canonical" href="https://example.com/product">
  <meta property="og:title" content="Example OG">
  <meta name="twitter:card" content="summary">
  <script type="application/ld+json">{"@context":"https://schema.org","@type":"SoftwareApplication"}</script>
</head>
<body>
  <h1>Example Product</h1>
  <p>Hello world with five words.</p>
  <a href="/ok">OK</a>
  <a href="https://example.com/broken">Broken</a>
</body>
</html>
"""


class SiteAuditTests(unittest.TestCase):
    def test_gzip_sitemap_and_index(self):
        sub_xml = gzip.compress(b"""<?xml version="1.0"?>
        <urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
          <url><loc>https://example.com/a</loc></url>
          <url><loc>https://example.com/b</loc></url>
        </urlset>""")
        subs, pages = site_audit.parse_sitemap_urls(sub_xml)
        self.assertEqual(subs, [])
        self.assertEqual(pages, ['https://example.com/a', 'https://example.com/b'])

    def test_full_audit_with_fake_fetcher(self):
        idx_xml = b"""<sitemapindex><sitemap><loc>https://example.com/sub.xml</loc></sitemap></sitemapindex>"""
        sub_xml = b"""<urlset><url><loc>https://example.com/product</loc></url></urlset>"""

        def fake_fetch(url, *, method='GET', timeout=10.0):
            if url.endswith('/robots.txt'):
                return 200, url, {}, b'User-agent: *\nSitemap: https://example.com/idx.xml\n', 5.0
            if url.endswith('/llms.txt'):
                return 200, url, {}, b'# Example\n> Summary\n', 4.0
            if url.endswith('/llms-full.txt'):
                return 404, url, {}, b'', 4.0
            if url.endswith('/idx.xml'):
                return 200, url, {}, idx_xml, 5.0
            if url.endswith('/sub.xml'):
                return 200, url, {}, sub_xml, 5.0
            if url.endswith('/broken'):
                return 404, url, {}, b'', 3.0
            if url.endswith('/ok'):
                return 200, url, {}, b'', 3.0
            return 200, url, {'content-type': 'text/html; charset=utf-8'}, SAMPLE_HTML, 12.0

        rows = site_audit.run_audit(['https://example.com'], discover_from_sitemap=True, check_broken_links=True, max_urls=10, fetcher=fake_fetch)
        self.assertEqual(len(rows), 2)
        first = rows[0]
        self.assertTrue(first['hasLlmsTxt'])
        self.assertFalse(first['hasLlmsFullTxt'])
        self.assertEqual(first['jsonLdTypes'], ['SoftwareApplication'])
        self.assertEqual(first['brokenLinksCount'], 1)
        self.assertEqual(first['brokenLinks'][0]['url'], 'https://example.com/broken')
        self.assertGreaterEqual(first['seoGeoScore'], 90)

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
                return {'startUrls': ['https://example.com'], 'maxUrls': 5}

            async def charge(self, event_name):
                charges.append(event_name)
                return FakeCharge(within=len(charges) <= 1)

            async def push_data(self, data):
                pushed.append(data)

        fake_mod = types.ModuleType('apify')
        fake_mod.Actor = FakeActor()
        with patch.dict(sys.modules, {'apify': fake_mod}):
            with patch.object(actor_main, 'run_audit', return_value=[{'url': 'a'}, {'url': 'b'}]):
                asyncio.run(actor_main.run_apify())

        self.assertEqual(charges, ['url-audited', 'url-audited'])
        self.assertEqual(pushed, [{'url': 'a'}])

    def test_regressions_svg_title_error_score_text_files_and_head_fallback(self):
        html_doc = b"""<html><head><title>Real Title</title></head>
        <body><h1><svg><title>Icon</title></svg>Welcome</h1><a href="/x">X</a></body></html>"""
        parser = site_audit._HtmlExtractor('https://example.com')
        parser.feed(html_doc.decode())
        self.assertEqual(parser.title, 'Real Title')
        self.assertEqual(parser.h1s, ['Welcome'])

        calls = []

        def fake_fetch(url, *, method='GET', timeout=10.0):
            calls.append((url, method))
            if url.endswith('/robots.txt'):
                return 200, url, {'content-type': 'text/html'}, b'<html>SPA</html>', 1.0
            if url.endswith('/llms.txt'):
                return 200, url, {'content-type': 'text/plain'}, b'# OK', 1.0
            if url.endswith('/llms-full.txt'):
                return 200, url, {'content-type': 'text/plain'}, b'   ', 1.0
            if url.endswith('/x') and method == 'HEAD':
                return 403, url, {}, b'', 1.0
            if url.endswith('/x') and method == 'GET':
                return 200, url, {}, b'ok', 1.0
            if url.endswith('/missing'):
                return 404, url, {'content-type': 'text/html'}, html_doc, 1.0
            if url.endswith('.xml'):
                return 404, url, {}, b'', 1.0
            return 200, url, {'content-type': 'text/html'}, html_doc, 1.0

        meta = site_audit.inspect_site_root('https://example.com', fetcher=fake_fetch)
        self.assertFalse(meta['hasRobotsTxt'])
        self.assertTrue(meta['hasLlmsTxt'])
        self.assertFalse(meta['hasLlmsFullTxt'])

        err_rec = site_audit.audit_url('https://example.com/missing', site_meta=meta, fetcher=fake_fetch)
        self.assertEqual(err_rec['seoGeoScore'], 0)

        ok_rec = site_audit.audit_url('https://example.com/', site_meta=meta, max_links_to_check=99, fetcher=fake_fetch)
        self.assertEqual(ok_rec['brokenLinksCount'], 0)
        self.assertEqual(ok_rec['brokenLinksChecked'], 1)
        self.assertIn(('https://example.com/x', 'GET'), calls)

    def test_security_ssrf_gzip_bomb_and_http_error_final_url(self):
        with tempfile.NamedTemporaryFile(suffix='.html') as tf:
            tf.write(b'<html>secret</html>')
            tf.flush()
            code, _, _, body, _ = site_audit._default_fetch(f'file://{tf.name}')
            self.assertEqual(code, 0)
            self.assertEqual(body, b'')

        for blocked in ('http://127.0.0.1/', 'http://169.254.169.254/latest/meta-data/'):
            code, _, _, _, _ = site_audit._default_fetch(blocked)
            self.assertEqual(code, 0)

        bomb = gzip.compress(b'A' * (site_audit.MAX_DECOMPRESSED_BYTES + 1024))
        with self.assertRaises(ValueError):
            site_audit.parse_sitemap_urls(bomb)

        err = urllib.error.HTTPError('https://final.example/missing', 404, 'Not Found', {}, BytesIO(b''))

        class FakeOpener:
            def open(self, req, timeout=10.0):
                raise err

        with patch.object(site_audit, '_validate_public_url', return_value=None):
            with patch.object(site_audit.urllib.request, 'build_opener', return_value=FakeOpener()):
                code, final_url, _, _, _ = site_audit._default_fetch('https://start.example/old')
        self.assertEqual(code, 404)
        self.assertEqual(final_url, 'https://final.example/missing')


if __name__ == '__main__':
    unittest.main()
