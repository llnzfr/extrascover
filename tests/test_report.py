import json
import unittest

from extrascover.report import format_github, format_json, format_text
from extrascover.scanner import Finding, Result


def sample():
    return Result(
        declared=["dev", "docs"],
        installed=["dev"],
        findings=[
            Finding(
                "extra-not-installed",
                "error",
                'extra "docs" is declared in pyproject.toml but no parsed install command installs it',
            ),
            Finding(
                "unknown-install",
                "warning",
                "install command with a dynamic extra cannot be checked: uv sync --extra ...",
                ".github/workflows/ci.yml",
                8,
            ),
        ],
        incomplete=True,
    )


class ReportTests(unittest.TestCase):
    def test_text(self):
        out = format_text(sample())
        lines = out.splitlines()
        self.assertEqual(lines[0], "extrascover: 1 error, 1 warning")
        self.assertTrue(lines[1].startswith("  error   extra-not-installed  pyproject.toml"))
        self.assertIn('extra "docs"', lines[1])
        self.assertTrue(lines[2].startswith("  warning unknown-install      .github/workflows/ci.yml:8"))

    def test_text_singular_and_clean(self):
        self.assertEqual(format_text(Result([], [], [])), "extrascover: 0 errors, 0 warnings\n")
        one = Result([], [], [Finding("undeclared-extra", "error", "x")])
        self.assertTrue(format_text(one).startswith("extrascover: 1 error, 0 warnings"))

    def test_json(self):
        data = json.loads(format_json(sample()))
        self.assertEqual(data["declared"], ["dev", "docs"])
        self.assertEqual(data["installed"], ["dev"])
        self.assertTrue(data["incomplete"])
        self.assertEqual(len(data["findings"]), 2)
        self.assertEqual(data["findings"][0]["rule"], "extra-not-installed")
        self.assertEqual(data["findings"][1]["path"], ".github/workflows/ci.yml")
        self.assertEqual(data["findings"][1]["line"], 8)

    def test_github_annotations(self):
        out = format_github(sample())
        lines = out.splitlines()
        self.assertEqual(
            lines[0],
            "::error title=extrascover extra-not-installed::"
            'extra "docs" is declared in pyproject.toml but no parsed install command installs it',
        )
        self.assertEqual(
            lines[1],
            "::warning file=.github/workflows/ci.yml,line=8,title=extrascover unknown-install::"
            "install command with a dynamic extra cannot be checked: uv sync --extra ...",
        )

    def test_github_escaping(self):
        result = Result([], [], [Finding("undeclared-extra", "error", "bad 50%, here: now\nnext", ".github/workflows/ci.yml", 3)])
        out = format_github(result)
        self.assertIn("bad 50%25, here: now%0Anext", out)
        self.assertIn("file=.github/workflows/ci.yml,line=3,title=extrascover undeclared-extra", out)

    def test_github_clean_is_empty(self):
        self.assertEqual(format_github(Result([], [], [])), "")


if __name__ == "__main__":
    unittest.main()
