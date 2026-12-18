# Greenhouse, Lever & Ashby ATS Career Jobs Feed

Extract live, structured job openings directly from official company career-site JSON APIs (**Greenhouse**, **Lever**, and **Ashby**) with zero browser overhead or anti-bot proxies.

## Features
- **Multi-ATS normalization:** Query any mix of `greenhouse:<slug>`, `lever:<slug>`, and `ashby:<slug>` in one run.
- **Filterable:** Filter by `keywords`, `remoteOnly`, and `maxItems`.
- **Clean schema & MCP-ready:** Outputs normalized `company`, `ats`, `jobId`, `title`, `department`, `location`, `isRemote`, `employmentType`, `publishedAt`, `compensation`, `applyUrl`, and optional plaintext `descriptionText`.

## Example Input
```json
{
  "boards": ["greenhouse:stripe", "ashby:linear", "lever:palantir"],
  "keywords": ["engineer", "python"],
  "remoteOnly": false,
  "maxItems": 25
}
```

## Pricing (Pay-Per-Event)
- `$0.002` per job listing extracted (`job-extracted`), **no actor start fee**.
