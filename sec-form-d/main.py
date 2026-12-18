"""Apify Actor entrypoint with Pay-Per-Event charging and local CLI fallback."""

from __future__ import annotations

import asyncio
import json
import sys
from form_d import FormDQuery, iter_form_d_records


def _build_query(actor_input: dict) -> FormDQuery:
    return FormDQuery(
        date_range=str(actor_input.get('dateRange', '7d')),
        start_date=str(actor_input.get('startDate', '')),
        end_date=str(actor_input.get('endDate', '')),
        query=str(actor_input.get('query', '')),
        states=tuple(actor_input.get('states') or ()),
        industry_groups=tuple(actor_input.get('industryGroups') or ()),
        exclude_pooled_funds=bool(actor_input.get('excludePooledFunds', False)),
        include_amendments=bool(actor_input.get('includeAmendments', False)),
        min_offering_usd=int(actor_input.get('minOfferingUsd', 0) or 0),
        min_sold_usd=int(actor_input.get('minSoldUsd', 0) or 0),
        max_items=int(actor_input.get('maxItems', 25) or 25),
    )


def _limit_reached(charge_result: object) -> bool:
    if charge_result is None:
        return False
    if getattr(charge_result, 'event_charge_limitReached', False):
        return True
    if getattr(charge_result, 'event_charge_limit_reached', False):
        return True
    within = getattr(charge_result, 'chargeable_within_limit', True)
    return within is False


async def run_apify() -> None:
    from apify import Actor

    async with Actor:
        actor_input = await Actor.get_input() or {}
        q = _build_query(actor_input)

        start_charge = await Actor.charge(event_name='actor-start')
        if _limit_reached(start_charge):
            Actor.log.warning('User max total charge limit reached on actor-start.')
            return

        count = 0
        for record in iter_form_d_records(q):
            item_charge = await Actor.charge(event_name='filing-extracted')
            if _limit_reached(item_charge):
                Actor.log.warning('User max total charge limit reached; stopping cleanly.')
                break
            await Actor.push_data(record)
            count += 1

        Actor.log.info(f'Delivered {count} parsed SEC Form D filings.')


def run_cli(raw_args: list[str]) -> int:
    actor_input = json.loads(raw_args[0]) if raw_args else {}
    q = _build_query(actor_input)
    records = list(iter_form_d_records(q))
    print(json.dumps(records, indent=2))
    return 0


if __name__ == '__main__':
    try:
        import apify  # noqa: F401
        asyncio.run(run_apify())
    except ImportError:
        raise SystemExit(run_cli(sys.argv[1:]))
