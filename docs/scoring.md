# Scoring methodology

The score is a **transparent checklist**, not an industry standard or a measure of citation probability. The llms.txt and Markdown checks are explicitly **emerging, optional signals**: they measure discoverability and delivery conventions, not evidence that a major crawler consumes them. They remain provisional contributors to the score and should not be interpreted as standards-based requirements. Maximum points sum to 100. Each check returns its evidence and recommendation. The initial weights are provisional and may change only with a documented release note.

## Principles

- Separate facts from interpretation: every scored result has structured evidence.
- Treat crawler purposes independently. Training crawlers, search crawlers, and user-triggered fetchers have different implications.
- Do not penalize a site's deliberate training opt-out as if it were search invisibility.
- Missing robots.txt means no robots-based restriction is declared; it is not equivalent to an explicit allow policy.
- State what is not tested: no JavaScript execution, crawler-IP emulation, full schema.org validation, or ranking/citation prediction.

## Current allocation

| Check | Points | Rationale |
|---|---:|---|
| robots.txt AI crawler policy | 20 | Search and user-fetch access influence discoverability and live retrieval; training policy is shown separately. |
| Sitemap | 10 | Aids URL discovery. The current implementation checks standard `/sitemap.xml` and reports declarations; it does not fetch every nonstandard sitemap URL. |
| llms.txt | 20 | Checks basic proposal structure, bounded same-origin targets, and full-file presence/structure. llms.txt is an emerging proposal, not a formal web standard. |
| Markdown | 15 | Checks machine-discovery signals and content negotiation. Missing mirror is not necessarily a crawler failure. |
| JSON-LD | 15 | Checks parseable structured data and discovered types; not semantic correctness. |
| Metadata | 10 | Common page identification and preview signals. |
| Initial HTML | 10 | Measures whether useful text and basic structure are in the fetched HTML without browser execution. |

## Interpretation

The score should be used to prioritize fixable technical observations, not to compare unrelated site types as though they were equivalent. A site may intentionally disallow training while permitting search agents. A scanner cannot verify crawler behavior across all IPs, CDN rules, cookies, or request contexts. Grade bands are a convenience only.

Please open an issue before proposing major scoring changes. Reports should include a reproducible fixture or source explaining why a check is technically meaningful.


## Robots and security details

Robots fetch outcomes are distinguished: 4xx means unavailable/missing and is treated as unspecified; a successful empty file is also unspecified. RFC 9309 requires crawlers to assume complete disallow during 5xx/network unreachability, so the checker does not award the default-allow points for those states. This is a diagnostic convention, not access control.

Security headers are listed as a separate technical observation and do not contribute to the 100-point readiness score. Sitemap XML is parsed with the standard library (DTD/entity declarations rejected), capped at 2 MB/10,000 parsed entries, and at most five robots-declared sitemap URLs are fetched. Requests validate all DNS answers, pin TCP connections to vetted public IPs, and try subsequent public addresses when an earlier address cannot connect. Main-page redirects can cross public hosts, with every hop revalidated; subsidiary checks remain same-origin. HTTP responses are size-bounded. HTML fallback responses are rejected for robots.txt, llms.txt, and Markdown negotiation. JSON-LD points distinguish parseable JSON, a detected type, and an explicit schema.org context.


## Optional live checks

`--probe-user-agents` sends one request for each configured crawler User-Agent from the audit machine. These observations are non-scoring and only report the response seen from that network; they do not establish what a real crawler can access. `--sitemap-pages N` samples up to 50 same-origin sitemap URLs, is disabled by default, and is also non-scoring. Each sampled response is capped at 128 KB.
