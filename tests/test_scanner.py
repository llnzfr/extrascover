import shutil
import unittest

from extrascover import scanner
from extrascover.scanner import ConfigError, analyze
from util import write_project

PYPROJECT = '[project]\nname = "demo"\nversion = "0.1.0"\nrequires-python = ">=3.11"\n'


def project(extras=None, workflow=None, files=None):
    content = {"pyproject.toml": PYPROJECT}
    if extras is not None:
        content["pyproject.toml"] += "\n[project.optional-dependencies]\n" + extras + "\n"
    if workflow is not None:
        content[".github/workflows/ci.yml"] = workflow
    if files:
        content.update(files)
    return write_project(content)


def inline(step):
    return (
        "name: CI\non: [push]\njobs:\n  test:\n    runs-on: ubuntu-latest\n    steps:\n"
        "      - uses: actions/checkout@v6\n      - run: " + step + "\n"
    )


def block(*steps):
    head = (
        "name: CI\non: [push]\njobs:\n  test:\n    runs-on: ubuntu-latest\n    steps:\n"
        "      - uses: actions/checkout@v6\n      - run: |\n"
    )
    return head + "".join("          " + step + "\n" for step in steps)


def rules(result):
    return [(f.rule, f.severity) for f in result.findings]


class ProjectTests(unittest.TestCase):
    def test_normalizes_extra_names(self):
        root = project('Dev_Tools = ["x"]\n"docs.build" = ["y"]', inline("pip install .[dev-tools]"))
        self.addCleanup(shutil.rmtree, root, ignore_errors=True)
        result = analyze(root)
        self.assertEqual(result.declared, ["Dev_Tools", "docs.build"])
        self.assertEqual(result.installed, ["dev-tools"])
        self.assertEqual(rules(result), [("extra-not-installed", "error")])
        self.assertIn('"docs.build"', result.findings[0].message)
        self.assertEqual(scanner.normalize("Docs__Build"), "docs-build")

    def test_missing_pyproject_is_an_error(self):
        root = write_project({"README.md": "x"})
        self.addCleanup(shutil.rmtree, root, ignore_errors=True)
        with self.assertRaises(ConfigError):
            analyze(root)

    def test_invalid_toml_is_an_error(self):
        root = write_project({"pyproject.toml": "not = [toml"})
        self.addCleanup(shutil.rmtree, root, ignore_errors=True)
        with self.assertRaises(ConfigError):
            analyze(root)

    def test_no_extras_and_no_workflows_is_clean(self):
        root = project()
        self.addCleanup(shutil.rmtree, root, ignore_errors=True)
        result = analyze(root)
        self.assertEqual(result.findings, [])
        self.assertEqual(result.installed, [])

    def test_duplicate_after_normalization_is_an_error(self):
        root = project('dev = ["a"]\n"Dev" = ["b"]')
        self.addCleanup(shutil.rmtree, root, ignore_errors=True)
        with self.assertRaises(ConfigError):
            analyze(root)


class PipTests(unittest.TestCase):
    def test_editable_quoted_list(self):
        root = project('dev = ["pytest"]\ntest = ["pytest"]', inline('pip install -e ".[dev, test]"'))
        self.addCleanup(shutil.rmtree, root, ignore_errors=True)
        result = analyze(root)
        self.assertEqual(result.findings, [])
        self.assertEqual(result.installed, ["dev", "test"])

    def test_python_m_pip_and_chained_command(self):
        root = project('docs = ["sphinx"]', inline("python -m pip install .[docs] && pytest -q"))
        self.addCleanup(shutil.rmtree, root, ignore_errors=True)
        self.assertEqual(analyze(root).findings, [])

    def test_line_continuation(self):
        wf = block("pip install --upgrade pip", "pip install \\", "  -e .[lint]")
        root = project('lint = ["ruff"]', wf)
        self.addCleanup(shutil.rmtree, root, ignore_errors=True)
        result = analyze(root)
        self.assertEqual(result.findings, [])
        self.assertEqual(result.installed, ["lint"])

    def test_dry_run_is_ignored(self):
        root = project('dev = ["pytest"]', inline("pip install --dry-run .[dev]"))
        self.addCleanup(shutil.rmtree, root, ignore_errors=True)
        self.assertEqual(rules(analyze(root)), [("extra-not-installed", "error")])

    def test_requirements_file_is_read(self):
        root = project(
            'dev = ["pytest"]',
            inline("pip install -r requirements/dev.txt"),
            {"requirements/dev.txt": "-e .[dev]\n"},
        )
        self.addCleanup(shutil.rmtree, root, ignore_errors=True)
        result = analyze(root)
        self.assertEqual(result.findings, [])
        self.assertEqual(result.installed, ["dev"])

    def test_undeclared_extra(self):
        root = project('dev = ["pytest"]', inline('pip install -e ".[dev, typo]"'))
        self.addCleanup(shutil.rmtree, root, ignore_errors=True)
        result = analyze(root)
        self.assertEqual(rules(result), [("undeclared-extra", "error")])
        finding = result.findings[0]
        self.assertEqual(finding.path, ".github/workflows/ci.yml")
        self.assertEqual(finding.line, 8)
        self.assertIn('"typo"', finding.message)

    def test_missing_extra(self):
        root = project('dev = ["pytest"]\ndocs = ["sphinx"]', inline("pip install .[dev]"))
        self.addCleanup(shutil.rmtree, root, ignore_errors=True)
        result = analyze(root)
        self.assertEqual(rules(result), [("extra-not-installed", "error")])
        self.assertIn('"docs"', result.findings[0].message)
        self.assertEqual(result.findings[0].path, "")


class OtherToolsTests(unittest.TestCase):
    def test_uv_sync_extras_and_groups(self):
        root = project('dev = ["pytest"]\nlint = ["ruff"]', inline("uv sync --extra dev --extra=lint --group test"))
        self.addCleanup(shutil.rmtree, root, ignore_errors=True)
        result = analyze(root)
        self.assertEqual(result.findings, [])
        self.assertEqual(result.installed, ["dev", "lint"])

    def test_uv_all_extras_covers_everything(self):
        root = project('dev = ["pytest"]\ndocs = ["sphinx"]', inline("uv sync --all-extras"))
        self.addCleanup(shutil.rmtree, root, ignore_errors=True)
        result = analyze(root)
        self.assertEqual(result.findings, [])
        self.assertEqual(result.installed, ["dev", "docs"])

    def test_uv_dynamic_extra_downgrades_missing(self):
        root = project('dev = ["pytest"]', inline("uv sync --extra ${{ matrix.extra }}"))
        self.addCleanup(shutil.rmtree, root, ignore_errors=True)
        result = analyze(root)
        self.assertTrue(result.incomplete)
        self.assertEqual(
            rules(result),
            [("extra-not-installed", "warning"), ("unknown-install", "warning")],
        )
        self.assertEqual(result.findings[1].line, 8)

    def test_poetry_extras(self):
        root = project(
            'dev = ["pytest"]\ndocs = ["sphinx"]\nlint = ["ruff"]',
            inline('poetry install --extras "dev docs" -E lint --with test'),
        )
        self.addCleanup(shutil.rmtree, root, ignore_errors=True)
        result = analyze(root)
        self.assertEqual(result.findings, [])
        self.assertEqual(result.installed, ["dev", "docs", "lint"])

    def test_poetry_all_extras(self):
        root = project('dev = ["pytest"]\ndocs = ["sphinx"]', inline("poetry install --all-extras"))
        self.addCleanup(shutil.rmtree, root, ignore_errors=True)
        self.assertEqual(analyze(root).findings, [])

    def test_pdm_groups_and_extras(self):
        root = project('docs = ["sphinx"]', inline("pdm install -G extra:docs -G test"))
        self.addCleanup(shutil.rmtree, root, ignore_errors=True)
        result = analyze(root)
        self.assertEqual(result.findings, [])
        self.assertEqual(result.installed, ["docs"])

    def test_uv_pip_install(self):
        root = project('dev = ["pytest"]', inline('uv pip install -e ".[dev]"'))
        self.addCleanup(shutil.rmtree, root, ignore_errors=True)
        self.assertEqual(analyze(root).findings, [])


class SourcesTests(unittest.TestCase):
    def test_echo_and_comments_are_ignored(self):
        wf = block("# pip install .[ghost]", 'echo "pip install .[ghost]"', "pip install .[dev]")
        root = project('dev = ["pytest"]', wf)
        self.addCleanup(shutil.rmtree, root, ignore_errors=True)
        result = analyze(root)
        self.assertEqual(result.findings, [])
        self.assertEqual(result.installed, ["dev"])

    def test_step_name_is_not_a_command(self):
        wf = (
            "name: CI\non: [push]\njobs:\n  test:\n    runs-on: ubuntu-latest\n    steps:\n"
            "      - uses: actions/checkout@v6\n"
            "      - name: pip install .[ghost]\n        uses: actions/setup-python@v6\n"
            "      - run: pip install .[dev]\n"
        )
        root = project('dev = ["pytest"]', wf)
        self.addCleanup(shutil.rmtree, root, ignore_errors=True)
        result = analyze(root)
        self.assertEqual(result.findings, [])
        self.assertEqual(result.installed, ["dev"])

    def test_other_install_sources_are_scanned(self):
        root = project(
            'tox = ["x"]\nmk = ["x"]\ndk = ["x"]\nnox = ["x"]',
            files={
                "tox.ini": "commands =\n    pip install -e .[tox]\n    pytest\n",
                "Makefile": "test:\n\tpip install -e .[mk]\n\tpytest\n",
                "Dockerfile": "FROM python:3.12\nRUN pip install .[dk]\n",
                "noxfile.py": 'def tests(session):\n    session.install("-e", ".[nox]")\n',
            },
        )
        self.addCleanup(shutil.rmtree, root, ignore_errors=True)
        result = analyze(root)
        self.assertEqual(result.findings, [])
        self.assertEqual(result.installed, ["dk", "mk", "nox", "tox"])

    def test_ignore_extra(self):
        root = project('dev = ["pytest"]\ndocs = ["sphinx"]', inline('pip install ".[dev, experimental]"'))
        self.addCleanup(shutil.rmtree, root, ignore_errors=True)
        result = analyze(root, ignore={"docs", "experimental"})
        self.assertEqual(result.findings, [])
        self.assertEqual(result.installed, ["dev", "experimental"])

    def test_no_workflows_means_missing(self):
        root = project('dev = ["pytest"]')
        self.addCleanup(shutil.rmtree, root, ignore_errors=True)
        self.assertEqual(rules(analyze(root)), [("extra-not-installed", "error")])

    def test_custom_workflows_dir(self):
        root = project('dev = ["pytest"]', files={"ci/custom.yml": inline("pip install .[dev]")})
        self.addCleanup(shutil.rmtree, root, ignore_errors=True)
        self.assertEqual(analyze(root, workflows_dir="ci").findings, [])
        with self.assertRaises(ConfigError):
            analyze(root, workflows_dir="nope")


if __name__ == "__main__":
    unittest.main()
