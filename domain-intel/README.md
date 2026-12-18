# Domain RDAP, Availability, Email Auth (SPF/DMARC) & TLS Inspector

Deterministic domain intelligence powered by official IANA RDAP, DNS-over-HTTPS, TLS handshake inspection, and HTTP security headers—zero proxies or headless browsers.

## What it returns per domain

* **RDAP Registration & Availability:** `registrationStatus` (`registered` / `available`), `registrar`, `createdAt`, `expiresAt`, `daysUntilExpiry`, `eppStatuses`
* **DNS & Email Provider:** `dnsProvider` (Cloudflare, AWS Route 53, GoDaddy, etc.), `emailProvider` (Google Workspace, Microsoft 365, Proton, Zoho, etc.), `mxRecords`, `nameservers`
* **Email Authentication Posture:** `hasSpf`, `spfPolicy`, `hasDmarc`, `dmarcPolicy`, `dmarcRua`, `hasBimi`, and deterministic `emailSecurityScore` (`0–100`)
* **TLS & HTTP Security:** `tlsValid`, `tlsIssuer`, `tlsDaysRemaining`, `httpStatus`, `httpsEnabled`, `hasHsts`, `hasCsp`, `hasXFrameOptions`

## Pricing

Pay-Per-Event: `$0.002` per domain checked (`domain-checked`) with **no start fee**; unknown RDAP responses are skipped from billing when `chargeOnlyDefiniteStatus` is enabled.
