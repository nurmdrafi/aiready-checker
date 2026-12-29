# Changelog

## Unreleased

- Add opt-in, non-scoring simulated User-Agent probes and bounded same-origin sitemap page sampling.
- Add a composite GitHub Action and PyPI publishing attestations.
- Clarify optional/emerging signals and use absolute documentation links.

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
