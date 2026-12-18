"""Apify Actor entrypoint for USASpending Federal Contracts & Grants Intelligence."""

from __future__ import annotations

import asyncio
import json
import sys
from usaspending import AwardQuery, iter_awards


def _build_query(inp: dict) -> AwardQuery:
    return AwardQuery(
        award_category=str(inp.get('awardCategory', 'contracts')),
        days_back=int(inp.get('daysBack', 30) or 30),
        start_date=str(inp.get('startDate', '')),
        end_date=str(inp.get('endDate', '')),
        keywords=tuple(inp.get('keywords') or ()),
        naics_codes=tuple(inp.get('naicsCodes') or ()),
        states=tuple(inp.get('states') or ()),
        min_amount_usd=float(inp.get('minAmountUsd', 0) or 0),
        max_amount_usd=float(inp.get('maxAmountUsd', 0) or 0),
        include_award_detail=bool(inp.get('includeAwardDetail', False)),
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
        awards = await asyncio.get_running_loop().run_in_executor(None, lambda: iter_awards(q))

        delivered = 0
        for award in awards:
            charge = await Actor.charge(event_name='award-extracted')
            if _limit_reached(charge):
                Actor.log.warning('User max total charge limit reached; stopping.')
                break
            await Actor.push_data(award)
            delivered += 1

        Actor.log.info(f'Delivered {delivered} USASpending federal awards.')


def run_cli(raw_args: list[str]) -> int:
    inp = json.loads(raw_args[0]) if raw_args else {}
    rows = iter_awards(_build_query(inp))
    print(json.dumps(rows, indent=2))
    return 0


if __name__ == '__main__':
    try:
        import apify  # noqa: F401
        asyncio.run(run_apify())
    except ImportError:
        raise SystemExit(run_cli(sys.argv[1:]))
