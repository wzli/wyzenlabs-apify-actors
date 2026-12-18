"""Apify Actor entrypoint for Greenhouse, Lever & Ashby ATS Career Jobs Feed."""

from __future__ import annotations

import asyncio
import json
import sys
from ats_jobs import AtsQuery, iter_ats_jobs


def _build_query(inp: dict) -> AtsQuery:
    return AtsQuery(
        boards=tuple(inp.get('boards') or ('greenhouse:stripe', 'ashby:linear', 'lever:palantir')),
        default_ats=str(inp.get('defaultAts', 'greenhouse')),
        keywords=tuple(inp.get('keywords') or ()),
        remote_only=bool(inp.get('remoteOnly', False)),
        include_description=bool(inp.get('includeDescription', False)),
        max_items=int(inp.get('maxItems', 50) or 50),
    )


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
        q = _build_query(inp)
        delivered = 0
        for rec in iter_ats_jobs(q):
            charge = await Actor.charge(event_name='job-extracted')
            if _limit_reached(charge):
                Actor.log.warning('User max total charge limit reached; stopping cleanly.')
                break
            await Actor.push_data(rec)
            delivered += 1
        Actor.log.info(f'Delivered {delivered} ATS job listings.')


def run_cli(raw_args: list[str]) -> int:
    inp = json.loads(raw_args[0]) if raw_args else {}
    rows = list(iter_ats_jobs(_build_query(inp)))
    print(json.dumps(rows, indent=2))
    return 0


if __name__ == '__main__':
    try:
        import apify  # noqa: F401
        asyncio.run(run_apify())
    except ImportError:
        raise SystemExit(run_cli(sys.argv[1:]))
