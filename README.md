<p align="center">
  <img src="assets/banner.svg" alt="extrascover banner" width="100%">
</p>

<h1 align="center">extrascover</h1>

<p align="center">
  <a href="https://github.com/llnzfr/extrascover/actions/workflows/ci.yml"><img alt="CI" src="https://github.com/llnzfr/extrascover/actions/workflows/ci.yml/badge.svg"></a>
  <img alt="Python 3.11+" src="https://img.shields.io/badge/python-3.11%2B-3776ab?logo=python&logoColor=white">
  <img alt="License: MIT" src="https://img.shields.io/badge/license-MIT-green">
  <img alt="Dependencies: none" src="https://img.shields.io/badge/dependencies-none-brightgreen">
  <a href="https://github.com/llnzfr/extrascover/stargazers"><img alt="GitHub stars" src="https://img.shields.io/github/stars/llnzfr/extrascover?style=flat&logo=github"></a>
  <a href="https://7owy.fun"><img alt="Support on 7owy.fun" src="https://img.shields.io/badge/%E2%98%95_support-7owy.fun-ff6f91"></a>
</p>

`extrascover` is a zero-dependency Python CLI that checks every optional-dependency
extra in `pyproject.toml` is installed by at least one CI install command, and
that install commands name only declared extras.

Maintainers test `.[dev]` while extras such as `docs` or `integration` are never
installed anywhere. `extrascover` reads the install commands already in your
repository and tells you which extras no command covers.

## Install

```bash
pip install git+https://github.com/llnzfr/extrascover
# or
pipx install git+https://github.com/llnzfr/extrascover
```

Python 3.11 or newer. Standard library only (`tomllib`, `shlex`, `re`). No PyYAML.

## Usage

```bash
extrascover [PATH] [--format text|json|github] [--workflows DIR]
            [--ignore-extra NAME]... [--fail-on errors|all|none] [--version]
```

`PATH` defaults to `.`.

```console
$ extrascover example
extrascover: 1 error, 0 warnings
  error   extra-not-installed  pyproject.toml  extra "docs" is declared in pyproject.toml but no parsed install command installs it
```

```console
$ extrascover example --format json
{
  "declared": ["dev", "docs"],
  "installed": ["dev"],
  "incomplete": false,
  "findings": [
    {
      "rule": "extra-not-installed",
      "severity": "error",
      "path": "",
      "line": 0,
      "message": "extra \"docs\" is declared in pyproject.toml but no parsed install command installs it"
    }
  ]
}
```

## Rules

| Rule | Severity | Meaning |
| --- | --- | --- |
| `extra-not-installed` | error | A declared extra is never installed by a parsed install command. Becomes a warning when the result is incomplete (a dynamic install command exists). |
| `undeclared-extra` | error | An install command names an extra that `pyproject.toml` does not declare. |
| `unknown-install` | warning | An install command has a dynamic extra (`$VAR`, `${{ matrix.extra }}`) or a form the tool does not understand. |

Extra names are compared with PEP 685 normalization (`My_Extras` == `my-extras`).

PEP 735 `[dependency-groups]` are not extras: `uv sync --group`, `poetry install --with`
and plain `pdm -G` groups never satisfy a missing extra. They are parsed so they are
never reported as undeclared extras either.

## What it scans

- GitHub Actions workflows: every `run:` step (inline or `|`/`>` block) under
  `.github/workflows/*.yml` and `*.yaml`, or `--workflows DIR`.
- Other install sources in the project root when present: `tox.ini`, `noxfile.py`
  (`session.install(...)`, `session.run(...)`), `Makefile`, `Dockerfile`.
- Files referenced with `pip install -r FILE` / `--requirement FILE`.

Comments, `echo`/`printf` lines and `--dry-run` lines do not count.

## Install commands recognized

- `pip install`, `pip3 install`, `python -m pip install`, `uv pip install`:
  extras in `.[dev]`, `-e ".[dev, test]"`, `.[a,b]`, quoted or not, with line
  continuations.
- `uv sync --extra X`, `--extra=X`, `--all-extras` (`--group` and friends are
  groups and ignored).
- `poetry install --extras "dev docs"`, `-E X`, `--all-extras` (`--with` is a
  group and ignored).
- `pdm install -G extra:X` (plain `-G` groups are ignored).

Anything computed at run time (`${{ matrix.extra }}`, shell variables) is reported
as `unknown-install` and never guessed. When such a warning exists the run is
marked `incomplete`: missing extras are downgraded to warnings because the dynamic
command may install them.

## Output and exit codes

- `--format text` (default): header plus one line per finding.
- `--format json`: `declared`, `installed`, `incomplete`, `findings`.
- `--format github`: workflow annotations (`::error` / `::warning`) with GitHub's
  property escaping.

Exit codes: `0` clean or below `--fail-on`, `1` findings at the threshold, `2`
usage or configuration error (bad flags, missing/invalid `pyproject.toml`, missing
`--workflows` directory). `--fail-on` is `errors` (default), `all` (warnings also
fail) or `none`. A configuration error always exits 2, even with `--fail-on none`.

## pre-commit

```yaml
repos:
  - repo: https://github.com/llnzfr/extrascover
    rev: v0.1.0
    hooks:
      - id: extrascover
```

## Limitations

- Only statically known extras are checked; dynamic extras are warnings.
- GitHub Actions `run:` steps are scanned as shell lines. Composite actions and
  reusable workflows are not followed.
- `pyproject.toml` is the only declaration source (no `setup.py` / `setup.cfg`).

## Development

```bash
PYTHONPATH=src python -m unittest discover -s tests -v
PYTHONPATH=src python -m extrascover example
```

## License

MIT

## Support this project

If this tool saves you time, you can support its development with crypto:

| Coin | Address |
| --- | --- |
| Bitcoin (BTC) | `bc1qnj5js9852vjmumhcdaha4mnhc7xts35s72cgwj` |
| Ethereum (ETH and EVM chains) | `0x4d294f2d6Aa0561c57BaBF7Bb232F51cC478Ccbe` |
| Solana (SOL) | `2td52UovFixDkG745QpEkVZaACpBnH1EdDWKej9oihLy` |

More about me at [7owy.fun](https://7owy.fun) · GitHub [@llnzfr](https://github.com/llnzfr).
