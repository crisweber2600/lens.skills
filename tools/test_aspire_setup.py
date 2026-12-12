"""Verify CLI provisioning and safe publication of staged Aspire skills."""

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / ".agents/skills/lens-flow/scripts"))

import aspire_setup

ASPIREIFY_HEADER = """---
name: aspireify
description: Connect an existing application to an Aspire AppHost.
---
# Aspireify
"""
ASPIREIFY_ENTRY = ASPIREIFY_HEADER + (
    "First [review the services](references/scan-and-propose.md). "
    "Then [wire the AppHost](references/apphost-wiring.md) and [validate it](references/validation.md).\n"
)
GUIDES = {
    "references/scan-and-propose.md": "Identify the services and their dependencies.",
    "references/apphost-wiring.md": "Add each approved service to the AppHost.",
    "references/validation.md": "Check each service reference against the plan.",
}


def skill_files(name):
    if name == "aspireify":
        return {"SKILL.md": ASPIREIFY_ENTRY, **GUIDES}
    return {"SKILL.md": f"# {name}"}


class AspireSetupTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        self.home = self.root / "home"
        self.home.mkdir()
        self.cli = self.root / aspire_setup.ASPIRE_NAME

    def stage(self, destination, names=aspire_setup.SKILLS):
        for name in names:
            for relative, text in skill_files(name).items():
                path = destination / name / relative
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(text, encoding="utf-8")

    def link_directory(self, link, target):
        try:
            link.symlink_to(target, target_is_directory=True)
        except OSError as error:
            if os.name != "nt":
                raise
            # A directory junction needs no symlink privilege on Windows.
            result = subprocess.run(
                [os.environ["COMSPEC"], "/d", "/c", "mklink", "/J", str(link), str(target)],
                capture_output=True,
            )
            if result.returncode:
                self.skipTest(str(error))

    def test_legacy_setup_copies_workspace_only_output_and_preserves_edits(self):
        with patch.object(aspire_setup, "_command") as command, patch.object(
            aspire_setup, "find_cli", return_value=self.cli
        ), patch.object(aspire_setup, "_install_cli") as installer:
            def agent_init(args, cwd, environment):
                self.assertNotEqual(cwd, self.home)
                self.assertNotEqual(environment["USERPROFILE"], str(Path.home()))
                self.assertNotEqual(environment["ASPIRE_HOME"], os.getenv("ASPIRE_HOME"))
                if args[-1] == "--help":
                    return subprocess.CompletedProcess(args, 0, "--skill-locations --skills --workspace-root --non-interactive", "")
                self.assertEqual(args[1:], ["agent", "init", "--workspace-root", cwd,
                                           "--non-interactive", "--skill-locations", "github", "--skills",
                                           ",".join(aspire_setup.SKILLS)])
                self.assertEqual(args[-1].split(",").count("aspireify"), 1)
                self.stage(cwd / ".github/skills", (*aspire_setup.SKILLS, "playwright-cli"))
                return subprocess.CompletedProcess(args, 0, "", "")

            command.side_effect = agent_init
            skills = self.home / aspire_setup.SKILL_DIR
            self.stage(skills, ["aspireify", "unrelated"])
            existing = skills / "aspireify/SKILL.md"
            edited = ASPIREIFY_ENTRY.replace("name: aspireify", 'name: "aspireify" # Home Repo')
            edited += "Keep the project's existing service names.\n"
            existing.write_text(edited, encoding="utf-8")
            result = aspire_setup.run(self.home)
            rerun = aspire_setup.run(self.home)
            installer.assert_not_called()

        self.assertEqual(result["status"], "ready")
        self.assertEqual(len(result["added"]), len(aspire_setup.SKILLS) - 1)
        self.assertEqual(result["preserved"], [".agents/skills/aspireify"])
        self.assertEqual(existing.read_text(encoding="utf-8"), edited)
        self.assertTrue((skills / "unrelated/SKILL.md").is_file())
        self.assertFalse((skills / "playwright-cli").exists())
        self.assertFalse((self.home / ".github").exists())
        self.assertEqual(rerun["status"], "ready")
        self.assertEqual(rerun["added"], [])
        self.assertEqual(len(rerun["preserved"]), len(aspire_setup.SKILLS))

    def test_missing_cli_installs_once_and_scoped_agent_init_uses_official_release(self):
        def command(args, cwd, environment):
            if args[-1] == "--help":
                return subprocess.CompletedProcess(args, 0, "--agents --scope --skills --non-interactive", "")
            self.assertEqual(args[1:], ["agent", "init", "--agents", "none", "--scope",
                                       "project", "--skills", "aspire", "--non-interactive"])
            return subprocess.CompletedProcess(args, 0, "", "")

        def download(url, destination):
            self.assertEqual(url, aspire_setup.SKILLS_RELEASE)
            with ZipFile(destination, "w") as archive:
                for name in (*aspire_setup.SKILLS, *aspire_setup.OPTIONAL_SKILLS):
                    for relative, text in skill_files(name).items():
                        archive.writestr(f"aspire-skills-release/skills/{name}/{relative}", text)
                archive.writestr("aspire-skills-release/.mcp.json", "{}")

        with patch.object(aspire_setup, "find_cli", return_value=None), patch.object(
            aspire_setup, "_install_cli", return_value=self.cli
        ) as installer, patch.object(aspire_setup, "_command", side_effect=command), patch.object(
            aspire_setup, "_download", side_effect=download
        ):
            result = aspire_setup.run(self.home)
        installer.assert_called_once()
        self.assertTrue(result["cli_installed"])
        self.assertEqual(result["status"], "ready")
        self.assertIn(".agents/skills/aspireify", result["added"])
        self.assertTrue(aspire_setup.aspireify_available(self.home))
        self.assertTrue((self.home / ".agents/skills/aspire-terminals/SKILL.md").is_file())
        self.assertFalse((self.home / ".mcp.json").exists())

    def test_cli_discovery_ignores_checkout_executables(self):
        candidate = self.home / aspire_setup.ASPIRE_NAME
        candidate.touch()
        with patch.object(Path, "home", return_value=self.root), patch.object(
            os, "get_exec_path", return_value=[str(self.home)]
        ), patch.object(aspire_setup, "_version") as version:
            self.assertIsNone(aspire_setup.find_cli(exclude=self.home))
        version.assert_not_called()

    def test_bootstrap_passes_supported_non_profile_flags(self):
        destination = self.root / "bin"

        def download(url, script):
            script.write_text("older bootstrap without completions", encoding="utf-8")

        def command(arguments, cwd, environment, timeout):
            skip_path = "-SkipPath" if os.name == "nt" else "--skip-path"
            self.assertEqual(arguments[-2:], [destination, skip_path])
            self.assertEqual(cwd, self.root)
            self.assertEqual(environment["USERPROFILE"], str(self.root / "profile"))
            destination.mkdir()
            (destination / aspire_setup.ASPIRE_NAME).touch()
            return subprocess.CompletedProcess(arguments, 0, "", "")

        with patch.object(aspire_setup, "_command", side_effect=command), patch.object(
            aspire_setup, "_download", side_effect=download
        ), patch.object(aspire_setup, "_version", return_value=True):
            self.assertEqual(aspire_setup._install_cli(self.root, destination, set()),
                             destination / aspire_setup.ASPIRE_NAME)

    def test_unsupported_init_does_not_change_project(self):
        help_result = subprocess.CompletedProcess([], 0, "--skills", "")
        with patch.object(aspire_setup, "find_cli", return_value=self.cli), patch.object(
            aspire_setup, "_command", return_value=help_result
        ):
            result = aspire_setup.run(self.home)
        self.assertEqual(result["status"], "unsupported")
        self.assertEqual(list(self.home.iterdir()), [])

    def test_publish_checks_for_missing_skills_before_creating_project_directories(self):
        source = self.root / "source"
        self.stage(source, ["aspire"])
        with self.assertRaisesRegex(RuntimeError, "expected workflow skills"):
            aspire_setup._publish(self.home, source, [], [])
        self.assertEqual(list(self.home.iterdir()), [])

    def test_missing_or_broken_staged_aspireify_prevents_publication(self):
        source = self.root / "source"
        self.stage(source)
        skill = source / "aspireify/SKILL.md"
        skill.unlink()
        with patch.object(aspire_setup, "find_cli", return_value=self.cli), patch.object(
            aspire_setup, "_agent_init", return_value=(source, "Staged")
        ):
            for content in (None, b" ", b"\xff", b"user edit", ASPIREIFY_HEADER.encode(),
                            ASPIREIFY_ENTRY.replace("name: aspireify", "name: deploy").encode(),
                            (ASPIREIFY_ENTRY + '[Guide](references/guide.md "Install")').encode(),
                            (ASPIREIFY_ENTRY + "[Guide](<references/guide.md>)").encode()):
                with self.subTest(content=content):
                    if content is not None:
                        skill.write_bytes(content)
                    result = aspire_setup.run(self.home)
                    self.assertEqual(result["status"], "error")
                    self.assertIn("aspireify", result["message"])
                    self.assertEqual(list(self.home.iterdir()), [])

    def test_aspireify_rejects_placeholders_and_other_skills_without_overwriting_them(self):
        source = self.root / "source"
        self.stage(source)
        self.stage(self.home / aspire_setup.SKILL_DIR)
        entry = self.home / aspire_setup.SKILL_DIR / "aspireify/SKILL.md"
        for content in ("user edit", "# Aspireify", ASPIREIFY_HEADER + "## Next steps\n",
                        ASPIREIFY_HEADER + "## [Wiring](references/apphost-wiring.md)\n",
                        ASPIREIFY_HEADER + "Use [guide](references/apphost-wiring.md",
                        ASPIREIFY_HEADER + "user edit\n",
                        ASPIREIFY_ENTRY.replace("name: aspireify", "name:aspireify"),
                        ASPIREIFY_ENTRY.replace("name: aspireify", "name: deploy"),
                        ASPIREIFY_ENTRY.replace("name: aspireify", "name: deploy\nname: aspireify"),
                        ASPIREIFY_ENTRY.replace("name: aspireify", "metadata:\n  name: aspireify")):
            with self.subTest(content=content):
                entry.write_text(content, "utf-8")
                self.assertFalse(aspire_setup.aspireify_available(self.home))
                with self.assertRaisesRegex(RuntimeError, "incomplete.*aspireify"):
                    aspire_setup._publish(self.home, source, [], [])
                self.assertEqual(entry.read_text("utf-8"), content)

    def test_aspireify_needs_the_local_wiring_guides_even_with_edited_instructions(self):
        self.stage(self.home / aspire_setup.SKILL_DIR, ["aspireify"])
        local = self.home / aspire_setup.SKILL_DIR / "aspireify"
        edited = ASPIREIFY_HEADER + 'Use [our AppHost guide](./references/apphost-wiring.md#setup "Install").\n'
        (local / "SKILL.md").write_text(edited, "utf-8")
        self.assertTrue(aspire_setup.aspireify_available(self.home))
        for relative, content in GUIDES.items():
            with self.subTest(relative=relative):
                guide = local / relative
                guide.write_text(" \n", "utf-8")
                self.assertFalse(aspire_setup.aspireify_available(self.home))
                guide.unlink()
                self.assertFalse(aspire_setup.aspireify_available(self.home))
                guide.write_text(content, "utf-8")

    def test_aspireify_check_is_local_and_read_only(self):
        self.stage(self.root / aspire_setup.SKILL_DIR, ["aspireify"])
        with patch.object(Path, "home", return_value=self.root), patch.object(
            aspire_setup, "find_cli"
        ) as discover, patch.object(aspire_setup, "_download") as download:
            self.assertFalse(aspire_setup.aspireify_available(self.home))
            self.assertEqual(list(self.home.iterdir()), [])
            local = self.home / aspire_setup.SKILL_DIR / "aspireify"
            local.mkdir(parents=True)
            self.assertFalse(aspire_setup.aspireify_available(self.home))
            self.stage(self.home / aspire_setup.SKILL_DIR, ["aspireify"])
            entry = local / "SKILL.md"
            entry.write_bytes(b"\xff")
            self.assertFalse(aspire_setup.aspireify_available(self.home))
            for link in ("[Guide](./references/guide.md#install)", '[Guide](references/guide.md "Install")',
                         "[Guide](<references/guide.md>)"):
                entry.write_text(ASPIREIFY_ENTRY + link, "utf-8")
                self.assertFalse(aspire_setup.aspireify_available(self.home), link)
            (local / "references/guide.md").write_text("# Install", "utf-8")
            self.assertTrue(aspire_setup.aspireify_available(self.home))
            discover.assert_not_called()
            download.assert_not_called()

    def test_aspireify_check_rejects_redirected_directories(self):
        external = self.root / "external"
        skill = aspire_setup.SKILL_DIR / "aspireify"
        references = skill / "references"
        self.stage(external / aspire_setup.SKILL_DIR, ["aspireify"])
        self.assertTrue(aspire_setup.aspireify_available(external))
        for directory in (skill.parent.parent, skill.parent, skill, references):
            with self.subTest(directory=directory):
                home = self.home / directory.name
                link = home / directory
                link.parent.mkdir(parents=True)
                if directory == references:
                    (home / skill / "SKILL.md").write_text(ASPIREIFY_ENTRY, "utf-8")
                self.link_directory(link, external / directory)
                self.assertTrue((home / skill / "SKILL.md").is_file())
                self.assertFalse(aspire_setup.aspireify_available(home))

    def test_publish_preserves_and_reports_an_incomplete_existing_skill(self):
        source = self.root / "source"
        self.stage(source)
        existing = self.home / ".agents/skills/aspire"
        existing.mkdir(parents=True)
        preserved = []
        with self.assertRaisesRegex(RuntimeError, "Existing Aspire skill locations are incomplete"):
            aspire_setup._publish(self.home, source, [], preserved)
        self.assertEqual(list(existing.iterdir()), [])
        self.assertEqual(preserved, [".agents/skills/aspire"])

    def test_partial_skill_with_missing_local_references_is_not_ready(self):
        source = self.root / "source"
        self.stage(source)
        local = self.home / aspire_setup.SKILL_DIR / "aspireify"
        self.stage(self.home / aspire_setup.SKILL_DIR, ["aspireify"])
        header = ASPIREIFY_ENTRY + "[Required](references/guide.md#install)"
        (local / "SKILL.md").write_text(header, "utf-8")
        with self.assertRaisesRegex(RuntimeError, "incomplete.*aspireify"):
            aspire_setup._publish(self.home, source, [], [])
        self.assertEqual((local / "SKILL.md").read_text("utf-8"), header)
        (local / "references/guide.md").write_text("# Install", "utf-8")
        self.assertTrue(aspire_setup._complete_skill(local))

    def test_publish_rejects_a_redirected_skill_root(self):
        source = self.root / "source"
        self.stage(source)
        other = self.root / "other"
        other.mkdir()
        self.link_directory(self.home / ".agents", other)
        with self.assertRaisesRegex(RuntimeError, "Expected a local directory"):
            aspire_setup._publish(self.home, source, [], [])
        self.assertEqual(list(other.iterdir()), [])
