# Sitemap, llms.txt, Broken-Link & SEO/GEO Audit

Lightweight technical SEO and AI-readiness (GEO/AEO) auditor powered by pure HTTP & XML/HTML parsing—no headless browser overhead.

## What it extracts

* **Site AI & Crawler Discovery:** `hasRobotsTxt`, `hasLlmsTxt`, `hasLlmsFullTxt`, `sitemapUrlsDiscovered` (supports nested `sitemapindex` and `.xml.gz` sitemaps)
* **Page SEO & Structured Data:** `title`, `metaDescription`, `canonicalUrl`, `robotsMeta`, `h1Count`, `h1Texts`, `wordCount`, `ogTitle`, `ogImage`, `twitterCard`, `jsonLdTypes`
* **Link Health:** `internalLinksCount`, `externalLinksCount`, `brokenLinksCount`, `brokenLinks` (HTTP 4xx/5xx or failed links)
* **Deterministic Score:** `seoGeoScore` (`0–100`)

## Pricing

Pay-Per-Event: `$0.002` per audited URL (`url-audited`) with **no start fee**.
