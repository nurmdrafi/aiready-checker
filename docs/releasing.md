# Releasing

1. Update `pyproject.toml`, `CHANGELOG.md`, and `uv.lock` as appropriate, then merge the release changes to `main`.
2. Ensure GitHub Actions CI succeeds on all Python/Linux/Windows matrix entries.
3. Create and push an annotated tag matching the package version, for example `git tag -a v0.1.0 -m 'aiready-checker 0.1.0' && git push origin v0.1.0`.
4. The `tag-release.yml` workflow verifies the tag against `pyproject.toml`, builds the wheel and sdist, and creates a GitHub release with generated notes and artifacts.
5. The `tag-release.yml` workflow dispatches `.github/workflows/release.yml` after creating the GitHub release (GitHub does not trigger another workflow from a release created with `GITHUB_TOKEN`). The `release.yml` workflow can also be manually dispatched for an existing release tag. It builds and publishes to PyPI using OIDC Trusted Publishing and requests PyPI attestations for the published files.

Before the first PyPI release, configure a PyPI Trusted Publisher for owner `nurmdrafi`, repository `aiready-checker`, workflow `release.yml`, and GitHub environment `Any` (the publishing job declares `environment: Any`). Do not add a long-lived PyPI token to GitHub secrets.
