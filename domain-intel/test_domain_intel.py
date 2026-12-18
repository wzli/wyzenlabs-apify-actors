import asyncio
import json
import sys
import types
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import domain_intel
import main as actor_main


class DomainIntelTests(unittest.TestCase):
    def test_normalize_and_expand(self):
        self.assertEqual(domain_intel.normalize_domain('https://www.Stripe.com/pricing'), 'stripe.com')
        self.assertIsNone(domain_intel.normalize_domain('not a domain'))
        targets = domain_intel.expand_targets(['https://example.com'], ['acme', 'bad!'], ['com', '.ai'], max_items=10)
        self.assertEqual(targets, ['example.com', 'acme.com', 'acme.ai', 'bad.com', 'bad.ai'])

    def test_email_auth_scoring(self):
        auth = domain_intel.parse_email_auth(
            ['1 aspmx.l.google.com.'],
            ['"v=spf1 include:_spf.google.com -all"'],
            ['"v=DMARC1; p=reject; rua=mailto:dmarc@example.com"'],
            ['"v=BIMI1; l=https://example.com/logo.svg"'],
        )
        self.assertEqual(auth['emailProvider'], 'Google Workspace')
        self.assertEqual(auth['spfPolicy'], 'hardfail')
        self.assertEqual(auth['dmarcPolicy'], 'reject')
        self.assertTrue(auth['hasBimi'])
        self.assertEqual(auth['emailSecurityScore'], 100)

    def test_inspect_registered_and_available(self):
        rdap_ok = json.dumps({
            'events': [
                {'eventAction': 'registration', 'eventDate': '2020-01-01T00:00:00Z'},
                {'eventAction': 'expiration', 'eventDate': '2030-01-01T00:00:00Z'},
            ],
            'entities': [{'roles': ['registrar'], 'vcardArray': ['vcard', [['fn', {}, 'text', 'Cloudflare, Inc.']]]}],
            'nameservers': [{'ldhName': 'ns1.cloudflare.com'}],
            'status': ['client transfer prohibited'],
        }).encode()

        def fake_rdap(dom):
            return (200, rdap_ok) if dom == 'taken.com' else (404, b'{}')

        def fake_doh(name, rtype):
            if rtype == 'NS':
                return ['ns1.cloudflare.com.']
            if rtype == 'MX':
                return ['10 mail.protection.outlook.com.']
            if rtype == 'TXT' and not name.startswith('_'):
                return ['v=spf1 include:spf.protection.outlook.com ~all']
            if rtype == 'TXT' and name.startswith('_dmarc.'):
                return ['v=DMARC1; p=quarantine;']
            return []

        reg = domain_intel.inspect_domain(
            'taken.com',
            rdap_getter=fake_rdap,
            doh_getter=fake_doh,
            tls_getter=lambda d: {'tlsValid': True, 'tlsDaysRemaining': 90},
            http_getter=lambda d: {'httpStatus': 200, 'hasHsts': True},
        )
        self.assertEqual(reg['registrationStatus'], 'registered')
        self.assertEqual(reg['registrar'], 'Cloudflare, Inc.')
        self.assertEqual(reg['dnsProvider'], 'Cloudflare')
        self.assertEqual(reg['emailProvider'], 'Microsoft 365')
        self.assertEqual(reg['dmarcPolicy'], 'quarantine')

        avail = domain_intel.inspect_domain('free12345.com', rdap_getter=fake_rdap)
        self.assertEqual(avail['registrationStatus'], 'available')
        self.assertNotIn('emailSecurityScore', avail)

    def test_apify_only_charges_definite(self):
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
                return {'domains': ['good.com', 'err.com'], 'chargeOnlyDefiniteStatus': True}

            async def charge(self, event_name):
                charges.append(event_name)
                return FakeCharge(within=True)

            async def push_data(self, data):
                pushed.append(data)

        fake_mod = types.ModuleType('apify')
        fake_mod.Actor = FakeActor()

        def fake_inspect(d, **kw):
            return {'domain': d, 'registrationStatus': 'registered' if d == 'good.com' else 'unknown_http_503'}

        with patch.dict(sys.modules, {'apify': fake_mod}):
            with patch.object(actor_main, 'inspect_domain', side_effect=fake_inspect):
                asyncio.run(actor_main.run_apify())

        self.assertEqual(charges, ['domain-checked'])
        self.assertEqual(len(pushed), 2)


if __name__ == '__main__':
    unittest.main()
