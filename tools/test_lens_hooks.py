"""Safety, recovery and readback of Lens project guidance."""

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch


SCRIPTS = Path(__file__).resolve().parents[1] / ".agents/skills/lens-flow/scripts"
sys.path.insert(0, str(SCRIPTS))
import lens_hooks
from registration import locked


class LensHooksTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        self.home = self.root / "Home"
        skill = self.home / lens_hooks.SKILL
        skill.parent.mkdir(parents=True)
        skill.write_text("# Lens Flow", "utf-8")
        self.guide = self.home / "AGENTS.md"
        self.override = self.home / "AGENTS.override.md"
        self.hooks = self.home / lens_hooks.FILE

    def install(self, expected="configured"):
        with locked(self.home, "setup"):
            result = lens_hooks.project_hooks(self.home, install=True)
        self.assertEqual(result["status"], expected, result)
        return result["warnings"]

    def test_workflow_only_approval_and_repair(self):
        def setup(*args):
            process = subprocess.run([sys.executable, "-B", SCRIPTS / "setup_lens.py", *args],
                                     cwd=self.home, input='{"version":1}', capture_output=True, encoding="utf-8")
            self.assertEqual(process.returncode, 0, process.stderr)
            return json.loads(process.stdout)
        pending = setup("workflow-propose", "-")
        self.assertFalse(self.guide.exists() or self.hooks.exists())
        self.assertEqual(setup("workflow-approve", pending["revision"])["hooks"]["status"], "configured")
        self.hooks.unlink()
        self.assertEqual(setup("workflow-verify")["hooks"]["status"], "incomplete")
        self.assertFalse(self.hooks.exists())
        self.assertEqual(setup("workflow-resume")["hooks"]["status"], "configured")
        self.assertEqual(setup("workflow-verify")["hooks"]["status"], "configured")
        self.assertFalse((self.home / "lens-repositories.json").exists())

    def test_global_codex_directories_and_profile_are_excluded(self):
        for location in (self.home, self.home / ".codex"):
            with self.subTest(location=location), patch.object(os, "environ", {"CODEX_HOME": str(location)}):
                self.install("incomplete")
        with patch.object(Path, "home", return_value=self.home):
            self.install("incomplete")
        self.assertFalse(self.guide.exists() or self.hooks.exists())

    def test_override_and_existing_instructions_keep_encoding_and_edits(self):
        original = b"\xef\xbb\xbf# Project\r\nKeep this."
        self.guide.write_bytes(original)
        self.override.write_bytes(original)
        self.install()
        self.install()
        for file in (self.guide, self.override):
            self.assertTrue(file.read_bytes().startswith(original + b"\r\n\r\n"))
            self.assertEqual(file.read_bytes().count(lens_hooks.START.encode()), 1)
        edited = self.override.read_bytes().replace(b"## Lens Flow", b"## Edited")
        self.override.write_bytes(edited)
        self.install("incomplete")
        self.assertEqual(self.override.read_bytes(), edited)

    def test_short_or_default_project_budget_and_disabled_hooks(self):
        original = b"x" * 32500
        self.guide.write_bytes(original)
        self.assertIn("truncated", self.install("incomplete")[0])
        self.assertEqual(self.guide.read_bytes(), original)
        self.guide.unlink()
        config = self.hooks.with_name("config.toml")
        contents = b'project_doc_max_bytes = 99\n[features]\nhooks = false\n'
        config.write_bytes(contents)
        warnings = self.install("incomplete")
        self.assertIn("disables", warnings[0])
        self.assertIn("truncated", warnings[1])
        self.assertFalse(self.guide.exists())
        self.assertEqual(config.read_bytes(), contents)

    def test_malformed_or_conflicting_handlers_are_preserved(self):
        self.hooks.parent.mkdir()
        handler = lens_hooks.handler("SessionStart")
        for raw in (b'{"hooks":{},"hooks":{}}', b'{"SessionStart":[]}', b'{"hooks":{"Stop":NaN}}',
                    b'{"description":[],"hooks":{}}', b'{"$schema":"unknown","hooks":{}}',
                    b'{"hooks":{"Stop":[{"hooks":[{"type":"command"}]}]}}',
                    b'{"hooks":{"SessionStart":[{"hooks":[{"type":"mcp_tool","server":"a"}]}]}}',
                    json.dumps({"hooks": {"SessionStart": [{"matcher": "resume", "hooks": [handler]}]}}).encode(),
                    json.dumps({"hooks": {"SessionStart": [{"hooks": [handler, handler]}]}}).encode()):
            with self.subTest(raw=raw):
                self.hooks.write_bytes(raw)
                self.install("incomplete")
                self.assertEqual(self.hooks.read_bytes(), raw)

    def test_existing_command_options_follow_codex_types(self):
        def existing(**options):
            command = {"type": "command", "command": "echo test", **options}
            return {"description": None, "hooks": {"PreToolUse": [{"matcher": None, "hooks": [command]}]}}

        original = existing(statusMessage=None, timeout=None, command_windows=None, additionalContextLimit=None)
        result = json.loads(lens_hooks.merge(json.dumps(original).encode()))
        self.assertEqual(result["hooks"]["PreToolUse"], original["hooks"]["PreToolUse"])
        for options in ({"async": None}, {"async": "true"}, {"timeout": 2**64}, {"additionalContextLimit": True},
                        {"commandWindows": None, "command_windows": None}, {"command_windows": 123}):
            with self.subTest(options=options), self.assertRaises(ValueError):
                lens_hooks.merge(json.dumps(existing(**options)).encode())

    def test_existing_mcp_input_must_fit_codex_configuration(self):
        def existing(value):
            item = {"type": "mcp_tool", "server": "local", "tool": "check", "input": value}
            return json.dumps({"hooks": {"PreToolUse": [{"hooks": [item]}]}}).encode()

        raw = existing({"data": ["example", 19, {"flag": True}]})
        self.assertEqual(json.loads(lens_hooks.merge(raw))["hooks"]["PreToolUse"],
                         json.loads(raw)["hooks"]["PreToolUse"])
        for value in (None, [], {"data": [None]}):
            with self.subTest(value=value), self.assertRaises(ValueError):
                lens_hooks.merge(existing(value))

    def test_shared_file_is_never_modified(self):
        other = self.root / "outside"
        other.write_bytes(b"Outside")
        self.guide.hardlink_to(other)
        self.install("incomplete")
        self.assertTrue(self.guide.samefile(other))
        self.assertEqual(other.read_bytes(), b"Outside")

    def test_linked_configuration_is_never_written(self):
        outside = self.root / "settings"
        outside.mkdir()
        try:
            self.hooks.parent.symlink_to(outside, target_is_directory=True)
        except OSError as exc:
            if os.name != "nt":
                self.skipTest(str(exc))
            subprocess.run([os.environ["COMSPEC"], "/d", "/c", "mklink", "/J",
                            str(self.hooks.parent), str(outside)], check=True, capture_output=True)
        self.install("incomplete")
        self.assertEqual(list(outside.iterdir()), [])

    def test_concurrent_edit_wins_and_retry_preserves_it(self):
        self.guide.write_bytes(b"Before")
        rename = os.rename

        def edit(source, target):
            if source == self.guide:
                self.guide.write_bytes(b"Edited")
            rename(source, target)

        with patch.object(os, "rename", side_effect=edit):
            self.install("incomplete")
        self.assertEqual(self.guide.read_bytes(), b"Edited")
        self.install()
        self.assertTrue(self.guide.read_bytes().startswith(b"Edited"))

    def test_interrupted_claim_does_not_recreate_a_blank_guide(self):
        with locked(self.home, "setup"):
            previous = self.home / ".lens/.setup/lens-AGENTS.md.previous"
            previous.write_bytes(b"Original")
        self.assertIn(previous.name, self.install("incomplete")[0])
        self.assertFalse(self.guide.exists())
        self.assertEqual(previous.read_bytes(), b"Original")
