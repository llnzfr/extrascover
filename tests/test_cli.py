import json
import shutil
import unittest

from util import ROOT, run_cli, write_project

PYPROJECT = '[project]\nname = "demo"\nversion = "0.1.0"\nrequires-python = ">=3.11"\n'


def inline(step):
    return (
        "name: CI\non: [push]\njobs:\n  test:\n    runs-on: ubuntu-latest\n    steps:\n"
        "      - uses: actions/checkout@v6\n      - run: " + step + "\n"
    )


class CliTests(unittest.TestCase):
    def setUp(self):
        self.root = write_project(
            {
                "pyproject.toml": PYPROJECT + '\n[project.optional-dependencies]\ndev = ["pytest"]\ndocs = ["sphinx"]\n',
                ".github/workflows/ci.yml": inline("pip install .[dev]"),
            }
        )
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)

    def test_missing_extra_exits_1_and_text(self):
        proc = run_cli(str(self.root))
        self.assertEqual(proc.returncode, 1, proc.stderr)
        self.assertIn("extrascover: 1 error, 0 warnings", proc.stdout)
        self.assertIn("extra-not-installed", proc.stdout)
        self.assertIn('"docs"', proc.stdout)

    def test_json_output(self):
        proc = run_cli(str(self.root), "--format", "json")
        self.assertEqual(proc.returncode, 1, proc.stderr)
        data = json.loads(proc.stdout)
        self.assertEqual(data["declared"], ["dev", "docs"])
        self.assertEqual(data["installed"], ["dev"])
        self.assertEqual(data["findings"][0]["rule"], "extra-not-installed")

    def test_fail_on_none(self):
        proc = run_cli(str(self.root), "--fail-on", "none")
        self.assertEqual(proc.returncode, 0, proc.stderr)

    def test_warning_only_passes_unless_fail_on_all(self):
        root = write_project(
            {
                "pyproject.toml": PYPROJECT + '\n[project.optional-dependencies]\ndev = ["pytest"]\n',
                ".github/workflows/ci.yml": inline("uv sync --extra ${{ matrix.extra }}"),
            }
        )
        self.addCleanup(shutil.rmtree, root, ignore_errors=True)
        self.assertEqual(run_cli(str(root)).returncode, 0)
        self.assertEqual(run_cli(str(root), "--fail-on", "all").returncode, 1)

    def test_ignore_extra_flag(self):
        proc = run_cli(str(self.root), "--ignore-extra", "Docs", "--format", "json")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(json.loads(proc.stdout)["findings"], [])

    def test_bad_project_exits_2(self):
        root = write_project({"README.md": "x"})
        self.addCleanup(shutil.rmtree, root, ignore_errors=True)
        proc = run_cli(str(root))
        self.assertEqual(proc.returncode, 2)
        self.assertIn("extrascover: error:", proc.stderr)

    def test_missing_path_exits_2(self):
        proc = run_cli(str(self.root / "does-not-exist"))
        self.assertEqual(proc.returncode, 2)
        self.assertIn("extrascover: error:", proc.stderr)

    def test_custom_workflows_flag(self):
        root = write_project(
            {
                "pyproject.toml": PYPROJECT + '\n[project.optional-dependencies]\ndev = ["pytest"]\n',
                "ci/custom.yml": inline("pip install .[dev]"),
            }
        )
        self.addCleanup(shutil.rmtree, root, ignore_errors=True)
        proc = run_cli(str(root), "--workflows", "ci", "--format", "json")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        proc = run_cli(str(root), "--workflows", "missing")
        self.assertEqual(proc.returncode, 2)

    def test_github_format(self):
        proc = run_cli(str(self.root), "--format", "github")
        self.assertEqual(proc.returncode, 1, proc.stderr)
        self.assertIn("::error title=extrascover extra-not-installed::", proc.stdout)

    def test_version(self):
        proc = run_cli("--version")
        self.assertEqual(proc.returncode, 0)
        self.assertEqual(proc.stdout.strip(), "extrascover 0.1.0")

    def test_example_project(self):
        proc = run_cli(str(ROOT / "example"), "--format", "json")
        self.assertEqual(proc.returncode, 1, proc.stderr)
        data = json.loads(proc.stdout)
        self.assertEqual(data["findings"][0]["rule"], "extra-not-installed")
        self.assertIn('"docs"', data["findings"][0]["message"])

    def test_default_path_is_cwd(self):
        proc = run_cli("--format", "json", cwd=str(self.root))
        self.assertEqual(proc.returncode, 1, proc.stderr)
        self.assertEqual(len(json.loads(proc.stdout)["findings"]), 1)


if __name__ == "__main__":
    unittest.main()
