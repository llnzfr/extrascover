"""Text, JSON and GitHub annotation output for extrascover results."""

from __future__ import annotations

import json

from .scanner import Result


def format_text(result: Result) -> str:
    errors = len(result.errors)
    warnings = len(result.warnings)
    lines = [f"extrascover: {errors} error{'s' if errors != 1 else ''}, {warnings} warning{'s' if warnings != 1 else ''}"]
    for finding in result.findings:
        location = f"{finding.path}:{finding.line}" if finding.path and finding.line else (finding.path or "pyproject.toml")
        lines.append(f"  {finding.severity:<7} {finding.rule:<20} {location}  {finding.message}")
    return "\n".join(lines) + "\n"


def format_json(result: Result) -> str:
    payload = {
        "declared": result.declared,
        "installed": result.installed,
        "incomplete": result.incomplete,
        "findings": [f.as_dict() for f in result.findings],
    }
    return json.dumps(payload, indent=2, ensure_ascii=False) + "\n"


def _escape_message(text: str) -> str:
    return text.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")


def _escape_property(text: str) -> str:
    return _escape_message(text).replace(":", "%3A").replace(",", "%2C")


def format_github(result: Result) -> str:
    lines = []
    for finding in result.findings:
        level = "error" if finding.severity == "error" else "warning"
        props = []
        if finding.path:
            props.append(f"file={_escape_property(finding.path)}")
        if finding.line:
            props.append(f"line={finding.line}")
        props.append(f"title={_escape_property('extrascover ' + finding.rule)}")
        lines.append(f"::{level} {','.join(props)}::{_escape_message(finding.message)}")
    return "".join(line + "\n" for line in lines)
