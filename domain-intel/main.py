"""Apify Actor entrypoint for Domain RDAP, DNS, Email-Auth, and TLS Intelligence."""

from __future__ import annotations

import asyncio
import json
import sys
from domain_intel import expand_targets, inspect_domain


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
        targets = expand_targets(
            inp.get('domains') or [],
            inp.get('namePrefixes') or [],
            inp.get('tlds') or [],
            max_items=int(inp.get('maxItems', 100) or 100),
        )
        include_dns = bool(inp.get('includeDnsAndEmailAuth', True))
        include_tls_http = bool(inp.get('includeTlsAndHttp', True))
        only_definite = bool(inp.get('chargeOnlyDefiniteStatus', True))

        if not targets:
            Actor.log.warning('No valid domains provided.')
            return

        loop = asyncio.get_running_loop()
        sem = asyncio.Semaphore(8)

        async def check_one(dom: str) -> dict:
            async with sem:
                try:
                    return await loop.run_in_executor(
                        None,
                        lambda: inspect_domain(dom, include_dns=include_dns, include_tls_http=include_tls_http),
                    )
                except Exception as exc:
                    return {'domain': dom, 'registrationStatus': 'error', 'error': str(exc)[:160]}

        tasks = [asyncio.create_task(check_one(d)) for d in targets]
        delivered = 0
        for coro in asyncio.as_completed(tasks):
            rec = await coro
            status = str(rec.get('registrationStatus', ''))
            should_charge = (status in {'registered', 'available'}) if only_definite else (status != 'error')
            if should_charge:
                charge = await Actor.charge(event_name='domain-checked')
                if _limit_reached(charge):
                    Actor.log.warning('User max total charge limit reached; stopping.')
                    for t in tasks:
                        t.cancel()
                    break
            await Actor.push_data(rec)
            delivered += 1

        Actor.log.info(f'Delivered {delivered} domain intelligence records.')


def run_cli(raw_args: list[str]) -> int:
    inp = json.loads(raw_args[0]) if raw_args else {}
    targets = expand_targets(
        inp.get('domains') or [],
        inp.get('namePrefixes') or [],
        inp.get('tlds') or [],
        max_items=int(inp.get('maxItems', 25) or 25),
    )
    rows = [
        inspect_domain(
            d,
            include_dns=bool(inp.get('includeDnsAndEmailAuth', True)),
            include_tls_http=bool(inp.get('includeTlsAndHttp', True)),
        )
        for d in targets
    ]
    print(json.dumps(rows, indent=2))
    return 0


if __name__ == '__main__':
    try:
        import apify  # noqa: F401
        asyncio.run(run_apify())
    except ImportError:
        raise SystemExit(run_cli(sys.argv[1:]))
