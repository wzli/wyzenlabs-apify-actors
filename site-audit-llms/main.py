"""Apify Actor entrypoint for Sitemap, llms.txt, Broken-Link & SEO/GEO Technical Audit."""

from __future__ import annotations

import asyncio
import json
import sys
from site_audit import run_audit


def _limit_reached(charge_result: object) -> bool:
    if charge_result is None:
        return False
    if getattr(charge_result, 'event_charge_limitReached', False):
        return True
    if getattr(charge_result, 'event_charge_limit_reached', False):
        return True
    return getattr(charge_result, 'chargeable_within_limit', True) is False


async def run_apify() -> None:
    from apify import Actor

    async with Actor:
        inp = await Actor.get_input() or {}
        start_urls = inp.get('startUrls') or []
        if not start_urls:
            Actor.log.warning('No startUrls provided.')
            return

        records = await asyncio.get_running_loop().run_in_executor(
            None,
            lambda: run_audit(
                start_urls,
                discover_from_sitemap=bool(inp.get('discoverFromSitemap', True)),
                check_broken_links=bool(inp.get('checkBrokenLinks', True)),
                max_urls=int(inp.get('maxUrls', 50) or 50),
            ),
        )

        delivered = 0
        for rec in records:
            charge = await Actor.charge(event_name='url-audited')
            if _limit_reached(charge):
                Actor.log.warning('User max total charge limit reached; stopping.')
                break
            await Actor.push_data(rec)
            delivered += 1

        Actor.log.info(f'Delivered {delivered} site audit records.')


def run_cli(raw_args: list[str]) -> int:
    inp = json.loads(raw_args[0]) if raw_args else {}
    rows = run_audit(
        inp.get('startUrls') or [],
        discover_from_sitemap=bool(inp.get('discoverFromSitemap', True)),
        check_broken_links=bool(inp.get('checkBrokenLinks', True)),
        max_urls=int(inp.get('maxUrls', 10) or 10),
    )
    print(json.dumps(rows, indent=2))
    return 0


if __name__ == '__main__':
    try:
        import apify  # noqa: F401
        asyncio.run(run_apify())
    except ImportError:
        raise SystemExit(run_cli(sys.argv[1:]))
