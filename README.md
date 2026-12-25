# Wyzen Labs — Apify Actors & MCP Tools

Lightweight, deterministic data Actors and Model Context Protocol (MCP) tools powered by official public registries, regulatory filings, and open internet protocols—zero headless browsers or residential proxies.

Each Actor runs on Python 3.12+ using only the standard library for networking and parsing, with the `apify` SDK used solely for Apify Cloud execution and Pay-Per-Event (PPE) billing.

## Published Actors on Apify Store

| Actor | Upstream Source | Key Inputs | Key Outputs | PPE Event & Price | Apify Store |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **SEC EDGAR Form D & Capital-Raise Intelligence** (`sec-form-d`) | SEC EDGAR `efts.sec.gov` + `primary_doc.xml` | `dateRange`, `startDate`/`endDate`, `query`, `states`, `industryGroups`, `excludePooledFunds`, `includeAmendments`, `minOfferingUsd`, `minSoldUsd`, `maxItems` | `cik`, `accessionNumber`, `fileDate`, `entityName`, `industryGroup`, `isPooledFund`, `totalOfferingAmountUsd`, `totalAmountSoldUsd`, `relatedPersons`, `filingUrl`, `xmlUrl` | `filing-extracted` — `$0.004 / filing` (no start fee)\* | [Run on Apify](https://apify.com/wyzenlabs/sec-edgar-form-d-intelligence) |
| **Domain RDAP, Availability, Email Auth & TLS Inspector** (`domain-intel`) | IANA RDAP (`rdap.org`) + Cloudflare DoH + TLS + HTTP headers | `domains`, `namePrefixes`, `tlds`, `includeDnsAndEmailAuth`, `includeTlsAndHttp`, `chargeOnlyDefiniteStatus`, `maxItems` | `domain`, `registrationStatus`, `registrar`, `expiresAt`, `daysUntilExpiry`, `dnsProvider`, `emailProvider`, `hasSpf`/`spfPolicy`, `hasDmarc`/`dmarcPolicy`, `hasBimi`, `emailSecurityScore`, `tlsValid`, `tlsDaysRemaining`, `httpStatus`, `hasHsts` | `domain-checked` — `$0.002 / domain` (no start fee) | [Run on Apify](https://apify.com/wyzenlabs/domain-rdap-dns-email-intelligence) |
| **Sitemap, `llms.txt`, Broken-Link & SEO/GEO Audit** (`site-audit-llms`) | `robots.txt` + `llms.txt` / `llms-full.txt` + XML/`.xml.gz` sitemaps + HTML | `startUrls` (required), `discoverFromSitemap`, `checkBrokenLinks`, `maxUrls` | `url`, `finalUrl`, `httpStatus`, `responseTimeMs`, `hasRobotsTxt`, `hasLlmsTxt`, `hasLlmsFullTxt`, `sitemapUrlsDiscovered`, `title`, `metaDescription`, `canonicalUrl`, `h1Count`, `wordCount`, `jsonLdTypes`, `brokenLinksCount`, `brokenLinks`, `seoGeoScore` | `url-audited` — `$0.002 / URL` (no start fee) | [Run on Apify](https://apify.com/wyzenlabs/sitemap-llms-txt-seo-geo-audit) |
| **USASpending Federal Contracts & Grants Intelligence** (`usaspending-contracts`) | Official USASpending.gov v2 API | `awardCategory`, `daysBack`, `startDate`/`endDate`, `keywords`, `naicsCodes`, `states`, `minAmountUsd`, `maxAmountUsd`, `includeAwardDetail`, `maxItems` | `awardId`, `generatedInternalId`, `usaSpendingUrl`, `awardType`, `recipientName`, `recipientUei`, `awardAmountUsd`, `awardingAgency`, `naicsCode`, `pscCode`, `placeState`, `startDate`, `endDate`, `description` | `award-extracted` — `$0.003 / award` (no start fee) | [Run on Apify](https://apify.com/wyzenlabs/usaspending-federal-contracts-grants) |
| **Greenhouse, Lever & Ashby ATS Career Jobs Feed** (`ats-jobs`) | Greenhouse, Lever & Ashby public JSON APIs | `boards`, `defaultAts`, `keywords`, `remoteOnly`, `includeDescription`, `maxItems` | `company`, `ats`, `jobId`, `title`, `department`, `location`, `isRemote`, `employmentType`, `publishedAt`, `compensation`, `applyUrl`, `descriptionText` | `job-extracted` — `$0.002 / job` (no start fee) | [Run on Apify](https://apify.com/wyzenlabs/ats-career-jobs-intelligence) |
| **Website Contacts, Emails, Socials & Tech Stack Enricher** (`website-enricher`) | Direct HTTP HTML/headers + JSON-LD + optional `/contact` or `/about` | `urls`, `crawlContactPage`, `maxItems` | `url`, `domain`, `statusCode`, `title`, `companyName`, `emails`, `phones`, `socialLinks`, `techStack`, `contactPageCrawled` | `website-enriched` — `$0.002 / website` (no start fee) | [Run on Apify](https://apify.com/wyzenlabs/website-contacts-tech-stack-enricher) |

> **Pricing & Schema Notes**
>
> - No `pay_per_event.json` files are committed in this repository; PPE event names above are verified from each Actor's `main.py` (`Actor.charge(event_name=...)`), and per-event USD prices reflect the published Apify Store listings.
> - \*[`sec-form-d/README.md`](sec-form-d/README.md) still documents a legacy `actor-start` event (e.g., `$0.005`) and `filing-extracted` (e.g., `$0.005`). In actual code, [`sec-form-d/main.py`](sec-form-d/main.py) only charges `filing-extracted` (no `actor-start` call), matching the no-start-fee structure listed in this table (`$0.004 / filing` per the existing root README).
> - [`website-enricher/.actor/actor.json`](website-enricher/.actor/actor.json) and [`website-enricher/README.md`](website-enricher/README.md) describe "35+ tech stack signatures"; [`website-enricher/enricher.py`](website-enricher/enricher.py) currently checks 35 signatures (7 HTTP header checks + 28 HTML/script `TECH_SIGNATURES`).

### Actor Highlights & Defaults

| Actor Directory | Dataset Output Key | Default / Max Items | Notable Behavior |
| :--- | :--- | :--- | :--- |
| [`sec-form-d/`](sec-form-d/README.md) | `filings` | `25` / `500` (`dateRange`: `7d`) | Enforces `MIN_REQUEST_DELAY = 0.2` s (≤5 req/s) against SEC EDGAR; parses `primary_doc.xml` including `relatedPersons`, `useOfProceeds`, `securitiesOffered`, and `federalExemptions`. |
| [`domain-intel/`](domain-intel/README.md) | `domains` | `100` / `500` (CLI default: `25`) | Expands optional `namePrefixes × tlds` matrices; skips charging unknown/error RDAP statuses when `chargeOnlyDefiniteStatus` is `true` (default). Scores email authentication `0–100`. |
| [`site-audit-llms/`](site-audit-llms/README.md) | `audits` | `50` / `500` (CLI default: `10`) | Supports nested `sitemapindex` (depth up to 3) and `.xml.gz` sitemaps; checks up to 15 outgoing links per page via HEAD (falling back to GET on HTTP 405). Computes `seoGeoScore` (`0–100`). |
| [`usaspending-contracts/`](usaspending-contracts/README.md) | `awards` | `50` / `500` (`daysBack`: `30`) | Searches `contracts`, `idvs`, `grants`, or `loans`; setting `includeAwardDetail: true` fetches `/api/v2/awards/` for `recipientCity`, `recipientState`, `recipientZip`, `recipientBusinessTypes`, `placeCity`, `totalOutlaysUsd`, and `baseAndAllOptionsUsd`. |
| [`ats-jobs/`](ats-jobs/README.md) | `jobs` | `50` / `1000` (`defaultAts`: `greenhouse`) | Accepts `greenhouse:<slug>`, `lever:<slug>`, `ashby:<slug>`, or plain slugs via `defaultAts`; `includeDescription: true` appends plaintext `descriptionText` (first 3,000 chars). |
| [`website-enricher/`](website-enricher/README.md) | `companies` | `50` / `500` (`crawlContactPage`: `true`) | Extracts `mailto:`, plaintext, and obfuscated `[at]`/`(dot)` emails (asset/placeholder-filtered), US phone patterns, `Organization` JSON-LD metadata, 6 social platforms, and 35 tech signatures. Unreachable URLs (`statusCode: null`) are not charged. |

## Architecture & Shared Design

All six Actors follow the same standalone layout and runtime model:

- **Zero-browser stdlib core:** Core modules rely strictly on Python 3.12+ standard library packages (`urllib`, `xml.etree.ElementTree`, `html.parser`, `gzip`, `ssl`, `socket`, `json`, `re`, `concurrent.futures`)—no Playwright/Puppeteer, external HTTP clients, or proxy pools.
- **Minimal runtime dependency:** Each `requirements.txt` installs only the Apify SDK (`apify>=2.0.0,<4.0.0` in `domain-intel`, `sec-form-d`, `site-audit-llms`, and `usaspending-contracts`; `apify>=2.0.0` in `ats-jobs` and `website-enricher`).
- **Dual Apify Cloud + CLI entrypoint:** Every `main.py` checks `import apify` at startup. Inside Apify Cloud (or when `apify` is installed), it executes `run_apify()`, charges the Actor's PPE event per billable item via `Actor.charge(event_name=...)`, stops cleanly when `_limit_reached()` detects the user's spend cap (`event_charge_limitReached`, `event_charge_limit_reached`, or `chargeable_within_limit is False`), and pushes items with `Actor.push_data()`. When `apify` is absent (`ImportError`), `main.py` falls back to `run_cli(sys.argv[1:])`, parsing a single JSON input argument and printing JSON results to stdout.
- **Bounded concurrency & politeness:** `domain-intel/main.py` and `website-enricher/main.py` throttle concurrent executor tasks with `asyncio.Semaphore(8)`; `site-audit-llms/site_audit.py` uses `ThreadPoolExecutor` (default `concurrency=6`, capped at `12`); `sec-form-d/form_d.py` paces EDGAR requests with `MIN_REQUEST_DELAY = 0.2` s.
- **Self-contained Actor directories:** Each Actor directory includes `.actor/` (`actor.json`, `input_schema.json`, `output_schema.json`, `dataset_schema.json`), `Dockerfile` (`FROM apify/actor-python:3.12`), `requirements.txt`, `main.py`, a single core parser/client module, `test_*.py`, and a per-Actor `README.md`.

## Use with MCP Clients

All six Actors expose schemas compatible with Apify's hosted MCP server (`https://mcp.apify.com`), allowing Claude, Cursor, Codex, and custom agents to invoke them on demand with Pay-Per-Event metering.

| Apify Actor ID | Tool Purpose |
| :--- | :--- |
| `wyzenlabs/sec-edgar-form-d-intelligence` | Query SEC Form D private placement filings and XML details |
| `wyzenlabs/domain-rdap-dns-email-intelligence` | Check domain availability, RDAP metadata, SPF/DMARC/BIMI, TLS & HTTP headers |
| `wyzenlabs/sitemap-llms-txt-seo-geo-audit` | Audit sitemaps, `llms.txt`, broken links, structured data & SEO/GEO score |
| `wyzenlabs/usaspending-federal-contracts-grants` | Search US federal contracts, IDVs, grants & loans on USASpending.gov |
| `wyzenlabs/ats-career-jobs-intelligence` | Pull normalized job listings from Greenhouse, Lever & Ashby APIs |
| `wyzenlabs/website-contacts-tech-stack-enricher` | Extract company emails, phones, social links, JSON-LD & tech stack |

## Local Development & Testing

Requirements: **Python 3.12+** (matching `FROM apify/actor-python:3.12` in every `Dockerfile`).

### Run Unit Tests

All tests use `unittest` with mocked/fake transports (no live network required):

```bash
(cd ats-jobs && python3 -m unittest discover -v)
(cd domain-intel && python3 -m unittest discover -v)
(cd sec-form-d && python3 -m unittest discover -v)
(cd site-audit-llms && python3 -m unittest discover -v)
(cd usaspending-contracts && python3 -m unittest discover -v)
(cd website-enricher && python3 -m unittest discover -v)
```

### Syntax Check

```bash
python3 -m py_compile */*.py
```

### Local CLI Usage

When `apify` is not installed in the active Python environment, each `main.py` runs standalone via the standard library and accepts a JSON object as its first CLI argument:

```bash
python3 sec-form-d/main.py '{"dateRange":"7d","excludePooledFunds":true,"maxItems":5}'
python3 domain-intel/main.py '{"domains":["stripe.com","apify.com"],"maxItems":5}'
python3 site-audit-llms/main.py '{"startUrls":["https://docs.apify.com"],"discoverFromSitemap":false,"maxUrls":3}'
python3 usaspending-contracts/main.py '{"awardCategory":"contracts","daysBack":30,"maxItems":5}'
python3 ats-jobs/main.py '{"boards":["greenhouse:stripe","ashby:linear"],"maxItems":5}'
python3 website-enricher/main.py '{"urls":["https://apify.com","https://stripe.com"],"maxItems":5}'
```

### Docker Build

Each Actor builds independently from its directory (`ats-jobs` and `website-enricher` invoke `CMD ["python3", "-m", "main"]`; the other four invoke `CMD ["python3", "main.py"]`):

```bash
docker build -t wyzenlabs/sec-form-d ./sec-form-d
```

## Project Structure

| Directory | Core Module | Entrypoint | Tests | Schemas (`.actor/`) | Icon (`assets/`) |
| :--- | :--- | :--- | :--- | :--- | :--- |
| [`ats-jobs/`](ats-jobs/README.md) | `ats_jobs.py` | `main.py` | `test_ats_jobs.py` | `actor.json`, `input_schema.json`, `output_schema.json`, `dataset_schema.json` | `assets/ats-jobs.png` |
| [`domain-intel/`](domain-intel/README.md) | `domain_intel.py` | `main.py` | `test_domain_intel.py` | `actor.json`, `input_schema.json`, `output_schema.json`, `dataset_schema.json` | `assets/domain-intel.png` |
| [`sec-form-d/`](sec-form-d/README.md) | `form_d.py` | `main.py` | `test_form_d.py` | `actor.json`, `input_schema.json`, `output_schema.json`, `dataset_schema.json` | `assets/sec-form-d.png` |
| [`site-audit-llms/`](site-audit-llms/README.md) | `site_audit.py` | `main.py` | `test_site_audit.py` | `actor.json`, `input_schema.json`, `output_schema.json`, `dataset_schema.json` | `assets/site-audit-llms.png` |
| [`usaspending-contracts/`](usaspending-contracts/README.md) | `usaspending.py` | `main.py` | `test_usaspending.py` | `actor.json`, `input_schema.json`, `output_schema.json`, `dataset_schema.json` | `assets/usaspending-contracts.png` |
| [`website-enricher/`](website-enricher/README.md) | `enricher.py` | `main.py` | `test_enricher.py` | `actor.json`, `input_schema.json`, `output_schema.json`, `dataset_schema.json` | `assets/website-enricher.png` |

Each directory also contains `Dockerfile`, `requirements.txt`, and `README.md`.
