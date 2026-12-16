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
import lens_stop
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

    def test_devin_uses_only_shared_instructions_in_an_existing_project(self):
        self.hooks.parent.mkdir()
        self.hooks.write_bytes(b"{unfinished")
        self.override.write_bytes(b"Existing override")
        self.guide.write_bytes(b"# Project\n")
        with locked(self.home, "setup"):
            result = lens_hooks.project_hooks(self.home, install=True, harness="devin")
        self.assertEqual(result["status"], "configured")
        self.assertEqual(result["file"], "AGENTS.md")
        self.assertEqual(result["events"], [])
        self.assertIn("flow complete", result["verification"])
        self.assertNotIn("trust", result)
        self.assertEqual(lens_hooks.project_hooks(self.home, harness="devin"), result)
        self.assertEqual(self.hooks.read_bytes(), b"{unfinished")
        self.assertEqual(self.override.read_bytes(), b"Existing override")
        self.assertFalse((self.home / ".devin").exists())
        original = self.guide.read_bytes()
        self.assertTrue(original.startswith(b"# Project\n"))
        self.assertEqual(lens_hooks.instructions(original), original)
        self.guide.write_bytes(original.replace(b"## Lens Flow", b"## My edits"))
        with locked(self.home, "setup"):
            retry = lens_hooks.project_hooks(self.home, install=True, harness="devin")
        self.assertEqual(retry["status"], "incomplete")
        self.assertIn(b"## My edits", self.guide.read_bytes())

    def test_devin_checks_the_last_marker_byte_including_bom_and_crlf(self):
        prefix = b"\xef\xbb\xbf" + "Notes é\r\n".encode()
        block = lens_hooks.BLOCK.replace("\n", "\r\n").encode()
        original = prefix + b"x" * (16384 - len(prefix) - 4 - len(block))
        self.guide.write_bytes(original)
        with locked(self.home, "setup"):
            result = lens_hooks.project_hooks(self.home, install=True, harness="devin")
        self.assertEqual(result["status"], "configured")
        saved = self.guide.read_bytes()
        self.assertEqual(saved, original + b"\r\n\r\n" + block + b"\r\n")
        too_long = saved.replace(b"Notes", b"Notes!")
        self.guide.write_bytes(too_long)
        check = lens_hooks.project_hooks(self.home, harness="devin")
        self.assertEqual(check["status"], "incomplete")
        self.assertIn("truncated", check["warnings"][0])
        self.assertEqual(self.guide.read_bytes(), too_long)
        self.assertFalse(self.hooks.parent.exists())

    def test_devin_rejects_global_settings_before_taking_a_write_lock(self):
        env = dict(os.environ, HOME=str(self.root), USERPROFILE=str(self.root),
                   XDG_CONFIG_HOME=str(self.root / "config"), APPDATA=str(self.root / "roaming"))
        for directory in (self.root, self.root / ".devin", self.root / "config/devin", self.root / "roaming/devin"):
            directory.mkdir(parents=True, exist_ok=True)
            result = subprocess.run([sys.executable, "-B", SCRIPTS / "setup_lens.py", "--harness", "devin",
                                     "hooks-install"], cwd=directory, env=env, capture_output=True, text=True)
            self.assertEqual(result.returncode, 1, result.stderr)
            self.assertIn("profile", result.stderr)
            self.assertFalse((directory / ".lens").exists())
            self.assertFalse((directory / "AGENTS.md").exists())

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

    def test_upgrade_preserves_trusted_handler_definitions(self):
        original = {event: [{"hooks": [lens_hooks.handler(event)]}] for event in lens_hooks.CONTEXT}
        original["Stop"] = [{"hooks": [{"type": "command", "command": "echo existing"}]}]
        self.hooks.parent.mkdir()
        self.hooks.write_bytes(json.dumps({"hooks": original}).encode())
        self.install()
        hooks = json.loads(self.hooks.read_bytes())["hooks"]
        for event in lens_hooks.CONTEXT:
            self.assertEqual(hooks[event], original[event])
        self.assertEqual(hooks["Stop"][0], original["Stop"][0])
        self.assertEqual(hooks["Stop"][1]["hooks"], [lens_hooks.handler("Stop")])

    def test_stop_retries_a_broken_uv_launcher_but_never_a_denied_closeout(self):
        flow = self.home / Path(lens_hooks.SKILL).parent / "scripts/flow.py"
        flow.parent.mkdir(parents=True, exist_ok=True)
        flow.touch()
        broken = subprocess.CompletedProcess([], 2, "", "error: Failed to spawn: python")
        passed = subprocess.CompletedProcess([], 0, "verified output", "")
        refused = subprocess.CompletedProcess([], 2, "", "Proof has changed.")
        interpreters = {"uv": "uv", "python": "venv/python.exe"}
        with patch.object(lens_stop.sys, "platform", "win32"), \
                patch.object(lens_stop.shutil, "which", side_effect=interpreters.get), patch.object(
            lens_stop.subprocess, "run", side_effect=[broken, passed, refused]
        ) as run:
            deadline = lens_stop.monotonic() + 25
            self.assertEqual(lens_stop.revalidate(self.home, "a", "b", deadline), passed.stdout)
            self.assertEqual(run.call_args.args[0], ["venv/python.exe", "-E", "-B", str(flow),
                                                     "complete", "a", "--journey", "b"])
            self.assertEqual(lens_stop.revalidate(self.home, "a", "b", deadline), "")
            self.assertEqual(run.call_count, 3)

    def stop_payload(self, message):
        return {"hook_event_name": "Stop", "cwd": str(self.home), "last_assistant_message": message}

    def scope(self, topic, journey):
        folder = self.home / ".lens" / topic / "journeys" / journey
        folder.mkdir(parents=True)
        (folder / "scope.json").write_text("{}", "utf-8")

    def test_no_brief_required_to_challenge_claim(self):
        event = self.stop_payload("Completed AB#123.")
        self.assertEqual(lens_stop.check(self.home, event), {})
        self.scope("topic-a", "run-a")
        self.assertEqual(lens_stop.check(self.home, event)["decision"], "block")
        event["cwd"] = str(self.root)
        self.assertEqual(lens_stop.check(self.home, event), {})

    def test_completion_must_match_current_proof_and_named_scope(self):
        self.scope("topic-a", "run-a")
        token = f"Lens verified topic-a run-a verified-{'1' * 64}.md"
        event = self.stop_payload(f"Implementation complete.\n\n{token}")
        with patch.object(lens_stop, "revalidate", return_value=f"Other output\n{token}\n") as validate:
            self.assertEqual(lens_stop.check(self.home, event), {})
            self.assertEqual(validate.call_args.args[:3], (self.home, "topic-a", "run-a"))
            self.scope("topic-b", "run-b")
            self.assertEqual(lens_stop.check(self.home, event)["decision"], "block")
            event["last_assistant_message"] = f"Implementation complete for `.lens/topic-a/journeys/run-a`.\n\n{token}"
            self.assertEqual(lens_stop.check(self.home, event), {})
            event["last_assistant_message"] = f"Implementation complete for `.lens/topic-b/journeys/run-b`.\n\n{token}"
            self.assertEqual(lens_stop.check(self.home, event)["decision"], "block")
            self.assertEqual(validate.call_count, 3)
        event["last_assistant_message"] = f"Implementation complete for `.lens/topic-a/journeys/run-a`.\n\n{token}"
        with patch.object(lens_stop, "revalidate", return_value=token.replace("1", "2")):
            self.assertEqual(lens_stop.check(self.home, event)["decision"], "block")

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
