"""Exercise setup privacy and process death at the publication boundary."""

import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch


SCRIPTS = Path(__file__).resolve().parents[1] / ".agents/skills/lens-flow/scripts"
CLI = SCRIPTS / "setup_lens.py"
INJECT = """
import os, runpy, sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
import registration
move = registration.move_new
def intercept(source, destination):
    if mode == 'conflict':
        destination.write_bytes(Path('other.json').read_bytes())
    if mode == 'before':
        os._exit(81)
    if mode == 'linked':
        os.link(source, destination)
        os._exit(82)
    move(source, destination)
    if mode == 'deleted':
        destination.unlink()
        os._exit(83)
mode = sys.argv[2]
registration.move_new = intercept
sys.argv = sys.argv[3:]
runpy.run_path(sys.argv[0], run_name='__main__')
"""


class RegistrationTest(unittest.TestCase):
    def test_busy_private_draft_retries_without_deleting_previous_contents(self):
        sys.path.insert(0, str(SCRIPTS))
        try:
            from registration import store
        finally:
            sys.path.pop(0)
        target = self.root / "draft.json"
        store(target, {"revision": 1})
        replace = os.replace
        calls = []

        def busy(source, path):
            self.assertEqual(json.loads(path.read_bytes()), {"revision": 1})
            calls.append(path)
            if len(calls) == 1:
                error = PermissionError()
                error.winerror = 5
                raise error
            return replace(source, path)

        with patch("registration.os.replace", busy):
            store(target, {"revision": 2})
        self.assertEqual(len(calls), 2)
        self.assertEqual(json.loads(target.read_bytes()), {"revision": 2})

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.home = self.root / "home"
        self.environment = dict(os.environ, GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1")
        self.git(self.root, "init", "-q", "home")
        self.map = self.home / "lens-repositories.json"

    def git(self, cwd, *args):
        return subprocess.check_output(["git", *args], cwd=cwd, env=self.environment, text=True)

    def command(self, *args, fault=None, code=0):
        script = ["-c", INJECT, str(SCRIPTS), fault] if fault else []
        result = subprocess.run([sys.executable, "-B", *script, CLI, *args], cwd=self.home,
                                capture_output=True, encoding="utf-8", env=self.environment)
        self.assertEqual(result.returncode, code, result)
        if code:
            self.assertFalse(result.stdout)
            return result.stderr
        return json.loads(result.stdout)

    def seed(self):
        self.command("approve", self.command("empty")["revision"])
        self.git(self.root, "init", "-q", "source")
        return self.command("scan", str(self.root / "source"))["revision"]

    def test_devin_registration_binds_edits_and_saved_retries(self):
        devin = ("--harness", "devin")
        skill = self.home / ".agents/skills/lens-flow/SKILL.md"
        skill.parent.mkdir(parents=True)
        skill.write_bytes((SCRIPTS.parent / "SKILL.md").read_bytes())
        proposal = self.command(*devin, "empty")
        revision = proposal["revision"]
        self.assertEqual(proposal["harness"], "devin")
        self.assertIn("AGENTS.md", proposal["message"])
        state, = (self.home / ".lens").rglob("draft.json")
        pending = state.read_bytes()
        for action in (("select", revision, "{}"), ("clarify", revision),
                       ("set-trunk", revision, ".", "main"), ("approve", revision)):
            self.assertIn("harness", self.command(*action, code=1).lower())
            self.assertEqual(state.read_bytes(), pending)
            self.assertFalse(self.map.exists())
        damaged = json.loads(pending)
        self.assertEqual(damaged.pop("harness"), "devin")
        state.write_text(json.dumps(damaged), encoding="utf-8")
        self.assertIn("Stale or modified", self.command("approve", revision, code=1))
        self.assertFalse(self.map.exists())
        state.write_bytes(pending)
        self.command(*devin, "approve", revision, fault="before", code=81)
        interrupted = self.command("show")
        self.assertEqual(interrupted["harness"], "devin")
        self.assertIn("--harness devin resume", interrupted["message"])
        hooks = self.command(*devin, "resume")["hooks"]
        self.assertEqual((hooks["harness"], hooks["status"]), ("devin", "configured"), hooks)
        saved = {path: path.read_bytes() for path in (state, self.map, self.home / "AGENTS.md")}
        self.assertIn("harness", self.command("resume", code=1).lower())
        self.assertEqual({path: path.read_bytes() for path in saved}, saved)
        self.assertFalse((self.home / ".codex").exists())

    @unittest.skipUnless(os.name == "nt", "requires Windows drive paths")
    def test_deep_private_stages_publish_to_the_original_home(self):
        # Keep the actor directory and shared setup paths below MAX_PATH.
        if not re.fullmatch("[A-Za-z]:", self.root.drive) or len(str(self.root)) >= 124:
            self.skipTest("Needs a short temporary directory on a local Windows drive")
        name = "d" * (124 - len(str(self.root)))
        self.git(self.root, "init", "-q", name)
        self.home = self.root / name
        self.map = self.home / self.map.name
        self.git(self.root, "init", "-q", "source")
        source = self.root / "source"
        proposal = self.command("scan", str(source))
        revision = proposal["revision"]
        actor, = (self.home / ".lens/setup/setup").glob("*/draft.json")
        stage = actor.with_name(revision + ".part")
        self.assertLess(len(str(actor)), 260)
        self.assertGreater(len(str(stage)), 260)
        long_stage = Path("\\\\?\\" + str(stage))
        self.addCleanup(long_stage.unlink, missing_ok=True)

        self.command("approve", revision, fault="before", code=81)
        approved = json.loads(actor.read_bytes())
        self.assertEqual(approved["status"], "saving")
        self.assertEqual(self.command("resume")["revision"], revision)
        self.assertEqual(self.command("verify")["selection"], proposal["selection"])
        self.assertEqual(json.loads(self.map.read_bytes()), approved["write"]["target"])
        bindings = self.home / ".lens/.setup" / (actor.parent.name + ".json")
        binding, = json.loads(bindings.read_bytes()).values()
        self.assertEqual(binding["path"], str(source))
        self.assertFalse(long_stage.exists())

        settings = {"version": 1}
        workflow = self.command("workflow-propose", json.dumps(settings))
        workflow_stage = actor.with_name(workflow["revision"] + ".workflow-part")
        self.assertGreater(len(str(workflow_stage)), 260)
        self.addCleanup(Path("\\\\?\\" + str(workflow_stage)).unlink, missing_ok=True)
        self.command("workflow-approve", workflow["revision"])
        self.assertEqual(self.command("workflow-verify")["settings"], settings)
        self.assertEqual(json.loads((self.home / "lens-workflow.json").read_bytes()), settings)

    def test_private_data_stays_untracked_with_existing_rules(self):
        rules = self.home / ".lens/.gitignore"
        rules.parent.mkdir()
        rules.write_text("*.log\n", encoding="utf8")
        self.command("approve", self.seed())
        self.git(self.home, "add", "-A")
        product, = json.loads(self.map.read_bytes())["products"]
        self.assertCountEqual(self.git(self.home, "ls-files").splitlines(),
                              [".lens/.gitignore", self.map.name, "wiki/README.md", f"wiki/products/{product}.md"])
        self.assertEqual(rules.read_text(encoding="utf8"), "*.log\n")

    def test_duplicate_origin_requires_one_path(self):
        for name in ("first", "second"):
            self.git(self.root, "init", "-q", name)
            self.git(self.root / name, "remote", "add", "origin", "https://example.invalid/common.git")
        draft = self.command("scan", str(self.root))
        self.assertEqual({}, draft["selection"])
        self.assertEqual(["first", "second"], draft["excluded"])
        self.assertIn("choose one", draft["message"])
        self.command("select", draft["revision"], '{"first":["A"],"second":["B"]}', code=1)
        edited = self.command("select", draft["revision"], '{"second":["B"]}')
        self.command("approve", edited["revision"])
        self.assertEqual({"second": ["B"]}, self.command("verify")["selection"])

    def test_competing_publication_and_explicit_restart(self):
        revision = self.seed()
        edit = json.loads(self.map.read_bytes())
        edit["revision"] = "newer"
        other = json.dumps(edit).encode()
        (self.home / "other.json").write_bytes(other)
        self.command("approve", revision, fault="conflict", code=1)
        self.assertIn("newer edit", self.command("resume", code=1))
        self.command("restart", revision)
        self.assertEqual("pending", self.command("scan", str(self.root / "source"))["status"])
        self.assertEqual(other, self.map.read_bytes())

    def test_linked_worktrees_share_one_registration_without_a_remote(self):
        self.git(self.root, "init", "-q", "app")
        app = self.root / "app"
        self.git(app, "-c", "user.name=Test", "-c", "user.email=test@example.invalid",
                 "commit", "--allow-empty", "-qm", "Initial")
        self.git(app, "worktree", "add", "-q", "--detach", "../review")
        for name, product in (("app", "One"), ("review", "Two")):
            draft = self.command("scan", str(self.root))
            self.assertEqual(draft["selection"], {})
            self.assertEqual(draft["excluded"], ["app", "review"])
            self.command("select", draft["revision"], '{"app":["One"],"review":["Two"]}', code=1)
            selected = self.command("select", draft["revision"], json.dumps({name: [product]}))
            self.command("approve", selected["revision"])
            self.command("verify")
            data = json.loads(self.map.read_bytes())
            row, = data["repositories"]
            if name == "app":
                original = row["id"]
            else:
                self.assertEqual(original, row["id"])
                self.assertEqual(["One", "Two"], [data["products"][key] for key in row["products"]])

    def test_recover_after_claiming_predecessor(self):
        self.command("approve", self.seed(), fault="before", code=81)
        self.assertIn("interrupted", self.command("--topic", "other", "empty", code=1))
        self.command("resume")
        self.assertEqual("saved", self.command("verify")["status"])
        self.assertEqual(1, len(json.loads(self.map.read_bytes())["repositories"]))

    def test_restart_restores_claim_when_source_has_moved(self):
        revision = self.seed()
        original = self.map.read_bytes()
        self.command("approve", revision, fault="before", code=81)
        (self.root / "source").rename(self.root / "moved")
        self.assertIn("checkout", self.command("resume", code=1))
        self.command("restart", revision)
        self.assertEqual(original, self.map.read_bytes())
        self.assertEqual("pending", self.command("scan", str(self.root / "moved"))["status"])

    def test_interruption_between_link_and_unlink(self):
        self.command("approve", self.command("empty")["revision"], fault="linked", code=82)
        self.assertEqual(2, self.map.stat().st_nlink)
        self.command("resume")
        self.assertEqual(1, self.map.stat().st_nlink)
        self.assertEqual("saved", self.command("verify")["status"])

    def test_removed_publication_is_not_recreated(self):
        self.command("approve", self.command("empty")["revision"], fault="deleted", code=83)
        self.assertIn("newer edit", self.command("resume", code=1))
        self.assertFalse(self.map.exists())


if __name__ == "__main__":
    unittest.main()
