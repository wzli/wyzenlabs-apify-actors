# Wyzen Labs — Apify Actors & MCP Tools

Lightweight, deterministic data Actors and Model Context Protocol (MCP) tools powered by official public registries, regulatory filings, and open internet protocols—zero headless browsers or residential proxies.

## Published Actors on Apify Store

| Actor | Upstream Source | Pricing (Pay-Per-Event) | Apify Store |
| :--- | :--- | :--- | :--- |
| **SEC EDGAR Form D & Capital-Raise Intelligence** | SEC EDGAR `efts.sec.gov` + `primary_doc.xml` | `$0.004 / filing` (no start fee) | [Run on Apify](https://apify.com/wyzenlabs/sec-edgar-form-d-intelligence) |
| **Domain RDAP, Availability, Email Auth & TLS Inspector** | IANA RDAP + Cloudflare DoH + TLS + HTTP headers | `$0.002 / domain` (no start fee) | [Run on Apify](https://apify.com/wyzenlabs/domain-rdap-dns-email-intelligence) |
| **Sitemap, `llms.txt`, Broken-Link & SEO/GEO Audit** | `robots.txt` + `llms.txt` + XML/gzip sitemaps + HTML | `$0.002 / URL` (no start fee) | [Run on Apify](https://apify.com/wyzenlabs/sitemap-llms-txt-seo-geo-audit) |
| **USASpending Federal Contracts & Grants Intelligence** | Official USASpending.gov v2 API | `$0.003 / award` (no start fee) | [Run on Apify](https://apify.com/wyzenlabs/usaspending-federal-contracts-grants) |
| **Greenhouse, Lever & Ashby ATS Career Jobs Feed** | Greenhouse, Lever & Ashby public JSON APIs | `$0.002 / job` (no start fee) | [Run on Apify](https://apify.com/wyzenlabs/ats-career-jobs-intelligence) |
| **Website Contacts, Emails, Socials & Tech Stack Enricher** | Direct HTTP HTML/headers + JSON-LD + `/contact` | `$0.002 / website` (no start fee) | [Run on Apify](https://apify.com/wyzenlabs/website-contacts-tech-stack-enricher) |

## Use with MCP Clients

All six Actors expose schemas compatible with Apify's hosted MCP server (`https://mcp.apify.com`), allowing Claude, Cursor, Codex, and custom agents to invoke them on demand with Pay-Per-Event metering.

## Local CLI Usage

Each directory in this repository runs standalone with Python 3.12+ standard library only (`apify` SDK is only used when running inside Apify Cloud):

```bash
python3 sec-form-d/main.py '{"dateRange":"7d","excludePooledFunds":true,"maxItems":5}'
python3 domain-intel/main.py '{"domains":["stripe.com","apify.com"],"maxItems":5}'
python3 site-audit-llms/main.py '{"startUrls":["https://docs.apify.com"],"discoverFromSitemap":false,"maxUrls":3}'
python3 usaspending-contracts/main.py '{"awardCategory":"contracts","daysBack":30,"maxItems":5}'
python3 ats-jobs/main.py '{"boards":["greenhouse:stripe","ashby:linear"],"maxItems":5}'
python3 website-enricher/main.py '{"urls":["https://apify.com","https://stripe.com"],"maxItems":5}'
```
