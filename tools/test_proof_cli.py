"""Drive guided verification through flow.py with disposable Home Repos."""

import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import time

import yaml


SCRIPTS = Path(__file__).resolve().parents[1] / ".agents/skills/lens-flow/scripts"

# Keep the command and actual downstream readback together in the capture.
TRIAL = """
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

setup, case, capture, expected_error = sys.argv[1:]
capture = Path(capture)
lines = ["LENS_PROOF_RUN=" + os.environ["LENS_PROOF_RUN"]]

with tempfile.TemporaryDirectory(dir=".") as temporary:
    home = Path(temporary).resolve()
    subprocess.run(["git", "init", "-q", str(home)], check=True)
    registry = home / "lens-repositories.json"

    def call(*args, status=0):
        result = subprocess.run([sys.executable, "-B", setup, *args], cwd=home,
                                capture_output=True, encoding="utf-8")
        lines.extend(["setup_lens.py " + " ".join(args), result.stdout, result.stderr])
        assert result.returncode == status, result
        return json.loads(result.stdout) if status == 0 else result.stderr.strip()

    draft = call("empty")
    assert draft["selection"] == {} and draft["status"] == "pending"
    if case == "success":
        assert call("approve", draft["revision"])["status"] == "saved"
        assert call("verify")["status"] == "saved"
        reopened = json.loads(registry.read_bytes())
        assert reopened["repositories"] == [] and reopened["products"] == {}, reopened
        readback = "Reopened registry: zero repositories and products."
        capture.with_name("journey.txt").write_text(
            "\\n".join([*lines, readback]), encoding="utf-8"
        )
        observation = [lines[0], "setup_lens.py verify", readback]
    else:
        error = call("approve", "outdated", status=1)
        assert error == expected_error, error
        assert call("show") == draft and not registry.exists()
        observation = [lines[0], "setup_lens.py approve outdated", error,
                       "Readback: current draft preserved and registry absent."]

capture.write_text("\\n".join(observation), encoding="utf-8")
print("Assertions passed for " + case)
"""

STALE = "Setup Lens: Stale approval or edit. Show the current draft."
CASES = {
    "success": dict(given="An empty Home Repo draft",
                    when="The current draft revision is approved",
                    then="The empty registry is saved",
                    observe="Reopen the registry and confirm zero products and repositories"),
    "boundary": dict(given="An empty Home Repo draft",
                     when="An outdated revision is submitted",
                     then="Approval is rejected and the current draft remains pending",
                     observe="Check the exact rejection and reopen the preserved draft"),
}


class ProofCLITest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.home = Path(temporary.name).resolve()
        self.topic = self.home / ".lens/delivery"
        self.journey = self.topic / "journeys/register"
        self.env = dict(os.environ, GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1")
        self.command("git", "init", "-q")

    def command(self, *args, status=0):
        result = subprocess.run(args, cwd=self.home, env=self.env, encoding="utf-8",
                                capture_output=True, timeout=30)
        self.assertEqual(result.returncode, status, result)
        return result

    def cli(self, script, *args, status=0):
        return self.command(sys.executable, "-B", SCRIPTS / script, *args, status=status)

    def flow(self, *args, status=0):
        return self.cli("flow.py", *args, status=status)

    def scoped(self, action, *args, status=0):
        return self.flow(action, "delivery", "--journey", "register", *args, status=status)

    def test_overlapping_check_cannot_replace_newer_failure(self):
        self.prepare_journey()
        script = ("import pathlib,time\n"
                  "pathlib.Path('running').touch()\n"
                  "for _ in range(300):\n"
                  " if pathlib.Path('release').exists(): break\n"
                  " time.sleep(.05)\n")
        with subprocess.Popen([sys.executable, "-B", SCRIPTS / "flow.py", "check", "delivery",
                               "--journey", "register", "success", "--", sys.executable, "-c", script],
                              cwd=self.home, env=self.env, stdout=subprocess.PIPE, stderr=subprocess.PIPE) as proc:
            try:
                for _ in range(100):
                    if (self.home / "running").exists():
                        break
                    time.sleep(.05)
                self.assertTrue((self.home / "running").exists())
                first = json.loads((self.journey / "success.json").read_bytes())["run"]
                self.scoped("check", "success", "--", sys.executable, "-c", "exit(7)", status=7)
            finally:
                (self.home / "release").touch()
                streams = proc.communicate(timeout=25)
        self.assertEqual(proc.returncode, 0, streams)
        self.assertEqual(json.loads((self.journey / "success.json").read_bytes())["exit"], 7)
        self.assertEqual(json.loads((self.journey / f"attempts/success/{first}.json").read_bytes())["exit"], 0)

    def prepare_journey(self):
        self.flow("start", "delivery", "--topic", "Setup", "--goal", "Register an empty Home Repo")
        self.flow("note", "delivery", "user", "idea", "Let users approve an empty draft.")
        self.flow("plan", "delivery", "wayfinder", "--guided", "--outcome", "Save the approved draft",
                  "--question", "Can the draft be empty?")
        plan_file = self.topic / "plan.yaml"
        plan = yaml.safe_load(plan_file.read_bytes())
        plan["decisions"]["d1"].update(answer="Yes", reason="A Home Repo can start without products.")
        plan["examples"] = CASES
        plan_file.write_text(yaml.safe_dump(plan, sort_keys=False), encoding="utf-8")
        self.flow("journey", "delivery", "register", "--decision", "d1", "--outcome", "Register the approved draft", "--recording", "transcript",
                  "--exception", "The CLI journey has no visual controls.")
        scenarios = ["Feature: Approving an empty Home Repo"]
        for case, example in CASES.items():
            scenarios.append(f"  Scenario: {case}")
            scenarios.extend(f"    {key.title()} {example[key]}" for key in ("given", "when", "then"))
        for path, content in {
            "approach.md": "Try the CLI in a disposable directory.",
            "prototype.md": "1. Draft an empty selection.\n2. Approve the displayed revision.\n",
            "logic.mmd": "flowchart TD\nDraft --> Approval\nApproval --> Registry\n",
            "scenarios.feature": "\n".join(scenarios),
            "architecture.md": "Persist and reopen the local registry.",
        }.items():
            (self.journey / path).write_text(content, encoding="utf-8")
        for stage in ("approach", "journey", "architecture", "development"):
            if stage == "development":
                self.scoped("review", "--accepted", "--by", "Design reviewer", "--result", "Both scenarios match the draft.")
            revision = self.flow("present", "delivery", "register", stage).stdout.strip()
            self.flow("approve", "delivery", "register", stage, revision, "--by", "Trial user",
                      "--reason", "This stage matches the agreed CLI workflow.")
        self.scoped("handoff")
        self.scoped("dispatch", "--implementer", "PStack worker")

    def descriptor(self, name):
        return {"path": name, "sha256": hashlib.sha256((self.journey / name).read_bytes()).hexdigest()}

    def manifest(self, name, data):
        path = f"evidence/{name}.json"
        (self.journey / path).write_text(json.dumps(data), encoding="utf-8")
        return path

    def check(self, case, expected_error=STALE, status=0):
        path = f"evidence/{case}.txt"
        self.scoped("check", "--source", "trial.py", case, "--", sys.executable, "-B", "trial.py",
                    str(SCRIPTS / "setup_lens.py"), case, str(self.journey / path), expected_error,
                    status=status)
        receipt = json.loads((self.journey / f"{case}.json").read_bytes())
        self.assertEqual(receipt["exit"], status)
        self.assertEqual(receipt["case"], case)
        return receipt

    def test_current_guided_proof_requires_observation_review_and_unchanged_approval(self):
        draft = json.loads(self.cli("setup_lens.py", "empty").stdout)
        self.cli("setup_lens.py", "approve", draft["revision"])
        wiki = self.home / "wiki/README.md"
        original_wiki = wiki.read_bytes()
        self.prepare_journey()
        (self.journey / "evidence").mkdir()
        (self.home / "trial.py").write_text(TRIAL, encoding="utf-8")

        self.assertIn("No receipt for success", self.scoped("report", status=1).stderr)
        failure = self.check("boundary", "An incorrect expected error", status=1)
        self.assertIn(STALE, failure["output"])
        failed_report = self.scoped("attest", "boundary", self.manifest("failed", {}), status=1)
        self.assertIn("boundary needs a current successful command receipt", failed_report.stderr)
        success = self.check("success")
        missing = self.scoped("report", status=1).stderr
        self.assertIn("attest", missing)
        self.assertIn("success", missing)
        self.assertNotIn(str(self.journey), missing)
        boundary = self.check("boundary")
        archived = self.journey / "attempts/boundary" / f"{failure['run']}.json"
        self.assertEqual(json.loads(archived.read_bytes()), failure)

        observations = {}
        for case, receipt, downstream in (
            ("success", success, "Reopened registry: zero repositories and products."),
            ("boundary", boundary, "Readback: current draft preserved and registry absent."),
        ):
            capture = f"evidence/{case}.txt"
            self.assertIn(downstream, (self.journey / capture).read_text("utf-8"))
            data = dict(run=receipt["run"], observer="Trial observer", entry="Setup Lens approve",
                        outcome=STALE if case == "boundary" else CASES[case]["then"], downstream=downstream,
                        capture=self.descriptor(capture))
            manifest = self.manifest(case, data)
            if case == "success":
                swapped = self.scoped("attest", "boundary", manifest, status=1)
                self.assertIn("Observation belongs to another check run", swapped.stderr)
            digest = self.scoped("attest", case, manifest).stdout.strip().rsplit(" ", 1)[-1]
            observations[case] = dict(observation=digest, finding=downstream)

        review = dict(reviewer="Proof reviewer", checks=observations, accepted=True,
                      disposition="The cases support the approved behavior.",
                      alignment="Draft and approve match the two approved steps.",
                      prototype=self.descriptor("prototype.md"),
                      recording=dict(self.descriptor("evidence/journey.txt"), kind="transcript",
                                     run=success["run"], review="The reopened empty registry is visible."))
        review_manifest = self.manifest("review", review)
        wiki.unlink()
        for action in ("report", "complete"):
            blocked = self.scoped(action, status=1)
            self.assertIn("independent review", blocked.stderr)
            self.assertIn("finish", blocked.stderr)
            self.assertNotIn(str(self.journey), blocked.stderr)
            self.assertNotIn("Lens verified", blocked.stdout)
        self.assertFalse(list((self.journey / "verification").glob("verified-*")))
        self.assertFalse(wiki.exists())
        self.scoped("finish", review_manifest)
        board = json.loads(self.scoped("board").stdout)
        self.assertTrue(board["verified"])
        self.assertEqual([t["state"] for t in board["tickets"]], ["verified"])
        self.assertEqual(wiki.read_bytes(), original_wiki)

        report = self.scoped("report").stdout
        report_file, = (self.journey / "verification").glob("verified-*.md")
        self.assertTrue(report.startswith(report_file.read_text("utf-8")))
        self.assertEqual(self.scoped("complete").stdout.strip(), f"Lens verified delivery register {report_file.name}")
        for expected in ("# Verified journey", CASES["success"]["then"], STALE,
                         success["run"], boundary["run"], "Proof reviewer", "[Approved prototype]"):
            self.assertIn(expected, report)

        capture = self.journey / "evidence/boundary.txt"
        original_capture = capture.read_bytes()
        capture.write_bytes(original_capture + b"Revised after verification.\n")
        self.assertIn("Evidence bytes changed", self.scoped("report", status=1).stderr)
        self.scoped("complete", status=1)
        self.assertFalse(json.loads(self.scoped("board").stdout)["verified"])
        capture.write_bytes(original_capture)

        with (self.journey / "prototype.md").open("a", encoding="utf-8") as prototype:
            prototype.write("3. Confirm the registry again.\n")
        self.assertIn("stale journey approval", self.scoped("report", status=1).stderr)
        self.assertTrue(report_file.exists())


if __name__ == "__main__":
    unittest.main()
