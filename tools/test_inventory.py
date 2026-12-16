"""Behavioral checks for local repository discovery using disposable Git checkouts."""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch


sys.path.insert(0, str(Path(__file__).resolve().parents[1] / ".agents/skills/lens-flow/scripts"))

import inventory
from inventory import discover, inspect_checkout


def git(path, *args):
    subprocess.run(["git", "-c", "core.hideDotFiles=false", "-C", str(path), *args],
                   check=True, capture_output=True)


class InventoryTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name) / "inventory"
        self.root.mkdir()
        self.home = self.root / "home"

    def repository(self, relative):
        directory = self.root / relative
        directory.mkdir(parents=True, exist_ok=True)
        git(directory, "init", "--quiet")
        return directory

    def test_grouping_shared_repository_and_omissions(self):
        paths = ("A/web", "A/api", "B/web", "shared/ui", "scratch/trial", "independent")
        for relative in (*paths, "build/unseen", ".hidden/unseen", "home/unseen"):
            directory = self.repository(relative)
            if relative in ("A/web", "B/web"):
                (directory / "package.json").write_text(
                    json.dumps({"dependencies": {"shared": "file:../../shared/ui"}}), encoding="utf-8"
                )

        candidates, proposed = discover(self.root, self.home)

        self.assertEqual(set(candidates), set(paths))
        self.assertEqual(proposed, {
            "A/api": ["A"],
            "A/web": ["A"],
            "B/web": ["B"],
            "independent": ["independent"],
            "shared/ui": ["A", "B"],
        })
        for relative, evidence in candidates.items():
            self.assertEqual(inspect_checkout(self.root, relative), evidence)

    def test_discovery_skips_regular_files_without_path_validation(self):
        self.repository("project")
        ordinary_file = self.root / "notes.txt"
        ordinary_file.touch()

        with patch.object(inventory, "_entry", wraps=inventory._entry) as checked_entry:
            candidates, proposed = discover(self.root, self.home)

        self.assertEqual(candidates, {"project": inspect_checkout(self.root, "project")})
        self.assertEqual(proposed, {"project": ["project"]})
        self.assertNotIn(ordinary_file.resolve(), [call.args[0] for call in checked_entry.call_args_list])

    def test_checkout_identity_ignores_commit_and_rejects_replacements(self):
        checkout = self.repository("workspace")
        before = inspect_checkout(self.root, "workspace")
        git(checkout, "-c", "user.name=Test", "-c", "user.email=test@example.invalid",
            "commit", "--allow-empty", "-m", "commit")
        self.assertEqual(inspect_checkout(self.root, "workspace"), before)

        git(checkout, "remote", "add", "origin", "https://username:password@example.invalid/area/repo.git")
        with_origin = inspect_checkout(self.root, "workspace")
        self.assertNotEqual(with_origin["identity"], before["identity"])

        second = self.repository("comparison")
        git(second, "remote", "add", "origin", "https://example.invalid/area/repo")
        self.assertEqual(inspect_checkout(self.root, "comparison")["remote"], with_origin["remote"])

        git(checkout, "remote", "set-url", "origin", "https://example.invalid/area/different.git")
        changed_origin = inspect_checkout(self.root, "workspace")
        self.assertNotEqual(changed_origin["identity"], with_origin["identity"])

        (checkout / ".git").rename(self.root / "retired-metadata")
        git(checkout, "init", "--quiet")
        git(checkout, "remote", "add", "origin", "https://example.invalid/area/different.git")
        self.assertNotEqual(inspect_checkout(self.root, "workspace")["identity"], changed_origin["identity"])

    def test_local_origins_never_claim_a_shared_repository_identity(self):
        one = self.repository("one/checkout")
        two = self.repository("two/checkout")
        for checkout in (one, two):
            git(checkout, "remote", "add", "origin", "../origin")
        candidates, _ = discover(self.root, self.home)
        self.assertEqual(candidates["one/checkout"]["remote"], "")
        self.assertEqual(candidates["two/checkout"]["remote"], "")
        self.assertNotEqual(candidates["one/checkout"]["identity"], candidates["two/checkout"]["identity"])

        git(one, "remote", "set-url", "origin", (self.root / "one/elsewhere").resolve().as_uri())
        changed = inspect_checkout(self.root, "one/checkout")
        self.assertEqual(changed["remote"], "")
        self.assertNotEqual(changed["identity"], candidates["one/checkout"]["identity"])

    def test_build_directory_probes_checkout_without_walking_its_contents(self):
        self.repository("build")
        self.repository("build/nested")
        candidates, proposed = discover(self.root, self.home)
        self.assertEqual(set(candidates), {"build"})
        self.assertEqual(set(proposed), {"build"})
        self.assertEqual(inspect_checkout(self.root, "build"), candidates["build"])
        with self.assertRaises(ValueError):
            inspect_checkout(self.root, "build/nested")

        candidates, _ = discover(self.root / "build", self.home)
        self.assertEqual(set(candidates), {".", "nested"})

    @unittest.skipUnless(sys.platform == "win32", "Tests case-insensitive Windows Git metadata lookup")
    def test_uppercase_git_marker_is_discovered_on_windows(self):
        checkout = self.root / "case"
        (checkout / ".GIT").mkdir(parents=True)
        if not (checkout / ".git").is_dir():
            self.skipTest("The temporary directory uses case-sensitive name lookup")
        git(checkout, "init", "--quiet")
        self.assertIn(".GIT", [entry.name for entry in checkout.iterdir()])
        candidates, _ = discover(self.root, self.home)
        self.assertEqual(candidates, {"case": inspect_checkout(self.root, "case")})

    def test_relative_scope_rejects_git_pointer_outside_and_linked_entries(self):
        checkout = self.repository("regular")
        external_pointer = self.root / "pointer"
        external_pointer.mkdir()
        (external_pointer / ".git").write_text("gitdir: ../../outside\n", encoding="utf-8")
        for relative in ("../outside", "regular/../regular", "/regular", "regular/.git", "pointer"):
            with self.subTest(relative=relative), self.assertRaises(ValueError):
                inspect_checkout(self.root, relative)
        alias = self.root / "alias"
        try:
            alias.symlink_to(checkout, target_is_directory=True)
        except OSError as error:
            if sys.platform != "win32" or error.winerror != 1314:
                raise
        else:
            with self.assertRaises(ValueError):
                inspect_checkout(self.root, "alias")
        candidates, _ = discover(self.root, self.home)
        self.assertEqual(set(candidates), {"regular"})

    def test_nested_worktree_requires_git_metadata_in_scope(self):
        checkout = self.repository("regular")
        git(checkout, "-c", "user.name=Test", "-c", "user.email=test@example.invalid",
            "commit", "--allow-empty", "-m", "commit")
        git(checkout, "worktree", "add", "--detach", str(self.root / "linked"))
        candidates, _ = discover(self.root, self.home)
        self.assertEqual(set(candidates), {"regular", "linked"})
        self.assertNotEqual(candidates["regular"]["identity"], candidates["linked"]["identity"])
        with self.assertRaises(ValueError):
            inspect_checkout(self.root / "linked", ".")


if __name__ == "__main__":
    unittest.main()
