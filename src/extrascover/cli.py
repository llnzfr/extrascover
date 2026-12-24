"""Command line interface for extrascover."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import __version__, report, scanner
from .scanner import ConfigError


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="extrascover",
        description="Check that every optional-dependency extra in pyproject.toml is installed by some CI install command, and that install commands name only declared extras.",
    )
    parser.add_argument("path", nargs="?", default=".", help="project directory (default: .)")
    parser.add_argument("--format", choices=("text", "json", "github"), default="text", help="output format (default: text)")
    parser.add_argument("--workflows", metavar="DIR", help="workflow directory (default: .github/workflows)")
    parser.add_argument("--ignore-extra", action="append", default=[], metavar="NAME", help="extra to ignore (repeatable)")
    parser.add_argument("--fail-on", choices=("errors", "all", "none"), default="errors", help="what exits 1 (default: errors)")
    parser.add_argument("--version", action="version", version=f"extrascover {__version__}")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    ignore = {scanner.normalize(name) for name in args.ignore_extra if name.strip()}
    try:
        result = scanner.analyze(Path(args.path), workflows_dir=args.workflows, ignore=ignore)
    except ConfigError as exc:
        print(f"extrascover: error: {exc}", file=sys.stderr)
        return 2
    if args.format == "text":
        sys.stdout.write(report.format_text(result))
    elif args.format == "json":
        sys.stdout.write(report.format_json(result))
    else:
        sys.stdout.write(report.format_github(result))
    if args.fail_on == "errors" and result.errors:
        return 1
    if args.fail_on == "all" and result.findings:
        return 1
    return 0
