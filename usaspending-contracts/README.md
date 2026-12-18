# USASpending Federal Contracts & Grants Intelligence

Query official US federal contracts, IDVs, grants, and loans directly from the public **USASpending.gov API**—no API keys, scraping proxies, or browser overhead.

## What it extracts per award

* `awardId`, `generatedInternalId`, `usaSpendingUrl`, `awardType`
* `recipientName`, `recipientUei` (and optional `recipientCity`, `recipientState`, `recipientZip`, `recipientBusinessTypes`)
* `awardAmountUsd`, `awardingAgency`, `awardingSubAgency`, `fundingAgency`
* `naicsCode`, `pscCode`, `placeState`, `placeCountry`, `startDate`, `endDate`, `description`

## Pricing

Pay-Per-Event: `$0.003` per award returned (`award-extracted`) with **no start fee**.
