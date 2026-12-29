# Contributing

Thanks for helping improve `aiready-checker`.

## Before submitting

- Open an issue for significant behavior, scoring, or API changes.
- Keep checks deterministic and explainable; include evidence in result details.
- Prefer fixtures and mocked HTTP responses. Tests must not depend on live websites.
- Do not turn a site-owner choice (such as training opt-out) into a blanket failure.
- Update documentation and scoring methodology when behavior or weights change.

## Development

Requires Python 3.9+ and `uv`.

```bash
uv sync --all-groups
uv run pytest
uv build
```

## Pull requests

Include the motivation, behavior change, tests run, and any known limitations. Avoid adding telemetry, LLM calls, or network requests beyond the explicit audit target and bounded resources without prior discussion.
