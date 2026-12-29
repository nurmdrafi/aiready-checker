# Changelog

## 0.2.1 — 2026-12-29

### Fixed
- Follow and revalidate public cross-host main-page redirects; audit the final destination.
- Ignore script, style, and noscript text when assessing initial HTML.
- Reject HTML error-page fallbacks for robots.txt, llms.txt, and Markdown negotiation.
- Distinguish robots.txt 5xx and network failures in report messages.
- Give JSON-LD points for distinct evidence, including schema.org context.
- Bound HTTP response bodies and retry later vetted public IP addresses.
- Request identity content encoding to handle servers that return malformed compressed responses.

### Changed
- Constrain the tested httpx version range.

## 0.2.0 — 2026-12-29

### Added
- Opt-in, non-scoring simulated User-Agent probes for configured crawler identities.
- Bounded, same-origin sitemap page response sampling (`--sitemap-pages`, up to 50 URLs).
- Composite GitHub Action with score threshold and optional probe/sitemap inputs.
- PyPI publication with provenance attestations enabled.

### Changed
- Clarify llms.txt and Markdown checks as emerging, optional signals.
- Use absolute GitHub links for documentation shown on PyPI.

## 0.1.0 — 2026-12-29

### Added
- Python API and `aiready-checker` CLI with JSON reports and a `--fail-under` threshold.
- Separate robots policy reporting for training, search, and user-fetch agents.
- Audits for robots.txt, XML sitemaps, llms.txt, bounded same-origin links, Markdown discovery/delivery, JSON-LD, metadata, and initial HTML.
- Technical security-header reporting and RFC-aware robots outcome states.

### Security
- Validate public destinations and pin outbound connections to vetted public IP addresses, including redirect destinations.
- Bound sitemap response size and parsed entries; reject DTD/entity declarations.

### Packaging and automation
- MIT-licensed Python package with CI across Python 3.9, 3.11, and 3.13 on Ubuntu and Windows.
- Tag-driven GitHub Releases with built artifacts and automated PyPI publication through Trusted Publishing.

Scoring is provisional and does not guarantee crawler behavior, indexing, or citation outcomes.
