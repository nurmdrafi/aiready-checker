# Releasing

1. Update `pyproject.toml`, `CHANGELOG.md`, and `uv.lock` as appropriate, then merge the release changes to `main`.
2. Ensure GitHub Actions CI succeeds on all Python/Linux/Windows matrix entries.
3. Create and push an annotated tag matching the package version, for example `git tag -a v0.2.1 -m 'aiready-checker 0.2.1' && git push origin v0.2.1`.
4. `.github/workflows/release.yml` verifies the tag against `pyproject.toml`, builds the wheel and sdist, creates the GitHub release, then publishes to PyPI with OIDC Trusted Publishing and attestations. The workflow can also be manually dispatched for an existing tag; it skips GitHub release creation in that mode.

For PyPI releases, configure a PyPI Trusted Publisher for owner `nurmdrafi`, repository `aiready-checker`, workflow `release.yml`, and GitHub environment `Any` (the publishing job declares `environment: Any`). Do not add a long-lived PyPI token to GitHub secrets.
