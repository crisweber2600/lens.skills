"""Exercise AppHost proposals, product isolation and approved updates."""

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / ".agents/skills/lens-flow/scripts"))

from apphosts import MANIFEST, environment_for, managed, run_apphosts
from registration import store
from wiki_git import Checkout


WEB = '<Project Sdk="Microsoft.NET.Sdk.Web" />'


class AppHostTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name).resolve()
        self.home = root / "home"
        self.home.mkdir()
        state = self.home / ".lens"
        state.mkdir()
        self.manager = SimpleNamespace(home=self.home, folder=state, context="test-context",
                                       map_path=self.home / "lens-repositories.json")
        store(self.manager.map_path, {"version": 1, "revision": "test", "products": {"one": "One", "two": "Two"},
                                      "repositories": [{"id": "api", "name": "API", "products": ["one"]},
                                                       {"id": "web", "name": "Web", "products": ["one"]},
                                                       {"id": "other", "name": "Other", "products": ["two"]}]})
        self.checkout_paths = {}
        self.repository(root, "api", {"Api.csproj": WEB,
                                     "Legacy.csproj": '<Project><Sdk Name="Aspire.AppHost.Sdk" /></Project>',
                                     "Decoy.csproj": '<Project Sdk="Microsoft.NET.Sdk" />'})
        self.repository(root, "web", {"Web.csproj": WEB})
        self.repository(root, "other", {"Other.csproj": WEB})
        self.target = self.home / "aspire/dev"
        self.settings = {"name": "dev", "product": "one",
                         "services": {"api": {"repository": "api", "path": "Api.csproj"}}}

    def git(self, path, *args):
        subprocess.run(["git", "-C", str(path), *args], capture_output=True, check=True)

    def repository(self, root, name, files):
        path = root / name
        path.mkdir()
        self.git(path, "init", "-b", "main")
        self.git(path, "config", "user.name", "AppHost Test")
        self.git(path, "config", "user.email", "apphost-test@example.invalid")
        for filename, data in files.items():
            (path / filename).write_text(data, encoding="utf-8")
        self.commit(path)
        self.checkout_paths[name] = path

    def commit(self, path):
        self.git(path, "add", ".")
        self.git(path, "commit", "-m", "Service fixture")

    def run_apphost(self, action, settings=None, revision=None):
        checkouts = {repo: Checkout(path) for repo, path in self.checkout_paths.items()}
        return run_apphosts(self.manager, "apphost-" + action, checkouts, settings, revision)

    def test_discover_committed_projects_and_preserve_apphost(self):
        checkout = self.checkout_paths["api"]
        (checkout / "Decoy.csproj").write_text(WEB, encoding="utf-8")
        candidates = self.run_apphost("candidates")
        self.assertEqual(candidates["services"], [
            {"repository": "api", "path": "Api.csproj"},
            {"repository": "other", "path": "Other.csproj"},
            {"repository": "web", "path": "Web.csproj"},
        ])
        self.assertEqual(candidates["existing"], [{"repository": "api", "path": "Legacy.csproj"}])
        draft = self.run_apphost("propose", self.settings)
        self.assertEqual(draft["evidence"]["existing"], candidates["existing"])
        self.assertFalse(self.target.exists())
        saved = self.run_apphost("approve", revision=draft["revision"])
        self.assertEqual(saved["apphost"], draft["proposal"])
        self.assertEqual(managed(self.home, "one"), [saved["apphost"]])
        self.assertEqual(managed(self.home, "two"), [])
        self.assertNotIn(str(checkout), (self.target / MANIFEST).read_text())
        self.assertTrue((checkout / "Legacy.csproj").is_file())
        self.assertEqual(self.run_apphost("approve", revision=draft["revision"]), saved)
        registered = {repo: Checkout(path) for repo, path in self.checkout_paths.items()}
        variable = saved["apphost"]["services"]["api"]["environment"]
        self.assertEqual(environment_for(self.home, "dev", registered), {variable: str(checkout)})
        (checkout / "Api.csproj").unlink()
        with self.assertRaisesRegex(ValueError, "trusted local checkout"):
            environment_for(self.home, "dev", registered)

    def test_adding_service_keeps_approved_binding_and_wires_named_dependency(self):
        draft = self.run_apphost("propose", self.settings)
        saved = self.run_apphost("approve", revision=draft["revision"])["apphost"]
        draft = self.run_apphost("propose", {"name": "dev", "product": "one",
                                            "services": {"client": {"repository": "web", "path": "Web.csproj"}},
                                            "references": {"client": ["api"]}})
        self.assertEqual(draft["proposal"]["services"]["api"], saved["services"]["api"])
        self.assertEqual(managed(self.home, "one"), [saved])
        updated = self.run_apphost("approve", revision=draft["revision"])["apphost"]
        self.assertEqual(updated["references"], {"client": ["api"]})
        self.assertEqual(managed(self.home, "one"), [updated])

    def test_noop_approval_checks_staleness_and_other_product_ignores_edited_scaffold(self):
        draft = self.run_apphost("propose", self.settings)
        self.run_apphost("approve", revision=draft["revision"])
        draft = self.run_apphost("propose", self.settings)
        (self.checkout_paths["api"] / "README.md").write_text("Source changed", encoding="utf-8")
        self.commit(self.checkout_paths["api"])
        with self.assertRaisesRegex(ValueError, "evidence changed"):
            self.run_apphost("approve", revision=draft["revision"])
        file = self.target / "Program.cs"
        file.write_bytes(file.read_bytes().replace(b"\n", b"\r\n"))
        self.assertEqual(len(managed(self.home, "one")), 1)
        file.write_bytes(b"Customized scaffold")
        with self.assertRaisesRegex(ValueError, "edited files"):
            managed(self.home, "one")
        self.assertEqual(managed(self.home, "two"), [])

    def test_reject_product_leak_stale_sources_and_unmanaged_target(self):
        with self.assertRaisesRegex(ValueError, "registered to this product"):
            self.run_apphost("propose", {"name": "dev", "product": "one",
                                        "services": {"other": {"repository": "other", "path": "Other.csproj"}}})
        draft = self.run_apphost("propose", self.settings)
        (self.checkout_paths["api"] / "README.md").write_text("Updated Git evidence", encoding="utf-8")
        self.commit(self.checkout_paths["api"])
        with self.assertRaisesRegex(ValueError, "evidence changed"):
            self.run_apphost("approve", revision=draft["revision"])
        self.target.mkdir(parents=True)
        file = self.target / "Program.cs"
        file.write_text("Hand-written entry point", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "Preserve it"):
            self.run_apphost("propose", self.settings)
        self.assertEqual(file.read_text(), "Hand-written entry point")


if __name__ == "__main__":
    unittest.main()
