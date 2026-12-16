"""Exercise approved delivery tickets through Lens CLI commands."""

import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import yaml

from test_proof_cli import CASES, SCRIPTS, STALE, TRIAL


class TicketDeliveryTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="lens tickets ")
        self.addCleanup(temporary.cleanup)
        self.home = Path(temporary.name).resolve()
        self.topic = self.home / ".lens/delivery"
        self.journey = self.topic / "journeys/register"
        self.work = self.journey / "work.yaml"
        self.env = dict(os.environ, GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1")
        subprocess.run(["git", "init", "-q"], cwd=self.home, env=self.env, check=True)

    def cli(self, script, *args, fails=False, stdin=None):
        result = subprocess.run([sys.executable, "-B", SCRIPTS / script, *args], cwd=self.home,
                                env=self.env, capture_output=True, encoding="utf-8", input=stdin,
                                timeout=30)
        self.assertEqual(result.returncode != 0, fails, result)
        self.assertNotIn("Traceback", result.stderr)
        return result.stderr.strip() if fails else result.stdout.strip()

    def flow(self, action, *args, fails=False):
        return self.cli("flow.py", action, "delivery", *args, fails=fails)

    def scoped(self, action, *args, fails=False):
        return self.flow(action, "--journey", "register", *args, fails=fails)

    def approve(self, stage):
        revision = self.flow("present", "register", stage)
        self.flow("approve", "register", stage, revision, "--by", "Trial user",
                  "--reason", "Matches the agreed approval and readback.")

    def prepare(self, *, combined=False):
        self.flow("start", "--topic", "Setup", "--goal", "Register an empty Home Repo")
        self.flow("note", "user", "idea", "unshared-brainstorm-marker")
        self.flow("plan", "wayfinder", "--guided", "--outcome", "Save the approved draft",
                  "--question", "Can the draft be empty?", "--question", "Add an unrelated feature?")
        plan_path = self.topic / "plan.yaml"
        plan = yaml.safe_load(plan_path.read_bytes())
        plan["decisions"]["d1"].update(answer="Yes", reason="The Home Repo can start empty.")
        plan["decisions"]["d2"].update(answer="unrelated-decision-marker", reason="Separate work.")
        plan["examples"] = CASES
        plan_path.write_text(yaml.safe_dump(plan), encoding="utf-8")
        self.flow("journey", "register", "--decision", "d1", "--outcome", "Register the approved draft",
                  "--recording", "transcript", "--exception", "The CLI has no visual controls.")
        scenarios = ["Feature: Approving an empty Home Repo"]
        for case, example in CASES.items():
            scenarios.append(f"  Scenario: {case}")
            scenarios.extend(f"    {key.title()} {example[key]}" for key in ("given", "when", "then"))
        for name, content in {
            "approach.md": "Try the CLI in a disposable directory.",
            "prototype.md": "Draft an empty selection. Approve the displayed revision.",
            "logic.mmd": "flowchart TD\nDraft --> Approval\nApproval --> Registry\n",
            "scenarios.feature": "\n".join(scenarios),
            "architecture.md": "Persist and reopen the local registry.",
        }.items():
            (self.journey / name).write_text(content, encoding="utf-8")
        if combined:
            return
        self.approve("approach")
        self.approve("journey")
        self.scoped("tickets", fails=True)
        self.approve("architecture")

    def review(self):
        self.scoped("review", "--accepted", "--by", "Design reviewer", "--result", "The work follows the scenarios.")

    def handoff(self):
        self.review()
        self.approve("development")
        self.scoped("handoff")
        return (self.journey / "brief.md").read_text(encoding="utf-8")

    def test_combined_review_requires_current_authority_dispatch_and_proof(self):
        self.prepare(combined=True)
        self.scoped("checkpoint", "--step", "Implementation complete", "--version", "1", "--next", "Close",
                    fails=True)
        self.scoped("complete", fails=True)
        authority = "--authorize-development"
        revision = self.flow("present", "register", "combined", authority)
        approval = ("approve", "register", "combined", revision, "--by", "Operator", "--reason", "Local fix")
        self.flow(*approval, fails=True)
        self.write_work(self.definitions())
        self.flow(*approval, authority, fails=True)
        self.work.unlink()
        self.flow(*approval, authority)
        self.scoped("handoff", fails=True)
        self.scoped("review", "--by", "Reader", "--result", "Unresolved findings", fails=True)
        self.review()
        self.scoped("handoff")
        self.assertTrue(json.loads(self.scoped("dispatch"))["preview"])
        self.assertIn("Dispatch", self.scoped("check", "success", "--", sys.executable, "-V", fails=True))
        self.scoped("dispatch", "--implementer", "Design reviewer", fails=True)
        self.scoped("dispatch", "--implementer", "Worker")
        self.scoped("check", "success", "--", sys.executable, "-V")
        self.scoped("checkpoint", "--step", "Unit tests passed", "--version", "1", "--next", "Gather proof")
        self.scoped("complete", fails=True)
        self.assertFalse(json.loads(self.scoped("board"))["verified"])
        (self.journey / "architecture.md").write_text("Different approach", encoding="utf-8")
        self.scoped("handoff", fails=True)
        self.scoped("complete", fails=True)

    def test_combined_design_alone_does_not_authorize_development(self):
        self.prepare(combined=True)
        self.approve("combined")
        self.review()
        self.scoped("handoff", fails=True)
        self.approve("development")
        self.scoped("handoff")

    def test_legacy_worktree_must_share_registered_git_metadata(self):
        self.prepare()
        self.handoff()
        self.scoped("dispatch", "--implementer", "Worker")
        sibling = Path(tempfile.mkdtemp(prefix="lens-linked-", dir=self.home.parent))
        self.addCleanup(subprocess.run, ["git", "worktree", "remove", str(sibling)], cwd=self.home, env=self.env)
        (self.home / "server.py").write_text("print('ok')", encoding="utf-8")
        (self.home / ".lens/repos.json").write_text('{"repos":{"service":"."}}', encoding="utf-8")
        for args in (["add", "server.py"], ["-c", "user.name=Trial", "-c", "user.email=test@example.invalid",
                       "commit", "-qm", "Test source"], ["worktree", "add", "-q", "--detach", str(sibling)]):
            subprocess.run(["git", *args], cwd=self.home, env=self.env, check=True)
        self.scoped("check", "--source", f"worktree:service:{sibling.name}:server.py",
                    "success", "--", sys.executable, "-V")
        self.scoped("check", "--source", "worktree:service:..:server.py",
                    "success", "--", sys.executable, "-V", fails=True)
        with tempfile.TemporaryDirectory(prefix="alias-", dir=sibling.parent) as copied:
            alias = Path(copied)
            (alias / ".git").write_bytes((sibling / ".git").read_bytes())
            (alias / "server.py").write_bytes((sibling / "server.py").read_bytes())
            self.scoped("check", "--source", f"worktree:service:{alias.name}:server.py",
                        "success", "--", sys.executable, "-V", fails=True)

    def definitions(self):
        return {
            "stories": {"operator": {"actor": "Home Repo operator", "need": "Start with no products",
                                     "benefit": "Register the Home Repo before selecting products"}},
            "tickets": {
                "save": {"title": "Save the approved draft", "outcome": CASES["success"]["then"],
                         "stories": ["operator"], "needs": [], "cases": ["success"]},
                "reject": {"title": "Reject a stale approval", "outcome": CASES["boundary"]["then"],
                           "stories": ["operator"], "needs": ["save"], "cases": ["boundary"]},
            },
        }

    def write_work(self, definitions):
        self.work.write_text(yaml.safe_dump(definitions, sort_keys=False), encoding="utf-8")

    def states(self):
        return {ticket["id"]: ticket["state"] for ticket in json.loads(self.scoped("board"))["tickets"]}

    def check(self, case, fails=False, integrated=False):
        evidence = "evidence/combined" if integrated else "evidence"
        capture = self.journey / evidence / f"{case}.txt"
        options = ["--integrated"] if integrated else ["--source", "trial.py"]
        output = self.scoped("check", *options, case, "--", sys.executable,
                             "-B", "trial.py", str(SCRIPTS / "setup_lens.py"), case, str(capture),
                             STALE, fails=fails)
        if fails:
            self.assertFalse(capture.exists(), output)
            return
        folder = self.journey / "integration" if integrated else self.journey
        receipt = json.loads((folder / f"{case}.json").read_bytes())
        self.assertIn("trial.py", receipt["sources"])
        self.assertEqual(receipt["exit"], 0)
        return capture, receipt["run"]

    def accept_save(self, reviewer, fails=False):
        return self.scoped("accept-ticket", "save", "--by", reviewer, "--result",
                           "Reopened the saved registry with zero products and repositories.", fails=fails)

    def test_named_dispatch_selects_the_second_ready_ticket(self):
        self.prepare()
        work = self.definitions()
        work["tickets"]["reject"]["needs"] = []
        self.write_work(work)
        self.scoped("tickets")
        self.handoff()
        self.assertEqual(self.states(), {"save": "ready", "reject": "ready"})
        self.assertEqual(json.loads(self.scoped("dispatch"))["ticket"]["id"], "save")
        preview = json.loads(self.scoped("dispatch", "reject"))
        self.assertTrue(preview["preview"])
        self.assertEqual(preview["ticket"]["id"], "reject")
        self.assertEqual(json.loads(self.flow("dispatch", "reject", "--journey", "register")), preview)
        literal = self.cli("flow.py", "dispatch", "--journey", "register", "--", "delivery", "--help", fails=True)
        self.assertIn("No matching ready ticket", literal)
        self.assertFalse(list(self.journey.rglob("dispatch-*.json")))
        assigned = json.loads(self.scoped("dispatch", "reject", "--implementer", "Worker"))
        self.assertEqual(assigned["ticket"], preview["ticket"])
        receipt, = self.journey.rglob("dispatch-*.json")
        self.assertEqual(receipt.name, "dispatch-reject.json")
        self.assertEqual(json.loads(receipt.read_bytes()), assigned["pstack"])

    def test_local_tickets_use_current_observed_proof_to_unlock_dependencies(self):
        self.prepare()
        definitions = self.definitions()
        del definitions["tickets"]["reject"]
        self.write_work(definitions)
        self.scoped("tickets", fails=True)

        definitions = self.definitions()
        definitions["tickets"]["reject"]["cases"].append("outside-journey")
        self.write_work(definitions)
        self.scoped("tickets", fails=True)

        definitions = self.definitions()
        definitions["tickets"]["save"]["needs"] = ["reject"]
        self.write_work(definitions)
        self.scoped("tickets", fails=True)

        definitions = self.definitions()
        self.write_work(definitions)
        self.scoped("tickets")
        delivery, = (self.journey / "delivery").glob("*/spec.md")
        self.assertRegex(delivery.parent.name, r"^[a-f0-9]{64}$")
        ticket = delivery.parent / "tickets/save.md"
        reject = delivery.parent / "tickets/reject.md"
        self.assertIn(CASES["success"]["then"], ticket.read_text(encoding="utf-8"))
        self.assertIn(CASES["boundary"]["then"], reject.read_text(encoding="utf-8"))
        self.assertIn("Home Repo operator", delivery.read_text(encoding="utf-8"))

        self.review()
        definitions["tickets"]["reject"]["title"] = "Reject an outdated approval"
        self.write_work(definitions)
        self.flow("present", "register", "development", fails=True)
        self.scoped("tickets")
        updated, = (document for document in (self.journey / "delivery").glob("*/tickets/reject.md")
                    if document != reject)
        self.flow("present", "register", "development", fails=True)
        self.approve("combined")
        brief = self.handoff()
        updated = self.journey / "delivery" / json.loads(self.scoped("board"))["revision"] / "tickets/reject.md"
        self.assertIn("tickets/save.md", brief)
        self.assertIn("tickets/reject.md", brief)
        for private in ("unshared-brainstorm-marker", "unrelated-decision-marker"):
            self.assertNotIn(private, brief)

        self.assertEqual(self.states(), {"save": "ready", "reject": "blocked"})
        self.assertIn("No matching ready ticket", self.scoped("dispatch", "reject", fails=True))
        first = json.loads(self.scoped("dispatch", "--implementer", "Worker"))
        self.assertEqual(first["ticket"]["id"], "save")
        self.assertEqual(first["examples"], {"success": CASES["success"]})
        self.assertTrue((self.journey / first["snapshot"] / "logic.mmd").exists())
        self.scoped("link-ticket", "save", "--ref", "example/lens#123", fails=True)
        evidence = self.journey / "evidence"
        evidence.mkdir()
        (self.home / "trial.py").write_text(TRIAL, encoding="utf-8")
        self.check("boundary", fails=True)
        capture, run = self.check("success")
        self.accept_save("Ticket reviewer", fails=True)
        observed = "Reopened registry: zero repositories and products."
        self.assertIn(observed, capture.read_text(encoding="utf-8"))
        manifest = evidence / "success.json"
        manifest.write_text(json.dumps({
            "run": run, "observer": "Trial observer", "entry": "Setup Lens approve",
            "outcome": CASES["success"]["then"], "downstream": observed,
            "capture": {"path": "evidence/success.txt", "sha256": hashlib.sha256(capture.read_bytes()).hexdigest()},
        }), encoding="utf-8")
        success = self.scoped("attest", "success", "evidence/success.json").split()[-1]
        self.accept_save("Trial observer", fails=True)
        self.accept_save("Worker", fails=True)
        self.accept_save("Ticket reviewer")
        self.assertEqual(self.states()["reject"], "ready")
        self.assertEqual(json.loads(self.scoped("dispatch", "--implementer", "Worker"))["ticket"]["id"], "reject")
        capture2, second_run = self.check("boundary")
        downstream = "Readback: current draft preserved and registry absent."
        self.assertIn(downstream, capture2.read_text(encoding="utf-8"))

        def descriptor(path):
            return dict(path=path, sha256=hashlib.sha256((self.journey / path).read_bytes()).hexdigest())

        (evidence / "boundary.json").write_text(json.dumps(dict(
            run=second_run, observer="Trial observer", entry="Setup Lens approve outdated",
            outcome=STALE, downstream=downstream, capture=descriptor("evidence/boundary.txt"))), encoding="utf-8")
        rejected = self.scoped("attest", "boundary", "evidence/boundary.json").split()[-1]
        review = dict(reviewer="Integrated reviewer", accepted=True,
                      checks={"success": dict(observation=success, finding=observed),
                              "boundary": dict(observation=rejected, finding=downstream)},
                      disposition="Both cases passed against the same implementation.",
                      alignment="The two approved steps and stale protection match.",
                      prototype=descriptor("prototype.md"),
                      recording=dict(descriptor("evidence/journey.txt"), kind="transcript", run=run,
                                     review="The approved empty registry reopens."))
        (evidence / "review.json").write_text(json.dumps(review), encoding="utf-8")
        self.scoped("dispatch", fails=True)
        self.scoped("finish", "evidence/review.json", fails=True)
        (evidence / "combined").mkdir()
        self.check("success", fails=True, integrated=True)
        self.scoped("accept-ticket", "reject", "--by", "Ticket reviewer", "--result", downstream)
        self.assertIn("--integrated", self.scoped("finish", "evidence/review.json", fails=True))
        self.scoped("complete", fails=True)
        for case, initial in (("success", run), ("boundary", second_run)):
            _, combined_run = self.check(case, integrated=True)
            self.assertNotEqual(initial, combined_run)
            observation = json.loads((evidence / f"{case}.json").read_bytes())
            observation.update(run=combined_run, capture=descriptor(f"evidence/combined/{case}.txt"))
            manifest = f"evidence/combined/{case}.json"
            (self.journey / manifest).write_text(json.dumps(observation), encoding="utf-8")
            sha = self.scoped("attest", "--integrated", case, manifest).split()[-1]
            review["checks"][case]["observation"] = sha
            if case == "success":
                review["recording"].update(descriptor("evidence/combined/journey.txt"), run=combined_run)
        self.scoped("finish", "evidence/review.json", fails=True)
        (evidence / "combined/review.json").write_text(json.dumps(review), encoding="utf-8")
        self.scoped("finish", "evidence/combined/review.json")
        self.assertIn("Verified journey", self.scoped("report"))
        self.assertIn("Lens verified delivery register verified-", self.scoped("complete"))
        stages = json.loads(self.scoped("stages"))
        self.assertEqual(stages["local"], self.scoped("complete"))
        self.assertEqual(stages["pullRequest"], "unchecked")
        self.assertEqual(stages["deployment"], "unconfirmed")
        self.assertEqual(stages["production"], "unconfirmed")
        self.assertEqual(self.states(), {"save": "verified", "reject": "verified"})
        final, = (self.journey / "verification").glob("verified-*.json")
        accepted = json.loads(final.read_bytes())["tickets"]
        self.assertEqual(accepted["reject"]["observations"], {"boundary": rejected})
        self.assertEqual(accepted["save"]["observations"], {"success": success})

        original = capture.read_bytes()
        capture.write_bytes(original + b"Changed after ticket review.\n")
        self.scoped("complete", fails=True)
        self.assertEqual(self.states()["reject"], "blocked")
        self.scoped("report", fails=True)
        capture.write_bytes(original)
        self.assertEqual(self.states()["reject"], "verified")
        _, new_run = self.check("success")
        self.assertNotEqual(new_run, run)
        self.assertEqual(self.states()["reject"], "blocked")

        original_ticket = updated.read_bytes()
        updated.write_bytes(original_ticket + b"Changed after approval.\n")
        self.scoped("handoff", fails=True)
        updated.write_bytes(original_ticket)
        self.scoped("handoff")

    def test_configured_tracker_link_is_read_back_by_handoff(self):
        settings = {"version": 1, "defaults": {
            "tracker": {"kind": "github", "destination": "example/lens"},
            "pstack": {"models": {"feature": "gpt-6.2-sol"}, "effort": "session"},
        }}
        proposal = json.loads(self.cli("setup_lens.py", "workflow-propose", "-", stdin=json.dumps(settings)))
        self.cli("setup_lens.py", "workflow-approve", proposal["revision"])
        saved = json.loads(self.cli("setup_lens.py", "workflow-verify"))
        self.assertEqual(saved["settings"]["defaults"], settings["defaults"])

        self.prepare()
        self.scoped("tickets")
        spec, = (self.journey / "delivery").glob("*/spec.md")
        ticket, = spec.parent.glob("tickets/*.md")
        content = ticket.read_text(encoding="utf-8")
        for case in CASES.values():
            self.assertIn(case["then"], content)
        original_brief = self.handoff()
        self.assertIn("example/lens", original_brief)
        self.assertIn("gpt-6.2-sol", original_brief)
        self.assertIn(f"tickets/{ticket.name}", original_brief)
        reference = "https://github.com/example/lens/issues/123"
        preview = json.loads(self.scoped("tracker"))
        self.assertEqual(preview["tracker"], settings["defaults"]["tracker"])
        for private in ("gpt-6.2-sol", "unshared-brainstorm-marker", "unrelated-decision-marker", ".lens/"):
            self.assertNotIn(private, json.dumps(preview))
        self.assertIsNone(preview["tickets"][0]["ref"])
        self.scoped("link-ticket", ticket.stem, "--ref", "another/project#123", fails=True)
        self.scoped("link-ticket", ticket.stem, "--ref", "example/lens#123")
        self.scoped("link-ticket", ticket.stem, "--ref", reference)
        updated = json.loads(self.scoped("tracker"))
        self.assertEqual(updated["tickets"][0]["key"], preview["tickets"][0]["key"])
        self.assertEqual(updated["tickets"][0]["ref"], reference)
        dispatched = json.loads(self.scoped("dispatch"))
        self.assertEqual(dispatched["settings"]["pstack"], settings["defaults"]["pstack"])
        self.assertEqual(dispatched["ticket"]["ref"], reference)
        row, = json.loads(self.scoped("board"))["tickets"]
        self.assertEqual(row["ref"], reference)
        self.scoped("handoff")
        self.assertIn(reference, (self.journey / "brief.md").read_text(encoding="utf-8"))
        before = (self.journey / "brief.md").read_bytes()
        self.write_work(self.definitions())
        self.scoped("tickets")
        self.review()
        self.scoped("link-ticket", "save", "--ref", reference)
        self.assertEqual(json.loads(self.scoped("tracker"))["tickets"][0]["ref"], reference)
        self.assertEqual((self.journey / "brief.md").read_bytes(), before)
        self.scoped("dispatch", fails=True)
        self.approve("development")
        self.scoped("handoff")
        self.assertEqual(json.loads(self.scoped("dispatch"))["ticket"]["ref"], reference)
        settings["defaults"]["tracker"]["destination"] = "another/project"
        (self.home / "lens-workflow.json").write_text(json.dumps(settings), encoding="utf-8")
        self.scoped("dispatch", fails=True)
        self.scoped("tracker", fails=True)

    def test_reviewed_tracking_isolated_by_project_before_build_approval(self):
        root = self.home
        parents = set()
        for project in ("first", "second"):
            with self.subTest(project=project):
                self.home = root / project
                self.home.mkdir()
                subprocess.run(["git", "init", "-q"], cwd=self.home, env=self.env, check=True)
                self.topic = self.home / ".lens/delivery"
                self.journey = self.topic / "journeys/register"
                tracker = {"kind": "linear", "destination": "orchard/ENG"}
                (self.home / "lens-workflow.json").write_text(
                    json.dumps({"version": 1, "defaults": {"tracker": tracker}}), encoding="utf-8")
                self.prepare()
                self.assertEqual(json.loads(self.flow("workflow"))["tracker"], tracker)
                self.scoped("tickets")
                self.scoped("tracker", fails=True)
                self.scoped("link-ticket", "t1", "--ref", "ENG-3", fails=True)
                self.review()
                packet = json.loads(self.scoped("tracker"))
                self.assertNotIn(self.home.as_posix(), str(packet))
                self.assertNotIn(packet["parent"], parents)
                parents.add(packet["parent"])
                self.scoped("link-ticket", "t1", "--ref", "ENG-3")
                self.assertEqual(json.loads(self.scoped("tracker"))["tickets"][0]["ref"], "ENG-3")
                self.scoped("dispatch", fails=True)
                self.scoped("handoff", fails=True)
                self.assertFalse((self.journey / "brief.md").exists())
                self.approve("development")
                self.scoped("handoff")
                self.assertEqual(json.loads(self.scoped("tracker"))["parent"], packet["parent"])
                self.assertEqual(json.loads(self.scoped("dispatch"))["ticket"]["ref"], "ENG-3")

    def test_issue_references_stay_within_one_queue_and_cannot_alias_a_sibling(self):
        self.prepare()
        self.write_work(self.definitions())
        for kind, destination, valid, duplicate, wrong in (
            ("github", "example/lens", "example/lens#12", "https://github.com/example/lens/issues/12",
             "example/other#11"),
            ("linear", "ENG", "ENG-1", "ENG-1", "https://unrelated.example/OTHER-1"),
            ("linear", "org/ENG", "https://linear.app/org/issue/ENG-3/title", "ENG-3", "OTHER-1"),
            ("custom", "Queue", "Queue#ITEM-1", "Queue#ITEM-1", "https://unrelated.example/ITEM-2"),
        ):
            with self.subTest(kind=kind, destination=destination):
                route = {"kind": kind, "destination": destination}
                (self.home / "lens-workflow.json").write_text(
                    json.dumps({"version": 1, "defaults": {"tracker": route}}), encoding="utf-8")
                self.handoff()
                self.scoped("link-ticket", "save", "--ref", valid)
                self.scoped("link-ticket", "reject", "--ref", duplicate, fails=True)
                self.scoped("link-ticket", "reject", "--ref", wrong, fails=True)
                self.assertIsNone(json.loads(self.scoped("board"))["tickets"][1]["ref"])


if __name__ == "__main__":
    unittest.main()
