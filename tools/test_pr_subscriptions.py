"""Contract tests for opt-in subscription setup through fixture REST transports."""

from copy import deepcopy
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / ".agents/skills/lens-flow/scripts"))
from pr_providers import ProviderError
from pr_subscriptions import configure

KEY = "a" * 32
ENDPOINT = "https://receiver.example.test/lens/" + KEY
PROJECT = "10000000-0000-0000-0000-000000000001"
REPO = "20000000-0000-0000-0000-000000000001"
SECRET = "not-a-real-webhook-secret-" + "a" * 32
ADMIN = "not-a-real-admin-token"


class Remote:
    def __init__(self, github):
        self.github = github
        self.base = "/repos/demo/example/hooks" if github else "/org/_apis/hooks/subscriptions"
        self.rows = {}
        self.calls = []
        self.posts = []
        self.fail_at = None
        self.unknown = False
        self.repo = ({"full_name": "demo/example"} if github else
                     {"id": REPO, "name": "example", "project": {"id": PROJECT, "name": "project"}})
        self.definitions = {
            str(i): {"id": i, "name": f"CI {i}", "project": {"id": PROJECT},
                     "repository": {"id": REPO, "type": "TfsGit"}}
            for i in (12, 13)
        }

    def __call__(self, method, url, headers, body):
        parsed = urlsplit(url)
        query = parse_qs(parsed.query)
        path = parsed.path
        assert parsed.scheme == "https"
        self.calls.append((method, path))
        assert parsed.netloc == ("api.github.com" if self.github else "dev.azure.com")
        assert headers["Authorization"].startswith("Bearer " if self.github else "Basic ")
        if path in ("/repos/demo/example", "/org/project/_apis/git/repositories/example"):
            return self.repo, {}
        if path == "/org/project/_apis/build/definitions":
            return {"value": [d for d in self.definitions.values() if d["name"] == query["name"][0]]}, {}
        if path.startswith("/org/project/_apis/build/definitions/"):
            return self.definitions[path.rsplit("/", 1)[1]], {}
        if path == self.base and method == "GET":
            rows = list(self.rows.values())
            return (rows if self.github else {"value": rows}), {}
        if path == self.base and method == "POST":
            self.posts.append(deepcopy(body))
            fail = len(self.posts) == self.fail_at
            if fail and not self.unknown:
                raise ProviderError("Provider returned HTTP 400")
            number = len(self.posts)
            identifier = number if self.github else f"a0000000-0000-0000-0000-{number:012}"
            row = dict(deepcopy(body), id=identifier)
            if self.github:
                del row["config"]["secret"]
            else:
                del row["consumerInputs"]["basicAuthPassword"]
                row["publisherInputs"]["hostId"] = PROJECT
                row["publisherInputs"]["branch"] = ""
            self.rows[str(identifier)] = row
            if fail:
                raise ProviderError("Provider HTTPS or JSON response failed")
            return row, {}
        if path.startswith(self.base + "/") and method == "GET":
            return self.rows[path.rsplit("/", 1)[1]], {}
        raise AssertionError((method, path))


class SetupSubscriptionsTests(unittest.TestCase):
    def setUp(self):
        self.credentials = {
            "LENS_REVIEW_TOKEN": "not-a-real-review-token",
            "LENS_HOOK_ADMIN_TOKEN": ADMIN,
            "LENS_WEBHOOK_SECRET": SECRET,
        }
        self.enterContext(patch("pr_subscriptions.os", SimpleNamespace(environ=self.credentials)))
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name).resolve()
        self.manager = SimpleNamespace(context="context")
        self.profile = {"revision": "original"}
        self.enterContext(patch("pr_setup.directory", return_value=self.folder))
        self.enterContext(patch("pr_setup.current", return_value=self.profile))

    def use_provider(self, github):
        self.profile["config"] = {
            "provider": "github" if github else "ado", "trunk": "main",
            "repository": "demo/example" if github else "org/project/example",
            "reviewer": "91" if github else PROJECT,
            "checks": ["verify@97"] if github else ["12", "13"],
        }
        remote = Remote(github)
        self.enterContext(patch("pr_providers._https", remote))
        return remote

    def command(self, action, **fields):
        return configure(self.manager, SimpleNamespace(action="pr-hook-" + action, repository=KEY, **fields))

    def plan(self):
        return self.command("plan", endpoint=ENDPOINT)["revision"]

    def test_dry_plan_rejects_cross_scope_and_modified_profile(self):
        remote = self.use_provider(True)
        for endpoint in (ENDPOINT + "?secret=x", ENDPOINT + "#x", ENDPOINT.replace("https", "http"),
                         ENDPOINT.replace("receiver", "reviewer@receiver"), ENDPOINT.replace(KEY, "b" * 32),
                         ENDPOINT.replace("/lens", ":443/lens"), ENDPOINT.upper()):
            with self.subTest(endpoint=endpoint), self.assertRaisesRegex(ValueError, "canonical HTTPS"):
                self.command("plan", endpoint=endpoint)
        revision = self.plan()
        self.assertFalse(remote.calls)
        with self.assertRaisesRegex(ValueError, "exact revision"):
            self.command("install", revision="wrong")
        self.profile["revision"] = "updated"
        with self.assertRaisesRegex(ValueError, "profile has changed"):
            self.command("install", revision=revision)
        self.assertFalse(remote.calls)

    def test_github_install_readback_and_retry(self):
        remote = self.use_provider(True)
        remote.rows["99"] = {"id": 99, "config": {"url": "https://unrelated.example.test"}}
        revision = self.plan()
        first = self.command("install", revision=revision)
        self.assertEqual(first["subscriptions"], {"repository": 1})
        self.assertEqual(first["delivery"], "test-required")
        self.assertEqual(remote.posts, [{
            "name": "web", "active": True, "events": ["pull_request", "push", "check_run"],
            "config": {"url": ENDPOINT, "content_type": "json", "insecure_ssl": "0", "secret": SECRET},
        }])
        self.assertEqual(self.command("install", revision=revision), first)
        self.assertEqual(self.command("verify")["status"], "verified")
        self.assertIn("99", remote.rows)
        for path in self.folder.iterdir():
            self.assertNotIn(SECRET, path.read_text(encoding="utf-8"))
            self.assertNotIn(ADMIN, path.read_text(encoding="utf-8"))
        remote.rows["1"]["active"] = False
        with self.assertRaisesRegex(ValueError, "conflicting"):
            self.command("verify")

    def test_github_wrong_repository_and_conflicting_existing_hook(self):
        remote = self.use_provider(True)
        revision = self.plan()
        remote.repo["full_name"] = "other/example"
        with self.assertRaisesRegex(ValueError, "different repository"):
            self.command("install", revision=revision)
        remote.repo["full_name"] = "demo/example"
        remote.rows["1"] = {"id": 1, "config": {"url": ENDPOINT}, "events": ["push"]}
        with self.assertRaisesRegex(ValueError, "conflicting"):
            self.command("install", revision=revision)
        self.assertFalse(remote.posts)
        self.assertEqual(remote.rows["1"]["events"], ["push"])

    def test_ado_scoped_filters_and_partial_recovery(self):
        remote = self.use_provider(False)
        revision = self.plan()
        remote.fail_at = 2
        with self.assertRaisesRegex(ValueError, "HTTP 400"):
            self.command("install", revision=revision)
        self.assertEqual(len(remote.rows), 1)
        with self.assertRaisesRegex(ValueError, "incomplete"):
            self.command("verify")
        self.assertEqual(self.command("install", revision=revision)["status"], "configured")
        self.assertEqual(len(remote.rows), 5)
        self.assertEqual(len(remote.posts), 6)
        result = self.command("verify")
        self.assertEqual(len(result["subscriptions"]), 5)
        self.assertEqual(result["buildDefinitions"], ["12", "13"])
        expected = {
            "git.pullrequest.created": {"repository": REPO},
            "git.pullrequest.updated": {"repository": REPO},
            "git.push": {"repository": REPO},
        }
        for post in remote.posts:
            self.assertEqual(post["consumerInputs"], {"url": ENDPOINT, "basicAuthUsername": "lens",
                                                      "basicAuthPassword": SECRET, "resourceDetailsToSend": ""})
            self.assertEqual(post["publisherInputs"]["projectId"], PROJECT)
            filters = {k: v for k, v in post["publisherInputs"].items() if k != "projectId"}
            if post["eventType"] == "build.complete":
                self.assertIn(filters["definitionName"], {"CI 12", "CI 13"})
            else:
                self.assertEqual(filters, expected[post["eventType"]])

    def test_ado_declines_foreign_definition_before_first_write(self):
        remote = self.use_provider(False)
        remote.definitions["13"]["repository"]["id"] = PROJECT
        with self.assertRaisesRegex(ValueError, "does not match"):
            self.command("install", revision=self.plan())
        self.assertFalse(remote.posts)

    def test_unknown_post_result_requires_readback_before_retrying(self):
        remote = self.use_provider(True)
        remote.fail_at = 1
        remote.unknown = True
        revision = self.plan()
        with self.assertRaisesRegex(ValueError, "HTTPS or JSON"):
            self.command("install", revision=revision)
        rows, remote.rows = remote.rows, {}
        with self.assertRaisesRegex(ValueError, "awaiting readback"):
            self.command("install", revision=revision)
        remote.rows = rows
        self.assertEqual(self.command("install", revision=revision)["status"], "configured")
        self.assertEqual(len(remote.posts), 1)

    def test_admin_token_must_be_distinct_before_provider_access(self):
        remote = self.use_provider(True)
        revision = self.plan()
        with patch.dict(self.credentials, {"LENS_HOOK_ADMIN_TOKEN": SECRET}):
            with self.assertRaisesRegex(ValueError, "separate LENS_HOOK_ADMIN_TOKEN"):
                self.command("install", revision=revision)
        self.assertFalse(remote.calls)


if __name__ == "__main__":
    unittest.main()
