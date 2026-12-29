"""Command-line interface."""
import argparse
import json
import sys

from . import __version__
from .audit import audit


def main() -> None:
    parser = argparse.ArgumentParser(prog="aiready-checker", description="Audit a website's readiness for AI crawlers and answer engines.")
    parser.add_argument("url", help="Absolute website URL (http or https)")
    parser.add_argument("--json", action="store_true", help="Print machine-readable JSON")
    parser.add_argument("--fail-under", type=int, metavar="SCORE", help="Exit 1 if score is below SCORE (0–100)")
    parser.add_argument("--probe-user-agents", action="store_true", help="Send one simulated request per listed crawler User-Agent (adds requests; results are non-scoring)")
    parser.add_argument("--sitemap-pages", type=int, default=0, metavar="N", help="Check up to N same-origin sitemap URLs (0–50; default: disabled)")
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    args = parser.parse_args()
    if args.fail_under is not None and not 0 <= args.fail_under <= 100:
        parser.error("--fail-under must be between 0 and 100")
    try:
        report = audit(args.url, probe_user_agents=args.probe_user_agents, sitemap_pages=args.sitemap_pages)
    except (ValueError, RuntimeError) as exc:
        print(f"aiready-checker: {exc}", file=sys.stderr)
        raise SystemExit(2)
    if args.json:
        print(json.dumps(report.to_dict(), indent=2))
    else:
        print(f"AI readiness: {report.url}\n")
        for check in report.checks:
            print(f"[{check.score:>2}/{check.max_score}] {check.name}: {check.summary}")
            for recommendation in check.recommendations:
                if check.score < check.max_score:
                    print(f"          → {recommendation}")
        print(f"\nScore: {report.score}/{report.max_score} (grade {report.grade})")
    if args.fail_under is not None and report.score * 100 // report.max_score < args.fail_under:
        raise SystemExit(1)
