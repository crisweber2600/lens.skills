"""Exercise AppHost proposals, product isolation and approved updates."""

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / ".agents/skills/lens-flow/scripts"))

from apphosts import LEGACY_PROGRAM, MANIFEST, discover, environment_for, managed, run_apphosts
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

    def test_discovery_reads_only_distinct_candidate_blobs_from_the_captured_trunk(self):
        repo = self.checkout_paths["web"]
        for path, data in {
            "A.csproj": WEB.encode(),  # Same object as Web.csproj
            "B.csproj": b"\xffinvalid",
            "C.csproj": b"\xef\xbb\xbf" + WEB.encode(),
            "D.csproj": WEB.encode().ljust(512 * 1024 + 1),
            "notes.txt": b"unrelated",
            "main.py": b"from fastapi import FastAPI\n# \0\n",
            "package.json": b'{"scripts":{"start":"vite"}}',
        }.items():
            (repo / path).write_bytes(data)
        self.commit(repo)
        checkout = Checkout(repo)
        (repo / "main.py").write_text("uncommitted", encoding="utf-8")
        with patch.object(checkout, "command", wraps=checkout.command) as commands:
            result = discover({"web": checkout})
        self.assertEqual([row["path"] for row in result["services"]],
                         ["A.csproj", "C.csproj", "Web.csproj", "main.py", "package.json"])
        self.assertTrue(result["applicable"])
        self.assertEqual(len(commands.call_args_list), 1)
        self.assertEqual(commands.call_args.args, ("cat-file", "--batch"))
        self.assertEqual(len(commands.call_args.kwargs["input"].splitlines()), 5)

    def test_broken_batch_falls_back_to_individual_objects(self):
        checkout = Checkout(self.checkout_paths["api"])
        command = checkout.command

        def incomplete(*args, **kwargs):
            result = command(*args, **kwargs)
            if args == ("cat-file", "--batch"):
                result.stdout = result.stdout[:-1]
            return result

        with patch.object(checkout, "command", side_effect=incomplete) as commands:
            result = discover({"api": checkout})
        self.assertEqual([row["path"] for row in result["services"]], ["Api.csproj"])
        self.assertEqual([row["path"] for row in result["existing"]], ["Legacy.csproj"])
        self.assertIn(("cat-file", "--batch"), [call.args for call in commands.call_args_list])
        self.assertTrue(any(call.args[:2] == ("cat-file", "blob") for call in commands.call_args_list))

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

    def test_add_polyglot_services_to_legacy_manifest_with_explicit_launch(self):
        source = self.checkout_paths["web"]
        (source / "package.json").write_text('{"scripts":{"start":"node server.js"}}', encoding="utf-8")
        (source / "Dockerfile").write_text("FROM scratch\n", encoding="utf-8")
        self.commit(source)
        draft = self.run_apphost("propose", self.settings)
        self.run_apphost("approve", revision=draft["revision"])
        program = self.target / "Program.cs"
        program.write_bytes(LEGACY_PROGRAM.encode())
        settings = {"name": "dev", "product": "one", "services": {
            "client": {"repository": "web", "path": "package.json", "kind": "node",
                       "launch": {"executable": "node", "args": ["server.js"], "portEnv": "PORT"}},
            "container": {"repository": "web", "path": "Dockerfile", "kind": "container",
                          "launch": {"targetPort": 8080}},
        }, "references": {"client": ["api", "container"]}}
        draft = self.run_apphost("propose", settings)
        self.assertEqual(program.read_bytes(), LEGACY_PROGRAM.encode())
        result = self.run_apphost("approve", revision=draft["revision"])
        manifest = result["apphost"]
        self.assertEqual(manifest, managed(self.home, "one")[0])
        self.assertIn("api", manifest["services"])
        self.assertEqual(manifest["services"]["client"]["launch"]["args"], ["server.js"])
        self.assertEqual(manifest["references"], {"client": ["api", "container"]})
        self.assertIn(b"AddDockerfile", program.read_bytes())
        self.assertNotIn(str(source), (self.target / MANIFEST).read_text())

    def test_new_python_manifest_preserves_an_approved_entry_point(self):
        path = self.checkout_paths["web"]
        (path / "main.py").write_text("from fastapi import FastAPI", "utf-8")
        self.commit(path)
        service = {"repository": "web", "path": "main.py", "kind": "python",
                   "launch": {"executable": "python", "args": ["main.py"]}}
        draft = self.run_apphost("propose", dict(self.settings, services={"worker": service}))
        self.run_apphost("approve", revision=draft["revision"])
        (path / "pyproject.toml").write_text('[project]\ndependencies=["fastapi"]', "utf-8")
        self.commit(path)
        bindings = environment_for(self.home, "dev", {"web": Checkout(path)})
        self.assertEqual([str(path)], list(bindings.values()))
        proposal = self.run_apphost("propose", self.settings)["proposal"]
        self.assertEqual("main.py", proposal["services"]["worker"]["path"])

    def test_reject_unsafe_polyglot_launch_and_unobserved_kind(self):
        source = self.checkout_paths["web"]
        (source / "package.json").write_text('{"scripts":{"start":"node server.js"}}', encoding="utf-8")
        self.commit(source)
        service = {"repository": "web", "path": "package.json", "kind": "node",
                   "launch": {"executable": "node", "args": ["C:/dev/private.js"]}}
        settings = {"name": "dev", "product": "one", "services": {"client": service}}
        with self.assertRaisesRegex(ValueError, "without local absolute paths"):
            self.run_apphost("propose", settings)
        service["launch"]["args"] = ["server.js"]
        service["kind"] = "python"
        with self.assertRaisesRegex(ValueError, "found on the local working trunk"):
            self.run_apphost("propose", settings)

    def test_propose_root_cwd_then_reject_absolute_cwd(self):
        source = self.checkout_paths["web"]
        (source / "package.json").write_text('{"scripts":{"start":"node server.js"}}', encoding="utf-8")
        self.commit(source)
        service = {"repository": "web", "path": "package.json", "kind": "node",
                   "launch": {"executable": "node", "args": ["server.js"], "cwd": "."}}
        settings = dict(self.settings, services={"client": service})
        draft = self.run_apphost("propose", settings)
        self.assertEqual(".", draft["proposal"]["services"]["client"]["launch"]["cwd"])
        pending = self.manager.folder / "apphost.json"
        saved = pending.read_bytes()
        service["launch"]["cwd"] = "//outside/repository"
        with self.assertRaisesRegex(ValueError, "Use a repository-relative working directory"):
            self.run_apphost("propose", settings)
        self.assertEqual(saved, pending.read_bytes())
        self.assertFalse(self.target.exists())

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
