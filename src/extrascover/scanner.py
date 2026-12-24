"""Find optional-dependency extras that no CI install command covers."""

from __future__ import annotations

import re
import shlex
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterator


class ConfigError(Exception):
    """Bad or missing pyproject.toml, workflows directory, or arguments."""


@dataclass
class Finding:
    rule: str
    severity: str  # "error" | "warning"
    message: str
    path: str = ""
    line: int = 0

    def as_dict(self) -> dict:
        return {
            "rule": self.rule,
            "severity": self.severity,
            "path": self.path,
            "line": self.line,
            "message": self.message,
        }


@dataclass
class Result:
    declared: list[str]
    installed: list[str]
    findings: list[Finding]
    incomplete: bool = False

    @property
    def errors(self) -> list[Finding]:
        return [f for f in self.findings if f.severity == "error"]

    @property
    def warnings(self) -> list[Finding]:
        return [f for f in self.findings if f.severity == "warning"]


def normalize(name: str) -> str:
    """PEP 685 extra name normalization."""
    return re.sub(r"[-_.]+", "-", name).lower()


EXTRA_SOURCES = ("tox.ini", "noxfile.py", "Makefile", "Dockerfile")


def parse_declared(root: Path) -> dict[str, str]:
    """Return normalized -> original extra name from [project.optional-dependencies]."""
    pyproject = root / "pyproject.toml"
    if not pyproject.is_file():
        raise ConfigError(f"no pyproject.toml in {root}")
    try:
        data = tomllib.loads(pyproject.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError) as exc:
        raise ConfigError(f"cannot read pyproject.toml: {exc}") from exc
    except tomllib.TOMLDecodeError as exc:
        raise ConfigError(f"invalid pyproject.toml: {exc}") from exc
    project = data.get("project", {})
    if not isinstance(project, dict):
        raise ConfigError("pyproject.toml: [project] is not a table")
    optional = project.get("optional-dependencies", {})
    if not isinstance(optional, dict):
        raise ConfigError("pyproject.toml: [project.optional-dependencies] is not a table")
    declared: dict[str, str] = {}
    for name in optional:
        key = normalize(name)
        if not key:
            continue
        if key in declared:
            raise ConfigError(f"pyproject.toml: extra {name!r} collides with {declared[key]!r} after normalization")
        declared[key] = name
    return declared


# --- line extraction ---------------------------------------------------------

_RUN_BLOCK = re.compile(r"^(\s*)(?:-\s+)?run:\s*[|>][-+]?\s*$")
_RUN_INLINE = re.compile(r"^(\s*)(?:-\s+)?run:\s+(.+)$")


def _yaml_run_lines(text: str) -> Iterator[tuple[int, str]]:
    """Yield (line number, shell text) for `run:` steps in a GitHub Actions workflow."""
    lines = text.splitlines()
    i = 0
    while i < len(lines):
        raw = lines[i]
        block = _RUN_BLOCK.match(raw)
        if block:
            base = len(block.group(1))
            i += 1
            while i < len(lines):
                nxt = lines[i]
                if nxt.strip() and len(nxt) - len(nxt.lstrip()) <= base:
                    break
                yield i + 1, nxt
                i += 1
            continue
        inline = _RUN_INLINE.match(raw)
        if inline:
            yield i + 1, inline.group(2)
        i += 1


def _join_continuations(pairs: Iterator[tuple[int, str]]) -> Iterator[tuple[int, str]]:
    pending = list(pairs)
    i = 0
    while i < len(pending):
        start, buf = pending[i]
        while buf.rstrip().endswith("\\") and i + 1 < len(pending):
            i += 1
            buf = buf.rstrip()[:-1] + " " + pending[i][1].lstrip()
        yield start, buf
        i += 1


def _strip_comment(line: str) -> str:
    out: list[str] = []
    quote: str | None = None
    for i, ch in enumerate(line):
        if quote:
            out.append(ch)
            if ch == quote:
                quote = None
            continue
        if ch in "\"'":
            quote = ch
            out.append(ch)
        elif ch == "#" and (i == 0 or line[i - 1].isspace()):
            break
        else:
            out.append(ch)
    return "".join(out)


def _split_commands(line: str) -> list[str]:
    parts: list[str] = []
    buf: list[str] = []
    quote: str | None = None
    i = 0
    while i < len(line):
        ch = line[i]
        if quote:
            buf.append(ch)
            if ch == quote:
                quote = None
            i += 1
        elif ch in "\"'":
            quote = ch
            buf.append(ch)
            i += 1
        elif line.startswith("&&", i) or line.startswith("||", i):
            parts.append("".join(buf))
            buf = []
            i += 2
        elif ch == ";":
            parts.append("".join(buf))
            buf = []
            i += 1
        else:
            buf.append(ch)
            i += 1
    parts.append("".join(buf))
    return [p for p in parts if p.strip()]


_NOX_CALL = re.compile(r"(?:session|nox)\.(?:install|run|run_always)\((.*)\)")
_STR_LITERAL = re.compile(r'"([^"]*)"|\'([^\']*)\'')


def _nox_tokens(line: str) -> list[str] | None:
    call = _NOX_CALL.search(line)
    if not call:
        return None
    tokens: list[str] = []
    for match in _STR_LITERAL.finditer(call.group(1)):
        tokens.append(match.group(1) if match.group(1) is not None else match.group(2))
    if not tokens:
        return None
    if ".install(" in line and not (tokens[0].lower() == "pip" and len(tokens) > 1 and tokens[1].lower() == "install"):
        tokens = ["pip", "install"] + tokens
    return tokens


# --- command parsing ---------------------------------------------------------


@dataclass
class _LineScan:
    extras: list[str] = field(default_factory=list)
    dynamic: bool = False
    all_extras: bool = False
    requires: list[str] = field(default_factory=list)


@dataclass
class Hit:
    line: int
    path: str
    extras: list[str]
    dynamic: bool
    all_extras: bool
    requires: list[str]
    text: str


def _find_installer(tokens: list[str]) -> tuple[str, int] | None:
    lower = [t.lower() for t in tokens]
    n = len(tokens)
    for i, t in enumerate(lower):
        base = t.replace("\\", "/").rsplit("/", 1)[-1]
        if base.endswith(".exe"):
            base = base[:-4]
        if base == "uv" and i + 1 < n:
            if lower[i + 1] == "sync":
                return ("uv-sync", i + 2)
            if lower[i + 1] == "pip" and i + 3 < n and lower[i + 2] == "install":
                return ("pip", i + 3)
        if (base == "pip" or re.fullmatch(r"pip[0-9]+(\.[0-9]+)?", base)) and i + 1 < n and lower[i + 1] == "install":
            return ("pip", i + 2)
        if base in ("python", "python3", "py") and i + 3 < n and lower[i + 1] == "-m" and lower[i + 2] == "pip" and lower[i + 3] == "install":
            return ("pip", i + 4)
        if base == "poetry" and i + 1 < n and lower[i + 1] == "install":
            return ("poetry", i + 2)
        if base == "pdm" and i + 1 < n and lower[i + 1] in ("install", "sync"):
            return ("pdm", i + 2)
    return None


_PIP_VALUE_OPTS = {
    "-c", "--constraint", "-t", "--target", "-i", "--index-url", "--extra-index-url",
    "-f", "--find-links", "--python", "--platform", "--implementation", "--abi",
    "--root", "--prefix", "--src", "--upgrade-strategy", "--progress-bar", "--log",
    "--proxy", "--retries", "--timeout", "--exists-action", "--trusted-host",
    "--cert", "--client-cert", "--cache-dir", "--config-settings", "-C",
    "--global-option", "--install-option", "--no-binary", "--only-binary",
    "--python-version", "--report",
}


def _target(token: str, scan: _LineScan) -> None:
    if "[" not in token or "]" not in token:
        return
    inner = token[token.index("[") + 1 : token.rindex("]")]
    if any(ch in inner for ch in "${"):
        scan.dynamic = True
        return
    for part in inner.split(","):
        name = part.strip()
        if name:
            scan.extras.append(name)


def _maybe_extra(value: str, scan: _LineScan) -> None:
    if not value:
        return
    if any(ch in value for ch in "${"):
        scan.dynamic = True
        return
    for part in re.split(r"[,\s]+", value):
        if part:
            scan.extras.append(part)


def _pip_args(tokens: list[str], scan: _LineScan) -> None:
    i = 0
    while i < len(tokens):
        t = tokens[i]
        if t in ("-r", "--requirement") or t.startswith("--requirement=") or (t.startswith("-r") and len(t) > 2):
            if t.startswith("--requirement="):
                value = t.split("=", 1)[1]
            elif t in ("-r", "--requirement"):
                value = tokens[i + 1] if i + 1 < len(tokens) else ""
                i += 1
            else:
                value = t[2:]
            if value:
                scan.requires.append(value)
        elif t in ("-e", "--editable") or t.startswith("--editable=") or (t.startswith("-e") and len(t) > 2):
            if t.startswith("--editable="):
                value = t.split("=", 1)[1]
            elif t in ("-e", "--editable"):
                value = tokens[i + 1] if i + 1 < len(tokens) else ""
                i += 1
            else:
                value = t[2:]
            _target(value, scan)
        elif t.startswith("-"):
            name = t.split("=", 1)[0]
            if "=" not in t and name in _PIP_VALUE_OPTS and i + 1 < len(tokens):
                i += 1
        else:
            _target(t, scan)
        i += 1


def _uv_sync_args(tokens: list[str], scan: _LineScan) -> None:
    i = 0
    while i < len(tokens):
        t = tokens[i]
        if t == "--all-extras":
            scan.all_extras = True
        elif t == "--extra" or t.startswith("--extra="):
            if t == "--extra":
                value = tokens[i + 1] if i + 1 < len(tokens) else ""
                i += 1
            else:
                value = t.split("=", 1)[1]
            _maybe_extra(value, scan)
        elif t.split("=", 1)[0] in ("--no-extra", "-G", "--group", "--only-group", "--no-group", "--all-groups", "--with", "--without", "--only"):
            if "=" not in t and i + 1 < len(tokens):
                i += 1
        i += 1


def _poetry_args(tokens: list[str], scan: _LineScan) -> None:
    i = 0
    while i < len(tokens):
        t = tokens[i]
        if t == "--all-extras":
            scan.all_extras = True
        elif t in ("--extras", "-E") or t.startswith("--extras=") or (t.startswith("-E") and len(t) > 2):
            if t.startswith("--extras="):
                value = t.split("=", 1)[1]
            elif t in ("--extras", "-E"):
                value = tokens[i + 1] if i + 1 < len(tokens) else ""
                i += 1
            else:
                value = t[2:]
            _maybe_extra(value, scan)
        elif t.split("=", 1)[0] in ("--with", "--without", "--only", "-G", "--group", "--all-groups"):
            if "=" not in t and i + 1 < len(tokens):
                i += 1
        i += 1


def _pdm_args(tokens: list[str], scan: _LineScan) -> None:
    i = 0
    while i < len(tokens):
        t = tokens[i]
        if t in ("-G", "--group") or t.startswith("--group=") or (t.startswith("-G") and len(t) > 2):
            if t.startswith("--group="):
                value = t.split("=", 1)[1]
            elif t in ("-G", "--group"):
                value = tokens[i + 1] if i + 1 < len(tokens) else ""
                i += 1
            else:
                value = t[2:]
            if any(ch in value for ch in "${"):
                scan.dynamic = True
            else:
                for part in re.split(r"[,\s]+", value):
                    if part.startswith("extra:") and len(part) > 6:
                        scan.extras.append(part.split(":", 1)[1])
        i += 1


def scan_lines(text: str, relpath: str, mode: str = "plain") -> list[Hit]:
    """Scan one file's text for install commands.

    mode: "workflow" (GitHub Actions run steps), "nox" (noxfile.py calls),
    "requirements" (pip requirement lines) or "plain" (shell-ish lines).
    """
    if mode == "workflow":
        source: Iterator[tuple[int, str]] = _join_continuations(_yaml_run_lines(text))
    else:
        raw_lines: list[tuple[int, str]] = [(i + 1, line) for i, line in enumerate(text.splitlines())]
        source = _join_continuations(iter(raw_lines))
    hits: list[Hit] = []
    for lineno, raw in source:
        line = _strip_comment(raw).strip()
        if not line:
            continue
        if mode == "plain" and relpath.endswith(("Makefile", ".mk")):
            line = line.lstrip("-@+")
        for seg in _split_commands(line):
            seg = seg.strip()
            if not seg:
                continue
            first = seg.split(None, 1)[0].lstrip("-@+").lower()
            if first in ("echo", "printf", "rem"):
                continue
            dynamic_expr = "${{" in seg
            if mode == "nox":
                tokens = _nox_tokens(seg)
                if tokens is None:
                    continue
            else:
                try:
                    tokens = shlex.split(seg, posix=True)
                except ValueError:
                    tokens = seg.split()
                if mode == "requirements":
                    tokens = ["pip", "install"] + tokens
            if not tokens or "--dry-run" in tokens:
                continue
            found = _find_installer(tokens)
            if not found:
                continue
            kind, start = found
            args = tokens[start:]
            scan = _LineScan()
            if kind == "pip":
                _pip_args(args, scan)
            elif kind == "uv-sync":
                _uv_sync_args(args, scan)
            elif kind == "poetry":
                _poetry_args(args, scan)
            elif kind == "pdm":
                _pdm_args(args, scan)
            if dynamic_expr:
                scan.dynamic = True
            if scan.extras or scan.dynamic or scan.all_extras or scan.requires:
                hits.append(
                    Hit(lineno, relpath, scan.extras, scan.dynamic, scan.all_extras, scan.requires, " ".join(seg.split())[:90])
                )
    return hits


def _snippet(text: str) -> str:
    return text if len(text) <= 90 else text[:87] + "..."


def analyze(root: Path, workflows_dir: str | None = None, ignore: set[str] | None = None) -> Result:
    """Scan a project and report extras that are missing from, or unknown to, CI."""
    root = Path(root)
    if not root.is_dir():
        raise ConfigError(f"{root} is not a directory")
    ignore = ignore or set()
    declared = parse_declared(root)
    root_resolved = root.resolve()

    queue: list[tuple[Path, str, str]] = []
    workflows = root / ".github" / "workflows"
    if workflows_dir:
        workflows = Path(workflows_dir)
        if not workflows.is_absolute():
            workflows = root / workflows
        if not workflows.is_dir():
            raise ConfigError(f"workflows directory not found: {workflows_dir}")
    if workflows.is_dir():
        for path in sorted(workflows.iterdir()):
            if path.is_file() and path.suffix.lower() in (".yml", ".yaml"):
                try:
                    rel = path.resolve().relative_to(root_resolved).as_posix()
                except ValueError:
                    rel = path.name
                queue.append((path, rel, "workflow"))
    for name in EXTRA_SOURCES:
        path = root / name
        if path.is_file():
            queue.append((path, name, "nox" if name.endswith(".py") else "plain"))

    installed: dict[str, None] = {}
    undeclared: list[Finding] = []
    unknown: list[Finding] = []
    seen: set[Path] = set()
    all_extras = False

    while queue:
        path, rel, mode = queue.pop(0)
        resolved = path.resolve()
        if resolved in seen:
            continue
        seen.add(resolved)
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError as exc:
            raise ConfigError(f"cannot read {rel}: {exc}") from exc
        for hit in scan_lines(text, rel, mode):
            if hit.dynamic:
                unknown.append(
                    Finding(
                        "unknown-install",
                        "warning",
                        f"install command with a dynamic extra cannot be checked: {_snippet(hit.text)}",
                        hit.path,
                        hit.line,
                    )
                )
            if hit.all_extras:
                all_extras = True
            for raw in hit.extras:
                norm = normalize(raw)
                if not norm:
                    continue
                installed.setdefault(norm, None)
                if norm not in declared and norm not in ignore:
                    undeclared.append(
                        Finding(
                            "undeclared-extra",
                            "error",
                            f'extra "{raw}" is installed here but not declared in pyproject.toml',
                            hit.path,
                            hit.line,
                        )
                    )
            for req in hit.requires:
                candidates = [root_resolved / req, resolved.parent / req]
                req_path = next((c.resolve() for c in candidates if c.is_file()), None)
                if req_path is None:
                    continue
                try:
                    rel_req = req_path.relative_to(root_resolved).as_posix()
                except ValueError:
                    continue  # outside the project: not readable
                if req_path not in seen:
                    queue.append((req_path, rel_req, "requirements"))

    incomplete = bool(unknown)
    findings: list[Finding] = list(undeclared)
    for norm, original in sorted(declared.items(), key=lambda kv: kv[1].lower()):
        if all_extras or norm in installed or norm in ignore:
            continue
        severity = "warning" if incomplete else "error"
        tail = " (dynamic install commands exist, so this is unverified)" if incomplete else ""
        findings.append(
            Finding(
                "extra-not-installed",
                severity,
                f'extra "{original}" is declared in pyproject.toml but no parsed install command installs it{tail}',
            )
        )
    findings.extend(unknown)
    findings.sort(key=lambda f: (0 if f.severity == "error" else 1, f.rule, f.path, f.line, f.message))

    installed_names = set(installed)
    if all_extras:
        installed_names.update(k for k in declared if k not in ignore)
    return Result(
        declared=sorted(declared.values(), key=str.lower),
        installed=sorted(installed_names),
        findings=findings,
        incomplete=incomplete,
    )
