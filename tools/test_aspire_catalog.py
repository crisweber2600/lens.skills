"""Exercise read-only integration discovery against observed Aspire CLI output."""

from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch


SCRIPTS = Path(__file__).resolve().parents[1] / ".agents/skills/lens-flow/scripts"
sys.path.insert(0, str(SCRIPTS))
try:
    from aspire_catalog import search
finally:
    sys.path.pop(0)


HELP = "--format <Json|Table> --non-interactive --nologo --apphost <apphost>"


def response(stdout, returncode=0):
    return subprocess.CompletedProcess([], returncode, stdout, "")


class AspireCatalogTest(unittest.TestCase):
    def test_uses_cli_catalog_and_preserves_apphost_context(self):
        stdout = '''Searching for Aspire integrations...
[
  {"name":"redis","package":"Aspire.Hosting.Redis","version":"17.0.1"},
  {"name":"communitytoolkit-redis-extensions",
   "package":"CommunityToolkit.Aspire.Hosting.Redis.Extensions","version":"17.0.1-beta.1137"}
]
'''
        with patch("aspire_catalog.subprocess.run", side_effect=[response(HELP), response(stdout)]) as run:
            result = search("redis", "python", cli="aspire", apphost="my app/apphost.mts")
        self.assertEqual(run.call_args.args[0], [
            "aspire", "integration", "search", "--format", "Json", "--non-interactive",
            "--nologo", "--apphost", "my app/apphost.mts", "--", "redis",
        ])
        self.assertEqual(result["status"], "ok")
        self.assertEqual([match["package"] for match in result["matches"]], [
            "Aspire.Hosting.Redis", "CommunityToolkit.Aspire.Hosting.Redis.Extensions",
        ])
        self.assertEqual(result["guidance"][0]["workload"], "python")

    def test_resolves_vite_to_javascript_search_term(self):
        with patch("aspire_catalog.subprocess.run", side_effect=[response(HELP), response("[]")]) as run:
            result = search("Vite", "TypeScript", cli="aspire")
        self.assertEqual(run.call_args.args[0][-1], "javascript")
        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["matches"], [])
        self.assertEqual(len(result["guidance"]), 1)
        self.assertEqual(result["guidance"][0]["package"], "Aspire.Hosting.JavaScript")

    def test_missing_cli_has_bundled_php_guidance(self):
        with patch("aspire_catalog.find_cli", return_value=None):
            result = search("PHP")
        self.assertEqual(result["status"], "cli-missing")
        self.assertEqual(result["guidance"][0]["source"], "bundled-docs")
        self.assertIsNone(result["guidance"][0]["package"])

    def test_older_cli_does_not_run_partial_command(self):
        with patch("aspire_catalog.subprocess.run", return_value=response("Unrecognized command", 1)) as run:
            result = search("go", cli="aspire")
        self.assertEqual(run.call_count, 1)
        self.assertEqual(result["status"], "cli-search-unavailable")
        self.assertEqual(result["guidance"][0]["package"], "Aspire.Hosting.Go")

    def test_timeout_and_invalid_response_do_not_become_catalog_matches(self):
        for failure, status in [
            (subprocess.TimeoutExpired("aspire", 15), "cli-timeout"),
            (response('[{"name":"error"}]'), "cli-invalid-response"),
        ]:
            with self.subTest(status=status):
                with patch("aspire_catalog.subprocess.run", side_effect=[response(HELP), failure]):
                    result = search("rust", cli="aspire")
                self.assertEqual(result["status"], status)
                self.assertEqual(result["matches"], [])
                self.assertEqual(result["guidance"][0]["package"], "Aspire.Hosting.Rust")

    def test_query_that_looks_like_option_is_passed_as_position_argument(self):
        with patch("aspire_catalog.subprocess.run", side_effect=[response(HELP), response("[]")]) as run:
            search("--help", cli="aspire")
        self.assertEqual(run.call_args.args[0][-2:], ["--", "--help"])


if __name__ == "__main__":
    unittest.main()
