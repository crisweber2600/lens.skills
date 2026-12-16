"""Exercise workflow setup approvals and the settings read by delivery."""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


SCRIPTS = Path(__file__).resolve().parents[1] / ".agents/skills/lens-flow/scripts"
CLI = SCRIPTS / "setup_lens.py"
INTERRUPT = """
import os, runpy, sys
sys.path.insert(0, sys.argv[1])
import workflow_settings
move = workflow_settings.move_new
def interrupt(source, target):
    if mode == 'after':
        move(source, target)
    os._exit(81)
mode = sys.argv[2]
workflow_settings.move_new = interrupt
sys.argv = sys.argv[3:]
runpy.run_path(sys.argv[0], run_name='__main__')
"""


class WorkflowSettingsTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.settings = self.root / "lens-workflow.json"

    def command(self, *args, data=None, code=0, interrupt=None):
        bootstrap = ["-c", INTERRUPT, str(SCRIPTS), interrupt] if interrupt else []
        result = subprocess.run([sys.executable, "-B", *bootstrap, CLI, *args], cwd=self.root, input=data,
                                capture_output=True, encoding="utf-8")
        self.assertEqual(result.returncode, code, result.stderr)
        return json.loads(result.stdout) if code == 0 else result.stderr

    def propose(self, settings, *options, code=0):
        return self.command(*options, "workflow-propose", "-", data=json.dumps(settings), code=code)

    def test_devin_workflow_reproposal_binds_approval_and_recovery(self):
        settings = {"version": 1}
        devin = ("--harness", "devin")
        skill = self.root / ".agents/skills/lens-flow/SKILL.md"
        skill.parent.mkdir(parents=True)
        skill.write_bytes((SCRIPTS.parent / "SKILL.md").read_bytes())
        first = self.propose(settings, *devin)
        codex = self.propose(settings)
        proposal = self.propose(settings, *devin)
        revision = proposal["revision"]
        self.assertEqual(len({first["revision"], codex["revision"], revision}), 3)
        self.assertNotIn("harness", codex)
        self.assertEqual(proposal["harness"], "devin")
        self.assertIn("AGENTS.md", proposal["message"])
        state, = (self.root / ".lens").rglob("workflow.json")
        pending = state.read_bytes()
        self.assertIn("harness", self.command("workflow-approve", revision, code=1).lower())
        self.assertIn("Stale", self.command(*devin, "workflow-approve", first["revision"], code=1))
        self.assertEqual(state.read_bytes(), pending)
        damaged = json.loads(pending)
        self.assertEqual(damaged.pop("harness"), "devin")
        state.write_text(json.dumps(damaged), encoding="utf-8")
        self.assertIn("Stale workflow context", self.command("workflow-approve", revision, code=1))
        self.assertFalse(self.settings.exists())
        state.write_bytes(pending)
        hooks = self.command(*devin, "workflow-approve", revision)["hooks"]
        self.assertEqual((hooks["harness"], hooks["status"]), ("devin", "configured"), hooks)
        saved = {path: path.read_bytes() for path in (state, self.settings, self.root / "AGENTS.md")}
        self.assertIn("harness", self.command("workflow-resume", code=1).lower())
        self.assertEqual({path: path.read_bytes() for path in saved}, saved)
        self.assertFalse((self.root / ".codex").exists())

    def register_fixture(self, products, revision="abc"):
        (self.root / "lens-repositories.json").write_text(json.dumps({
            "version": 1, "revision": revision, "products": products, "repositories": [],
        }), encoding="utf-8")

    def deliver(self, product=None, code=0):
        process = subprocess.run(
            [sys.executable, "-B", "-c",
             "import json, sys; from pathlib import Path; sys.path.insert(0, sys.argv[1]); "
             "from workflow_settings import for_delivery; "
             "print(json.dumps(for_delivery(Path.cwd(), json.loads(sys.argv[2]))))",
             str(SCRIPTS), json.dumps(product)],
            cwd=self.root, capture_output=True, encoding="utf-8")
        self.assertEqual(process.returncode, code, process.stderr)
        return process.stderr if code else json.loads(process.stdout)

    def test_registration_and_configuration_approve_independently(self):
        self.assertEqual(self.command("workflow-show")["status"], "unconfigured")
        registration = self.command("empty")
        defaults = {"version": 1, "defaults": {
            "tracker": {"kind": "github", "destination": "team/repo"},
            "triage": {"needs-triage": "Inbox"},
            "docs": {"context": "GLOSSARY.md", "decisions": "docs/adr"},
            "pstack": {"models": {"feature, refactoring": "inherit-parent",
                                  "arena runners": ["inherit-parent", "auto @medium"]},
                       "effort": "session"},
        }}
        draft = self.propose(defaults)
        self.assertEqual(self.command("workflow-show"), draft)
        self.assertEqual(self.propose(defaults), draft)
        self.command("approve", registration["revision"])
        self.command("verify")
        self.assertFalse(self.settings.exists())
        self.assertEqual(self.deliver()["tracker"], {"kind": "local"})
        self.assertEqual(self.command("workflow-show"), draft)
        self.register_fixture({"id1": "Store"})
        workflow = defaults | {"products": {"Store": {"tracker": {"kind": "linear", "destination": "ENG"},
                                                       "pstack": {"models": {"feature": "auto @high"}}}}}
        draft = self.propose(workflow)
        self.command("workflow-approve", draft["revision"])
        self.assertEqual(self.command("workflow-verify")["settings"], workflow)
        self.assertEqual(self.command("workflow-show")["status"], "configured")
        route = self.deliver("store")
        self.assertEqual(route["tracker"], {"kind": "linear", "destination": "ENG"})
        self.assertEqual(route["triage"], {"needs-triage": "Inbox"})
        self.assertEqual(route["docs"]["context"], "GLOSSARY.md")
        self.assertEqual(route["pstack"]["models"]["refactoring"], "inherit-parent")
        self.assertEqual(route["pstack"]["models"]["feature"], "auto @high")
        self.assertEqual(self.deliver()["tracker"]["kind"], "github")
        self.assertEqual(self.propose(workflow)["status"], "configured")

    def test_reviewed_revision_is_topic_bound_and_stale_proposals_preserve_config(self):
        draft = self.propose({"version": 1})
        current = self.propose({"version": 1, "defaults": {"tracker": {"kind": "gitlab",
                                                                       "destination": "team/sub/repo"}}})
        self.assertNotEqual(current["revision"], draft["revision"])
        self.assertIn("Stale", self.command("workflow-approve", draft["revision"], code=1))
        self.assertIn("Stale", self.command("--topic", "other", "workflow-approve", current["revision"], code=1))
        self.assertFalse(self.settings.exists())
        existing = b'{"version":1,"defaults":{"tracker":{"kind":"custom","destination":"Team backlog"}}}\n'
        self.settings.write_bytes(existing)
        self.assertIn("already exists", self.command("workflow-approve", current["revision"], code=1))
        self.assertIn("already exists", self.propose({"version": 1}, code=1))
        self.assertEqual(self.settings.read_bytes(), existing)
        self.assertEqual(self.deliver()["tracker"]["kind"], "custom")

    def test_invalid_routes_do_not_create_an_approval(self):
        for tracker in (
            {"kind": "jira", "destination": "project"},
            {"kind": "github", "destination": "https://token@github.com/team/repo"},
            {"kind": "gitlab", "destination": "https://gitlab.example/team/repo?token=abc"},
            {"kind": "linear"},
            {"kind": "linear", "destination": "C:/private/queue"},
            {"kind": "custom", "destination": "/private/queue"},
            {"kind": "custom", "destination": "C:/private/queue"},
            {"kind": "local", "destination": "../shared"},
            {"kind": "local", "destination": ".lens/another-topic"},
            {"kind": "local", "destination": ".GiT/hooks"},
            {"kind": "local", "destination": "docs/NUL.txt"},
            {"kind": "custom", "destination": "https://queue.example", "guidance": "C:/docs"},
        ):
            with self.subTest(kind=tracker["kind"]):
                self.propose({"version": 1, "defaults": {"tracker": tracker}}, code=1)
                self.assertEqual(self.command("workflow-show")["status"], "unconfigured")
                self.assertFalse(self.settings.exists())

    def test_product_override_resolves_map_name_and_id(self):
        self.register_fixture({"id1": "Store"})
        draft = self.propose({"version": 1, "products": {
            "Store": {"tracker": {"kind": "local", "destination": ".scratch"}},
        }})
        self.command("workflow-approve", draft["revision"])
        self.assertEqual(self.deliver("id1")["tracker"]["destination"], ".scratch")

    def test_all_product_routes_must_resolve_unambiguously(self):
        choices = {"version": 1, "products": {"Store": {"tracker": {"kind": "local", "destination": ".scratch"}}}}
        self.assertIn("Unknown workflow product", self.propose(choices, code=1))
        self.register_fixture({"id1": "Store", "id2": "Payments"})
        for bad_key, message in (("Stroe", "Unknown workflow product"), ("id1", "Multiple workflow overrides")):
            with self.subTest(key=bad_key):
                invalid = choices | {"products": choices["products"] | {bad_key: {}}}
                self.assertIn(message, self.propose(invalid, code=1))
                self.settings.write_text(json.dumps(invalid), encoding="utf-8")
                self.assertIn(message, self.command("workflow-verify", code=1))
                self.assertIn(message, self.deliver("Payments", code=1))
                self.settings.unlink()
        self.register_fixture({"id1": "Store", "store": "Payments"})
        self.assertIn("Ambiguous workflow product", self.propose(choices, code=1))

    def test_same_routes_require_fresh_approval_when_map_changes(self):
        choices = {"version": 1, "products": {"Store": {"tracker": {"kind": "local", "destination": ".scratch"}}}}
        self.register_fixture({"id1": "Store"})
        initial = self.propose(choices)
        self.register_fixture({"id1": "Store"}, revision="def")
        self.assertEqual(self.command("workflow-show")["status"], "changed")
        self.assertIn("registration map changed", self.command("workflow-approve", initial["revision"], code=1))
        self.assertFalse(self.settings.exists())
        fresh = self.propose(choices)
        self.assertNotEqual(fresh["revision"], initial["revision"])
        self.command("workflow-approve", fresh["revision"])
        self.command("workflow-verify")
        self.register_fixture({"id1": "New Store"}, revision="ghi")
        self.assertIn("Unknown workflow product", self.deliver("New Store", code=1))

    def test_saved_workflow_verifies_with_unrelated_registration_changes(self):
        for key, changed in (("Store", {"id3": "Store"}), ("id1", {"id1": "Renamed Store"})):
            with self.subTest(override=key):
                topic = ("--topic", key.lower())
                self.register_fixture({"id1": "Store"})
                choices = {"version": 1, "products": {key: {"docs": {"context": "GLOSSARY.md"}}}}
                draft = self.propose(choices, *topic)
                self.command(*topic, "workflow-approve", draft["revision"])
                self.register_fixture({"id1": "Store", "id2": "Payments"}, revision="def")
                self.assertEqual(self.command(*topic, "workflow-verify")["settings"], choices)
                self.register_fixture(changed, revision="ghi")
                self.assertIn("product identity changed", self.command(*topic, "workflow-verify", code=1))
                self.settings.unlink()

    def test_interrupted_publication_resumes_only_the_approved_write(self):
        for timing in ("before", "after"):
            with self.subTest(timing=timing):
                topic = ("--topic", timing)
                settings = {"version": 1, "defaults": {"tracker": {"kind": "local", "destination": ".scratch"}}}
                draft = self.propose(settings, *topic)
                self.command(*topic, "workflow-approve", draft["revision"], code=81, interrupt=timing)
                self.assertEqual(self.command(*topic, "workflow-show")["status"], "saving")
                self.assertIn("Stale", self.command(*topic, "workflow-approve", draft["revision"], code=1))
                self.assertEqual(self.settings.exists(), timing == "after")
                self.assertEqual(self.command(*topic, "workflow-resume")["settings"], settings)
                self.assertEqual(self.command(*topic, "workflow-verify")["settings"], settings)
                self.settings.unlink()


if __name__ == "__main__":
    unittest.main()
