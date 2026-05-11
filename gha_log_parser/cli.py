"""Command-line entrypoint for the GitHub Actions log parser."""

from __future__ import annotations

import argparse
import os
import sys

from gha_log_parser.parser import analyze_run


def build_parser() -> argparse.ArgumentParser:
    """Create the CLI argument parser."""

    parser = argparse.ArgumentParser(
        description="Parse GitHub Actions run logs into a JSON failure summary."
    )
    parser.add_argument("run_url", help="GitHub Actions run URL")
    parser.add_argument(
        "--token",
        default=os.getenv("GITHUB_TOKEN"),
        help="GitHub token. Defaults to GITHUB_TOKEN if set.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    """Run the CLI and print a JSON summary."""

    parser = build_parser()
    args = parser.parse_args(argv)

    try:
        summary = analyze_run(args.run_url, token=args.token)
    except Exception as exc:  # pragma: no cover
        parser.exit(status=2, message=f"gha-log-parser: {exc}\n")

    sys.stdout.write(f"{summary.to_json()}\n")
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
