# Changelog

## 0.1.0 - 2026-12-24

First release.

- `extrascover [PATH]` reads `[project.optional-dependencies]` from
  `pyproject.toml` and the install commands in GitHub Actions workflows
  (`.github/workflows/*.yml`, `*.yaml`), `tox.ini`, `noxfile.py`, `Makefile`,
  `Dockerfile` and files referenced with `pip install -r`.
- Rules: `extra-not-installed` (declared extra no parsed command installs),
  `undeclared-extra` (install names an undeclared extra) and `unknown-install`
  (dynamic extra, warning only). When an `unknown-install` exists the run is
  incomplete and missing extras are reported as warnings instead of errors.
- Recognizes `pip install` (also `python -m pip`, `uv pip install`, `-e`,
  `.[extra]` lists, quoted, line continuations), `uv sync --extra/--all-extras`,
  `poetry install --extras/-E/--all-extras` and `pdm install -G extra:<name>`.
  Groups (`--group`, `--with`, plain `-G`) never count as extras.
- Output formats `text`, `json` and `github`; `--workflows DIR`,
  `--ignore-extra NAME`, `--fail-on errors|all|none`; exit codes 0 clean,
  1 findings at the threshold, 2 error.
- Zero dependencies (standard library `tomllib`, `shlex`, `re`), Python 3.11+;
  CI runs the tests on Python 3.11 to 3.14. Ships a pre-commit hook and an
  `example/` project.
