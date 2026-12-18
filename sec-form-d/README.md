# SEC EDGAR Form D & Capital-Raise Intelligence

Extracts structured private placement (Reg D) filings directly from official SEC EDGAR search and `primary_doc.xml` filings—no browser automation or third-party proxies required.

## Output fields per filing

* `cik`, `accessionNumber`, `fileDate`, `submissionType`, `isAmendment`
* `entityName`, `entityType`, `jurisdictionOfInc`, `yearOfInc`, `phone`, `address`
* `industryGroup`, `investmentFundType`, `isPooledFund`, `revenueRange`, `federalExemptions`, `securitiesOffered`
* `totalOfferingAmountUsd`, `totalOfferingIndefinite`, `totalAmountSoldUsd`, `totalRemainingUsd`, `minimumInvestmentUsd`, `totalInvestors`, `hasNonAccreditedInvestors`, `dateOfFirstSale`
* `relatedPersons` (`name`, `relationships`, `clarification`, `city`, `state`)
* `filingUrl`, `xmlUrl`

## Pay-Per-Event (PPE) configuration

In Apify Console -> Monetization -> Pay-per-event, configure:
* `actor-start` (e.g., `$0.005`)
* `filing-extracted` (primary event, e.g., `$0.005` per delivered filing)

## Local verification

```bash
python3 -m unittest test_form_d.py
python3 main.py '{"dateRange":"7d","excludePooledFunds":true,"maxItems":3}'
```
