# aiready-checker

[![CI](https://github.com/nurmdrafi/aiready-checker/actions/workflows/ci.yml/badge.svg)](https://github.com/nurmdrafi/aiready-checker/actions/workflows/ci.yml)
[![PyPI version](https://img.shields.io/pypi/v/aiready-checker)](https://pypi.org/project/aiready-checker/)
[![Python versions](https://img.shields.io/pypi/pyversions/aiready-checker)](https://pypi.org/project/aiready-checker/)


**An open-source website audit for AI crawlers and answer engines.** It checks crawler policy, machine-readable site guidance, and how much useful content is present in initial HTML. It is deterministic, explainable, and does not call an LLM or send telemetry.

> A score is a diagnostic, not a prediction that an AI service will crawl, index, cite, or recommend a site. Bot behavior and ranking systems vary.

## Install

```bash
uv tool install aiready-checker
# or: pipx install aiready-checker
```

## CLI

```bash
aiready-checker https://example.com
aiready-checker https://example.com --json
aiready-checker https://example.com --fail-under 70
# Optional: 15 simulated crawler User-Agent requests (non-scoring)
aiready-checker https://example.com --probe-user-agents
# Optional: sample up to 20 same-origin pages listed in the sitemap
aiready-checker https://example.com --sitemap-pages 20
```

`--fail-under` exits 1 when the percentage score is below the threshold. Invalid input or an unreachable/erroring main page exits 2. Optional live probes add requests from your network; they are explicitly non-scoring and cannot reproduce real crawler IPs. Sitemap page sampling is same-origin, capped at 50 URLs, and off by default.

## GitHub Action

A composite action is available for CI. Pin it to a release tag when using it in production; `@main` tracks unreleased changes.

```yaml
- uses: nurmdrafi/aiready-checker/.github/actions/aiready-checker@main
  with:
    url: https://example.com
    fail-under: "70"
    sitemap-pages: "20"
```

## Python API

```python
from aiready_checker import audit

report = audit("https://example.com")
print(report.score, report.max_score, report.grade)
for check in report.checks:
    print(check.name, check.score, check.summary, check.details)
```

## What it checks

| Check | Max | Evidence |
|---|---:|---|
| robots.txt AI crawler policy | 20 | Simulates training, search, and user-fetch agents separately using Protego; reports crawl-delay. Training opt-out does not itself reduce search visibility. Missing robots.txt (4xx) and empty files are unspecified; 5xx/network errors are reported as unreachable and treated fail-closed per RFC 9309. |
| Sitemap | 10 | Safely parses bounded XML from `/sitemap.xml` and up to five robots-declared sitemaps; malformed XML is not accepted. |
| llms.txt knowledge file (emerging) | 20 | Checks `/llms.txt` for H1, summary blockquote, and Markdown links; tests up to 20 same-origin link targets and reports `/llms-full.txt` presence/structure. |
| Markdown discovery/delivery (emerging) | 15 | Checks `rel="alternate" type="text/markdown"`, `rel="describedby"` to llms.txt, `Accept: text/markdown` response, and `Vary: Accept`. |
| JSON-LD | 15 | Counts parseable JSON-LD blocks and extracts `@type` values, including `@graph`. This is not full schema.org validation. |
| Page metadata | 10 | Title, description, Open Graph tag count, and canonical link. |
| Initial HTML/content structure | 10 | Initial text length, H1 count, language declaration, and image alt attributes. No JavaScript is executed. |

Security-header evidence (CSP, HSTS, nosniff, Referrer-Policy) is reported as a separate, non-scoring technical check. Total: 100 points. Findings preserve the evidence and recommendations so users can assess the score instead of treating it as an opaque grade. See [scoring methodology](https://github.com/nurmdrafi/aiready-checker/blob/main/docs/scoring.md) for interpretation and limitations.

## Safety and limitations

Use against public sites you are authorized to inspect. DNS answers are checked and the TCP connection is pinned to the vetted public address; private, loopback, link-local, and reserved destinations are rejected, including redirect targets. The audit makes ordinary HTTP GET requests; it does not bypass authentication, CAPTCHAs, robots rules, or access controls. It does not execute JavaScript. Same-origin llms.txt links are checked with a bounded number of requests; cross-origin links are not fetched. A successful audit from your machine cannot prove that every crawler IP or network path gets the same response. Network/CDN bot challenges can differ from this scanner's results.

## Releases

Release automation validates version tags, attaches built artifacts to GitHub Releases, and publishes published releases to PyPI using Trusted Publishing. See [release instructions](https://github.com/nurmdrafi/aiready-checker/blob/main/docs/releasing.md) before cutting a release.

## Development

```bash
uv sync --all-groups
uv run pytest
```

Crawler source references: [crawler-sources documentation](https://github.com/nurmdrafi/aiready-checker/blob/main/docs/crawler-sources.md). Contributions: see [CONTRIBUTING.md](https://github.com/nurmdrafi/aiready-checker/blob/main/CONTRIBUTING.md). Security reports: see [SECURITY.md](https://github.com/nurmdrafi/aiready-checker/blob/main/SECURITY.md). Community guidelines: [CODE_OF_CONDUCT.md](https://github.com/nurmdrafi/aiready-checker/blob/main/CODE_OF_CONDUCT.md). MIT licensed.
