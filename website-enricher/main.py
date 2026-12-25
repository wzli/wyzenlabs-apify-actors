"""Apify Actor entrypoint for Website Contacts, Socials & Tech Stack Enricher."""

from __future__ import annotations

import asyncio
import json
import sys
from enricher import MAX_URLS_LIMIT, enrich_website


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
        raw_urls = inp.get('urls') or []
        crawl_contact = bool(inp.get('crawlContactPage', True))
        max_items = max(1, min(int(inp.get('maxItems', 50) or 50), MAX_URLS_LIMIT))
        urls = [str(u) for u in raw_urls[:max_items] if str(u).strip()]
        if not urls:
            Actor.log.warning('No URLs provided.')
            return

        loop = asyncio.get_running_loop()
        sem = asyncio.Semaphore(8)

        async def run_one(u: str) -> dict:
            async with sem:
                return await loop.run_in_executor(None, lambda: enrich_website(u, crawl_contact_page=crawl_contact))

        tasks = [asyncio.create_task(run_one(u)) for u in urls]
        delivered = 0
        for coro in asyncio.as_completed(tasks):
            rec = await coro
            if rec.get('statusCode') is not None:
                charge = await Actor.charge(event_name='website-enriched')
                if _limit_reached(charge):
                    Actor.log.warning('User max total charge limit reached; stopping cleanly.')
                    for t in tasks:
                        t.cancel()
                    break
            await Actor.push_data(rec)
            delivered += 1

        Actor.log.info(f'Delivered {delivered} enriched website records.')


def run_cli(raw_args: list[str]) -> int:
    inp = json.loads(raw_args[0]) if raw_args else {}
    max_items = max(1, min(int(inp.get('maxItems', 50) or 50), MAX_URLS_LIMIT))
    urls = [str(u) for u in (inp.get('urls') or [])[:max_items] if str(u).strip()]
    rows = [enrich_website(u, crawl_contact_page=bool(inp.get('crawlContactPage', True))) for u in urls]
    print(json.dumps(rows, indent=2))
    return 0


if __name__ == '__main__':
    try:
        import apify  # noqa: F401
        asyncio.run(run_apify())
    except ImportError:
        raise SystemExit(run_cli(sys.argv[1:]))
