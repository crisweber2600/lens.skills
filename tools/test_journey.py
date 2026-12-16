"""Run the human approval protocol through the same CLI in fresh processes."""
import io
import os
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from contextlib import chdir, redirect_stdout
from pathlib import Path
from unittest.mock import patch

import yaml

FLOW = Path(__file__).resolve().parents[1] / ".agents/skills/lens-flow/scripts/flow.py"


class SessionWriter(unittest.TestCase):
    def test_bundled_writer_uses_its_local_helper_without_another_interpreter(self):
        temp = self.enterContext(tempfile.TemporaryDirectory(prefix="lens session "))
        folder = Path(temp) / "notes"
        self.enterContext(patch.object(sys, "path", [str(FLOW.parent), *sys.path]))
        import flow

        output = io.StringIO()
        before = sys.path[:]
        with patch.dict(sys.modules, frontmatter=None), redirect_stdout(output), \
                patch.object(subprocess, "run", side_effect=AssertionError("Started a child process")):
            flow.ideas(folder, "start", "--topic", "Café", "--goal", "Read this")
            flow.ideas(folder, "add", "--type", "idea", "--by", "user", "--text", "Line one\nLine two")
            flow.ideas(folder, "set", "--key", "status", "--value", "complete")
            self.assertIsNone(sys.modules["frontmatter"])
        self.assertEqual(before, sys.path)
        self.assertEqual([json.loads(line)["entries"] for line in output.getvalue().splitlines()], [0, 1, 1])
        _, header, body = (folder / "ideas.md").read_text("utf-8").split("---", 2)
        self.assertEqual(yaml.safe_load(header)["status"], "complete")
        self.assertIn("(idea by user) Line one Line two", body)

    def test_malformed_log_reports_the_writer_error_without_appending(self):
        temp = self.enterContext(tempfile.TemporaryDirectory(prefix="lens session "))
        log = Path(temp) / ".lens/notes/ideas.md"
        log.parent.mkdir(parents=True)
        log.write_bytes(b"missing header")
        result = subprocess.run([sys.executable, "-B", FLOW, "note", "notes", "user", "idea", "new"],
                                cwd=temp, capture_output=True, encoding="utf-8")
        self.assertEqual(1, result.returncode)
        self.assertIn("has no frontmatter", result.stderr)
        self.assertNotIn("Traceback", result.stderr)
        self.assertEqual(log.read_bytes(), b"missing header")


class Snapshot(unittest.TestCase):
    def test_failed_copy_can_retry_without_publishing_partial_bytes(self):
        self.enterContext(patch.object(sys, "path", [str(FLOW.parent), *sys.path]))
        import journey
        folder = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        (folder / "prototype.md").write_text("Trial", encoding="utf-8")
        source = folder / "prototype/sample.bin"
        source.parent.mkdir()
        source.write_bytes(b"approved prototype")
        revision = journey.snapshot(folder, required=False, save=False)
        archive = folder / "snapshots" / revision
        original = Path.open

        class Interrupted(io.BytesIO):
            def read(self, size=-1):
                if self.tell():
                    raise OSError("interrupted copy")
                return super().read(3)

        for stream, error in ((Interrupted(b"approved prototype"), OSError),
                              (io.BytesIO(b"concurrent change"), ValueError)):
            reads = 0

            def changed(path, *args, **kwargs):
                nonlocal reads
                if path == source:
                    reads += 1
                    if reads == 2:
                        return stream
                return original(path, *args, **kwargs)

            with patch.object(Path, "open", changed), self.assertRaises(error):
                journey.snapshot(folder, required=False)
            self.assertFalse(archive.exists())
            self.assertEqual(list(archive.parent.iterdir()), [])
        with patch.object(journey.os, "link", side_effect=OSError("hard links unavailable")):
            self.assertEqual(revision, journey.snapshot(folder, required=False))
        self.assertEqual((archive / "prototype/sample.bin").read_bytes(), source.read_bytes())

    def test_concurrent_snapshots_must_match_and_never_replace_a_published_copy(self):
        self.enterContext(patch.object(sys, "path", [str(FLOW.parent), *sys.path]))
        import journey
        for other in (b"original", b"different"):
            folder = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
            (folder / "prototype.md").write_bytes(b"original")
            revision = journey.snapshot(folder, required=False, save=False)
            archive = folder / "snapshots" / revision
            rename = journey.os.rename

            def publish_first(source, target):
                self.assertEqual(target, archive)
                archive.mkdir()
                (archive / "prototype.md").write_bytes(other)
                rename(source, target)

            with patch.object(journey.os, "rename", publish_first):
                if other == b"original":
                    self.assertEqual(journey.snapshot(folder, required=False), revision)
                else:
                    with self.assertRaisesRegex(ValueError, "Saved prototype differs"):
                        journey.snapshot(folder, required=False)
            self.assertEqual((archive / "prototype.md").read_bytes(), other)
            self.assertEqual(list(archive.parent.iterdir()), [archive])


class Journey(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory(prefix="lens review ")
        self.addCleanup(work.cleanup)
        self.root = Path(work.name).resolve()
        self.topic = self.root / ".lens/marker"
        self.command("start", "--topic", "Reading", "--goal", "Save my place")
        self.command("note", "user", "idea", "Keep the line without sharing raw-session-secret")
        self.command("plan", "--outcome", "Return to a selected line and publish reports",
                     "--constraint", "Reports support CSV",
                     "--question", "What should persist?", "--question", "Publish a summary?")
        self.command("ticket", "copy", "--question", "Which line?", "--needs", "d1")
        self.command("ticket", "replace", "--question", "Replace a marker?", "--needs", "copy")
        self.command("decide", "d1", "--answer", "Line number", "--reason", "No transcript needed")
        self.assertIs(self.read()["guided"], True)

    def command(self, verb, *args, fails=False):
        proc = subprocess.run([sys.executable, "-B", FLOW, verb, "marker", *args], cwd=self.root,
                              capture_output=True, encoding="utf-8", timeout=30)
        output = proc.stdout + proc.stderr
        self.assertEqual(proc.returncode != 0, fails, (verb, args, output))
        self.assertNotIn("Traceback", output)
        return output.strip()

    def read(self):
        return yaml.safe_load((self.topic / "plan.yaml").read_text("utf-8"))

    def settle(self):
        self.command("decide", "copy", "--answer", "Selected line", "--reason", "One action")
        self.command("decide", "replace", "--answer", "Yes", "--reason", "Only latest needed")
        self.command("decide", "d2", "--answer", "separate-secret", "--reason", "different branch")
        plan = self.read()
        plan["examples"] = {
            "success": dict(given="A line", when="Mark", then="Saved", observe="Read disk"),
            "boundary": dict(given="No line", when="Mark", then="No marker", observe="Read unchanged disk"),
            "other": dict(given="separate-secret", when="Publish", then="Confirm", observe="Inspect result"),
        }
        (self.topic / "plan.yaml").write_text(yaml.safe_dump(plan), "utf-8")

    def approve(self, stage, name="save"):
        token = self.command("present", name, stage)
        self.command("approve", name, stage, token, "--by", "Product owner", "--reason", "Matches the trial")
        return token

    def prepare(self):
        self.settle()
        self.command("journey", "save", "--decision", "replace", "--outcome", "Save the selected line")
        folder = self.topic / "journeys/save"
        (folder / "approach.md").write_text("Extend the CLI with a disposable store.", "utf-8")
        self.approve("approach")
        (folder / "prototype.md").write_text("Mark. The line is saved.", "utf-8")
        (folder / "prototype").mkdir()
        (folder / "prototype/run.py").write_text("print('Saved')", "utf-8")
        (folder / "logic.mmd").write_text("flowchart TD\n  Mark --> Saved", "utf-8")
        (folder / "scenarios.feature").write_text(
            "Feature: Mark a line\nScenario: success\n Given A line\n When Mark\n Then Saved\n"
            "Scenario: boundary\n Given No line\n When Mark\n Then No marker\n", "utf-8")
        (folder / "architecture.md").write_text("Local persistence over sync for offline support.", "utf-8")
        return folder

    def review(self):
        self.command("review", "--journey", "save", "--accepted", "--by", "External", "--result", "Checked against the trial")

    def test_wayfinder(self):
        self.command("map", "--decline")
        self.assertEqual(self.read()["route"], "grill-with-docs")
        self.command("map", "--accept")
        self.command("map", "--decline", fails=True)
        self.assertEqual(self.read()["decisions"]["d1"]["reason"], "No transcript needed")
        self.assertIn("wayfinder ready: d2, copy", self.command("status"))
        self.command("claim", "copy", "--owner", "one")
        self.command("decide", "copy", "--answer", "Current", "--reason", "Immediate", fails=True)
        self.command("decide", "replace", "--answer", "Always", "--reason", "Latest", fails=True)
        self.command("decide", "copy", "--owner", "one", "--answer", "Current", "--reason", "Immediate")
        self.assertIn("wayfinder ready: d2, replace", self.command("status"))
        self.command("decide", "d2", "--answer", "Later", "--reason", "Private")
        self.command("reopen", "d1", "--reason", "New information")
        decisions = self.read()["decisions"]
        self.assertEqual(decisions["copy"]["answer"], "")
        self.assertEqual(decisions["d2"]["answer"], "Later")
        history, = (self.topic / "history").glob("*.json")
        self.assertEqual(json.loads(history.read_bytes())["earlier"]["copy"]["answer"], "Current")
        self.assertIn("wayfinder ready: d1", self.command("status"))
        print("Grill with Docs retained prior reasons across decline, accept and targeted reopening.")

    def test_journey(self):
        self.assertIn("--journey", self.command("handoff", fails=True))
        folder = self.prepare()
        scope = ("--journey", "save")
        self.command("handoff", fails=True)
        self.command("present", "save", "architecture", fails=True)
        token = self.command("present", "save", "journey")
        prototype = folder / "prototype.md"
        old = prototype.read_bytes()
        prototype.write_text("Mark. Confirm. The line is saved.", "utf-8")
        self.command("approve", "save", "journey", token, "--by", "User", "--reason", "OK", fails=True)
        prototype.write_bytes(old)
        self.approve("journey")
        self.command("handoff", *scope, fails=True)
        self.approve("architecture")
        self.command("tickets", *scope)
        for message in (self.command("status", *scope),
                        self.command("present", "save", "development", fails=True)):
            self.assertIn("independent review", message)
            self.assertNotIn("decision-review.json", message)
        self.assertFalse((folder / "decision-review.json").exists())
        self.assertFalse((folder / "approvals/development.json").exists())
        self.review()
        self.command("handoff", *scope, fails=True)
        self.approve("development")
        self.command("handoff", *scope)
        brief = (folder / "brief.md").read_text("utf-8")
        for secret in ("raw-session-secret", "separate-secret", "ideas.md", "publish reports", "Reports support"):
            self.assertNotIn(secret, brief)
        self.assertIn("[prototype](snapshots/", brief)
        self.assertIn("Line number", brief)
        self.command("reopen", "d2", "--reason", "New context")
        self.command("handoff", *scope)
        self.assertEqual(brief, (folder / "brief.md").read_text("utf-8"))
        (folder / "prototype/run.py").write_text("print('Confirm first')", "utf-8")
        self.assertIn("stale", self.command("handoff", *scope, fails=True))
        (folder / "prototype/run.py").write_text("print('Saved')", "utf-8")
        self.command("reopen", "d1", "--reason", "Changed needs")
        self.command("handoff", *scope, fails=True)
        self.assertEqual(self.read()["decisions"]["replace"]["answer"], "")
        print("Only the reviewed journey reached the brief. Changed controls and affected decisions blocked reuse.")

    def test_scenarios_match_any_duplicate_and_reject_in_plan_order(self):
        folder = self.prepare()
        scenarios = folder / "scenarios.feature"
        feature, success, boundary = scenarios.read_text("utf-8").split("Scenario: ")
        wrong_success = success.replace("When Mark", "When Skip")
        scenarios.write_text(feature + "Scenario: " + wrong_success +
                             "Scenario: " + boundary.removesuffix(" Then No marker\n") +
                             "Scenario: " + success.replace(" Given", "\tGiven"),
                             "utf-8")
        self.assertIn("in Scenario: boundary.", self.command("present", "save", "journey", fails=True))
        scenarios.write_text(feature + "Scenario: " + wrong_success +
                             "Scenario: " + boundary.removesuffix(" Then No marker\n"), "utf-8")
        self.assertIn("in Scenario: success.", self.command("present", "save", "journey", fails=True))
        scenarios.write_text(feature + "Scenario: " + wrong_success +
                             "Scenario: " + boundary + "Scenario: " + success + "Scenario: " + wrong_success,
                             "utf-8")
        self.approve("journey")

    def test_checkpoint_preserves_binary_snapshot_and_rejects_truncated_archive(self):
        folder = self.prepare()
        scope = ("--journey", "save")
        sample = bytes(range(256)) * 5000
        (folder / "prototype/sample.bin").write_bytes(sample)
        checkpoint = (*scope, "--step", "try", "--version", "first", "--next", "Try again")
        self.command("checkpoint", *checkpoint)
        saved = json.loads(self.command("restore", *scope))
        self.assertFalse(saved["changed"])
        archived = Path(saved["saved_prototype"]) / "prototype/sample.bin"
        self.assertEqual(archived.read_bytes(), sample)
        archived.write_bytes(sample[:-1])
        pointer = (folder / "checkpoint.json").read_bytes()
        self.assertIn("Saved prototype differs.", self.command("checkpoint", *checkpoint, fails=True))
        self.assertEqual((folder / "checkpoint.json").read_bytes(), pointer)
        self.assertEqual(archived.read_bytes(), sample[:-1])
        self.assertIn("Saved prototype changed.", self.command("restore", *scope, fails=True))
        archived.unlink()
        self.assertIn("Saved prototype differs.", self.command("checkpoint", *checkpoint, fails=True))
        self.assertFalse(archived.exists())
        self.assertEqual((folder / "checkpoint.json").read_bytes(), pointer)

    def test_continuity(self):
        folder = self.prepare()
        scope = ("--journey", "save")
        watched = self.root / "source.txt"
        watched.write_text("v1")
        revision = self.command("checkpoint", *scope, "--step", "mark", "--version", "first",
                                "--next", "Try returning", "--inputs", '{"line": 27}', "--watch", "source.txt")
        self.assertFalse(json.loads(self.command("restore", *scope))["changed"])
        watched.write_text("v2")
        (folder / "prototype.md").write_text("Updated")
        self.assertIn("saved version", self.command("status", *scope))
        self.command("checkpoint", *scope, "--step", "return", "--version", "second", "--next", "Compare")
        saved = json.loads(self.command("restore", *scope, "--revision", revision))
        self.assertCountEqual(saved["changed"], ["source.txt", "prototype"])
        self.assertEqual(saved["inputs"]["line"], 27)
        self.assertEqual((Path(saved["saved_prototype"]) / "prototype.md").read_text(), "Mark. The line is saved.")
        self.assertEqual((folder / "prototype.md").read_text(), "Updated")
        other = folder.with_name("foreign")
        shutil.copytree(folder, other)
        self.command("restore", "--journey", "foreign", fails=True)
        self.command("checkpoint", "--journey", "foreign", "--step", "one", "--version", "v1",
                     "--next", "Retry", fails=True)
        self.command("handoff", "--journey", "foreign", fails=True)
        self.command("checkpoint", *scope, "--step", "mark", "--version", "third", "--next", "Retry",
                     "--watch", ".lens/marker/journeys/foreign/prototype.md", fails=True)
        print("Restored original mock line 27, detected both revisions and rejected foreign scope.")

    def test_status_rereads_before_reusing_checkpoint_plan(self):
        self.enterContext(patch.object(sys, "path", [str(FLOW.parent), *sys.path]))
        import flow

        path = self.topic / "plan.yaml"
        before = path.read_bytes()
        after = before.replace(b"Line number", b"Page number")
        stat = path.stat()
        (self.root / "source.txt").write_bytes(b"watched")
        self.command("checkpoint", "--step", "Read the draft", "--version", "first",
                     "--next", "Compare the answer", "--watch", "source.txt")
        pointer = (self.topic / "checkpoint.json").read_bytes()
        original = flow.sources

        def check_sources(folder, names):
            if edit:
                path.write_bytes(after)
                os.utime(path, ns=(stat.st_atime_ns, stat.st_mtime_ns))
            return original(folder, names)

        for edit, answer in ((False, "Line number"), (True, "Page number")):
            output = io.StringIO()
            with self.subTest(edit=edit), chdir(self.root), redirect_stdout(output), \
                    patch.object(sys, "argv", [str(FLOW), "status", "marker"]), \
                    patch.object(flow, "sources", check_sources), \
                    patch.object(yaml, "safe_load", wraps=yaml.safe_load) as parse:
                flow.main()
                loads = [a.args[0] for a in parse.call_args_list if "Return to a selected line" in a.args[0]]
                self.assertEqual(loads, [before.decode(), after.decode()] if edit else [before.decode()])
                self.assertIn("Resume Read the draft · first · Next Compare the answer", output.getvalue())
                self.assertIn(f"answer: {answer}", output.getvalue())
                self.assertEqual(path.read_bytes(), after if edit else before)
                self.assertEqual(path.stat().st_size, stat.st_size)
                self.assertEqual(path.stat().st_mtime_ns, stat.st_mtime_ns)
                self.assertEqual((self.topic / "checkpoint.json").read_bytes(), pointer)
                changed = ["decisions or scope"] if edit else []
                self.assertEqual(json.loads(self.command("restore"))["changed"], changed)

    def test_checkpoint_status_without_plan(self):
        (self.topic / "plan.yaml").unlink()
        self.command("checkpoint", "--step", "Read the ideas", "--version", "first", "--next", "Choose one")
        output = self.command("status")
        self.assertIn("Resume Read the ideas · first · Next Choose one", output)
        self.assertIn("Brainstorm", output)
        self.assertEqual(json.loads(self.command("restore"))["changed"], [])

    def test_draft_and_edited_prerequisite(self):
        folder = self.prepare()
        (folder / "logic.mmd").unlink()
        scope = ("--journey", "save")
        self.command("checkpoint", *scope, "--step", "mark", "--version", "draft", "--next", "Retry")
        saved = json.loads(self.command("restore", *scope))
        self.assertFalse(saved["changed"])
        plan = self.read()
        plan["decisions"]["d1"]["answer"] = "Paragraph"
        (self.topic / "plan.yaml").write_text(yaml.safe_dump(plan), "utf-8")
        self.assertIn("decisions or scope", json.loads(self.command("restore", *scope))["changed"])
        self.assertIn("Reopened", self.command("status", *scope))
        self.assertEqual(self.read()["decisions"]["replace"]["answer"], "")


if __name__ == "__main__":
    unittest.main()
