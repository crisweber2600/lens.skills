"""Drive a Home Repo from setup and topic pickup through simulated releases."""

import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

import yaml


SKILLS = Path(__file__).resolve().parents[1] / ".agents" / "skills"


class Lifecycle(unittest.TestCase):
    def setUp(self):
        workspace = tempfile.TemporaryDirectory(prefix="lens-lifecycle-")
        self.addCleanup(workspace.cleanup)
        self.root = Path(workspace.name).resolve()
        self.home = self.root / "home"
        self.projects = self.root / "projects"
        self.repo = self.projects / "service"
        self.projects.mkdir()
        self.env = dict(os.environ, GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1",
                        GIT_ALLOW_PROTOCOL="file")
        self.git(self.root, "init", "-q", "-b", "main", "home")
        self.git(self.projects, "init", "-q", "-b", "main", "service")
        installed = self.home / ".agents" / "skills"
        for skill in ("lens-flow", "setup-lens", "lens-refresh"):
            shutil.copytree(SKILLS / skill, installed / skill, ignore=shutil.ignore_patterns("__pycache__"))
        self.scripts = installed / "lens-flow" / "scripts"
        self.evidence_file = self.home / "lens-evidence.json"
        self.wiki = self.home / "wiki"

    def git(self, cwd, *args):
        return subprocess.check_output(
            ["git", "-c", "user.name=Lens Trial", "-c", "user.email=lens@example.invalid", *args],
            cwd=cwd, env=self.env, encoding="utf-8",
        ).strip()

    def cli(self, script, *args, status=0):
        result = subprocess.run(
            [sys.executable, "-B", self.scripts / f"{script}.py", *args],
            cwd=self.home, env=self.env, capture_output=True, encoding="utf-8", check=False,
        )
        self.assertEqual(result.returncode, status, result)
        return result

    def json_cli(self, script, *args, status=0):
        return json.loads(self.cli(script, *args, status=status).stdout)

    def commit(self, message, files):
        for name, body in files.items():
            path = self.repo / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(body, encoding="utf-8")
        self.git(self.repo, "add", ".")
        self.git(self.repo, "commit", "-qm", message)
        return self.git(self.repo, "rev-parse", "HEAD")

    def setup_home(self, *products):
        mapping = self.home / "lens-repositories.json"
        draft = self.json_cli("setup_lens", "scan", str(self.projects))
        selected = self.json_cli("setup_lens", "select", draft["revision"],
                                 json.dumps({"service": list(products)}))
        self.assertFalse(mapping.exists())
        self.json_cli("setup_lens", "approve", selected["revision"])
        data = json.loads(mapping.read_bytes())
        self.products = {name: key for key, name in data["products"].items()}
        self.assertEqual(set(self.products), set(products))
        repo, = data["repositories"]
        self.assertEqual(repo["name"], "service")
        self.assertCountEqual(repo["products"], self.products.values())
        self.repository = repo["id"]
        self.technical = self.wiki / "repositories" / f"{self.repository}.md"
        self.assertIn(self.git(self.repo, "rev-parse", "main"), self.technical.read_text("utf-8"))
        for product in products:
            self.assertIn(f"../repositories/{self.repository}.md", self.page(product))
        return selected["revision"]

    def scoped(self, product="Alpha", feature="marker", **fields):
        return dict(product=self.products[product], repository=self.repository, feature=feature,
                    source="Trial readback", **fields)

    def event(self, revision, sequence, **overrides):
        fields = dict(revision=revision, sequence=sequence, environment="production",
                      action="release", confirmed=True)
        return self.scoped(**(fields | overrides))

    def verification(self, revision):
        source = self.git(self.repo, "show", f"{revision}:src/main.py")
        readback = subprocess.check_output([sys.executable, "-B", "-c", source], cwd=self.repo,
                                           env=self.env, encoding="utf-8").strip()
        return self.scoped(revision=revision, behavior=readback, paths=["src/main.py"])

    def save_evidence(self, **fields):
        self.evidence_file.write_text(json.dumps(dict(version=1, **fields)), encoding="utf-8")

    def page(self, product="Alpha"):
        return (self.wiki / "products" / f"{self.products[product]}.md").read_text("utf-8")

    def start(self, topic, product, goal):
        return self.cli("flow", "start", topic, "--product", product, "--topic", topic, "--goal", goal)

    def status(self, topic, product, *, status=0):
        return self.cli("flow", "status", topic, "--product", product, status=status)

    def events(self):
        return json.loads((self.wiki / "releases.json").read_bytes())["events"]

    def milestone(self, message):
        print(message, flush=True)

    def test_success(self):
        initial = self.commit("Before markers", {"src/main.py": "print('No marker')\n"})
        selection = self.setup_home("Alpha", "Beta")
        self.milestone(f"Setup approved {selection}. Reopened one shared repo and two product pages at {initial}.")
        ambiguous = self.cli("flow", "start", "ambiguous", "--topic", "Marker", "--goal", "Save", status=1)
        self.assertIn("--product", ambiguous.stderr)
        self.assertFalse((self.home / ".lens/ambiguous").exists())

        self.git(self.repo, "checkout", "-qb", "marker")
        branch = self.commit("Save a marker", {"src/main.py": "print('Saved marker')\n"})
        self.save_evidence(verification=[self.verification(branch)],
                           plans=[self.scoped(description="Marker plan")],
                           pull_requests=[self.scoped(description="Save a marker", state="open")])
        self.assertNotIn("Open pull requests", self.page())
        self.start("marker", "Alpha", "Keep my place in a transcript")
        self.assertIn("Open pull requests", self.page())
        self.assertIn("Current implementation unknown", self.page())
        self.assertNotIn("**Live**", self.page())
        technical = self.technical.read_text("utf-8")
        self.assertIn("refs/heads/marker", technical)
        self.assertIn(branch, technical)
        self.milestone(f"Topic start refreshed marker branch {branch} as work in progress. Main is {initial}.")

        self.cli("flow", "note", "marker", "user", "idea", "Save a single marker in the transcript.")
        self.cli("flow", "plan", "marker", "wayfinder", "--outcome", "Save a marker",
                 "--question", "Where should the marker go?")
        folder = self.home / ".lens" / "marker"
        plan = folder / "plan.yaml"
        before = plan.read_bytes()
        self.assertEqual("wayfinder", yaml.safe_load(before)["route"])
        binding = json.loads((folder / "product.json").read_bytes())
        self.assertEqual(self.products["Alpha"], binding["product"])
        watch = f"repo:{self.repository}:src/main.py"
        inputs = {"line": 7}
        checkpoint = self.cli("flow", "checkpoint", "marker", "--step", "Save marker",
                              "--version", branch, "--next", "Verify saved line", "--watch", watch,
                              "--inputs", json.dumps(inputs)).stdout.strip()
        restored = self.json_cli("flow", "restore", "marker")
        self.assertEqual(checkpoint, restored["revision"])
        self.assertEqual(inputs, restored["inputs"])
        self.assertEqual([], restored["changed"])
        self.assertEqual(hashlib.sha256((self.repo / "src/main.py").read_bytes()).hexdigest(),
                         restored["sources"][watch])
        resumed = self.status("marker", "Alpha").stdout
        self.assertIn("Resume Save marker", resumed)
        self.assertIn("Verify saved line", resumed)
        self.assertIn("Where should the marker go?", resumed)
        self.milestone(f"Resumed Alpha's Wayfinder map at checkpoint {checkpoint} with line 7 and its open decision.")

        self.git(self.repo, "checkout", "-q", "main")
        self.git(self.repo, "merge", "--no-ff", "-qm", "Merge marker", "marker")
        merged = self.git(self.repo, "rev-parse", "main")
        self.assertIn(branch, self.git(self.repo, "show", "-s", "--format=%P", merged).split())
        merged_verification = self.verification(merged)
        self.assertEqual("Saved marker", merged_verification["behavior"])
        self.save_evidence(verification=[merged_verification],
                           pull_requests=[self.scoped(description="Save a marker", state="merged")])
        self.status("marker", "Alpha")
        self.assertEqual(before, plan.read_bytes())
        self.assertIn(f"**Implemented** on local main at ` {merged} `", self.page())
        self.assertIn("Saved marker", self.page())
        self.assertIn("**Awaiting release.**", self.page())
        self.assertNotIn("Open pull requests", self.page())
        self.milestone(f"Topic resume refreshed merge {merged}. Reopened wiki shows Saved marker and Awaiting release.")

        release = self.event(merged, 1)
        self.save_evidence(verification=[merged_verification], deployments=[release])
        self.json_cli("refresh", "--json", "--product", "Alpha")
        self.assertIn(f"**Live** at last confirmed production revision ` {merged} `", self.page())
        self.assertEqual([release], self.events())
        self.milestone(f"On-demand refresh confirmed Alpha production release {merged} in the page and ledger.")

        newer = self.commit("Move the marker", {"src/main.py": "print('Moved marker')\n"})
        verified = [merged_verification, self.verification(newer)]
        self.save_evidence(verification=verified, deployments=[release])
        resumed = self.status("marker", "Alpha").stdout
        self.assertIn(f"Changed {watch}", resumed)
        self.assertIn("saved version or try the current one", resumed)
        changed = self.json_cli("flow", "restore", "marker", "--revision", checkpoint)
        self.assertEqual([watch], changed["changed"])
        self.assertEqual(inputs, changed["inputs"])
        self.assertEqual(branch, changed["version"])
        self.assertIn(f"**Implemented** on local main at ` {newer} `", self.page())
        self.assertIn("Moved marker", self.page())
        self.assertIn(f"production revision ` {merged} `", self.page())
        self.assertEqual([release], self.events())
        self.milestone(f"New main {newer} shows Moved marker. Alpha production still reads back {merged}.")

        wrong = self.event(merged, 2, action="rollback", restored_revision=initial, product="Beta")
        other = self.event(merged, 2, action="rollback", restored_revision=initial, feature="export")
        tentative = self.event(merged, 2, action="rollback", restored_revision=initial, confirmed=False)
        self.save_evidence(verification=verified, deployments=[release, wrong, other, tentative])
        self.json_cli("refresh", "--json")
        marker = self.page().split("### marker", 1)[1]
        self.assertIn("**Live**", marker)
        self.assertNotIn("**Rolled back**", self.page())
        self.assertEqual([release], self.events())

        rollback = self.event(merged, 2, action="rollback", restored_revision=initial)
        self.save_evidence(verification=verified, deployments=[release, rollback])
        self.json_cli("refresh", "--json", "--product", "Alpha")
        self.assertIn(f"**Rolled back** from production revision ` {merged} `", self.page())
        self.assertIn(f"Production restored ` {initial} `", self.page())
        self.assertIn(f"**Implemented** on local main at ` {newer} `", self.page())
        self.assertEqual([rollback], self.events())
        self.assertNotIn("**Rolled back**", self.page("Beta"))
        self.assertEqual(before, plan.read_bytes())
        self.milestone(f"Confirmed Alpha marker rollback from {merged} to {initial}. Main remains {newer}.")

    def test_boundary(self):
        initial = self.commit("Initial service", {
            "src/main.py": "print('Saved marker')\n",
            "AGENTS.md": "Source convention to review for sharing\n",
        })
        self.setup_home("Alpha", "Beta")
        alpha = "marker"
        beta = "unrelated"
        private = "UNRELATED PRIVATE CONVERSATION"
        self.start(alpha, "Alpha", "Keep my place")
        self.start(beta, "Beta", private)
        alpha_folder = self.home / ".lens" / alpha
        beta_folder = self.home / ".lens" / beta
        original_beta = {path.name: path.read_bytes() for path in beta_folder.iterdir() if path.is_file()}
        verified = [self.verification(initial)]
        rule = self.scoped(intent="Restore a marker on return", approved=True)
        discrepancy = "Marker restore is absent."
        self.save_evidence(
            verification=verified, rules=[rule],
            usage=[self.scoped(description="Alpha observed one saved marker")],
            pull_requests=[self.scoped(description="Closed marker PR", state="closed")],
            discrepancies=[self.scoped(revision=initial, description=discrepancy,
                                       recommendation="Review the accepted restore behavior.")],
            deployments=[self.event(initial, 1, environment="staging"),
                         self.event(initial, 1, product="Beta"),
                         self.event(initial, 2, confirmed=False)],
        )
        original_inputs = {
            path: path.read_bytes() for path in
            (self.evidence_file, self.repo / "AGENTS.md", self.home / "lens-repositories.json",
             alpha_folder / "ideas.md")
        }
        first = self.json_cli("refresh", "--json", "--unattended")
        self.assertTrue(first["changed"])
        self.assertEqual([], first["warnings"])
        self.assertEqual([], first["findings"])
        files = sorted(path for path in self.wiki.rglob("*") if path.is_file())
        pending_file = self.home / ".lens" / ".refresh" / "pending.json"
        files.append(pending_file)
        before = {path: hashlib.sha256(path.read_bytes()).hexdigest() for path in files}
        result = self.cli("refresh", "--unattended")
        self.assertEqual(("", ""), (result.stdout, result.stderr))
        self.assertEqual(before, {path: hashlib.sha256(path.read_bytes()).hexdigest() for path in files})
        pending = json.loads(pending_file.read_bytes())[self.products["Alpha"]]
        self.assertEqual({"discrepancy", "migration"}, {finding["kind"] for finding in pending})
        self.assertEqual(len(pending), len({finding["message"] for finding in pending}))
        self.assertFalse((self.wiki / "releases.json").exists())
        self.assertIn("Production status unknown", self.page())
        self.assertIn("Alpha observed one saved marker", self.page())
        self.assertIn("Restore a marker on return", self.page())
        self.assertIn("Closed marker PR", self.page())
        self.assertNotIn("Open pull requests", self.page())
        self.assertNotIn("Alpha observed one saved marker", self.page("Beta"))
        self.assertNotIn("Restore a marker on return", self.page("Beta"))
        for product in ("Alpha", "Beta"):
            self.assertNotIn("**Live**", self.page(product))
        for path in files:
            self.assertNotIn(private.encode(), path.read_bytes())
            self.assertNotIn(b"Source convention to review", path.read_bytes())
        guidance = (self.home / "AGENTS.md").read_text(encoding="utf-8")
        self.assertIn(".agents/skills/lens-flow/SKILL.md", guidance)
        self.assertNotIn("Source convention to review", guidance)
        self.assertEqual("", self.git(self.repo, "status", "--short"))
        self.assertEqual("", self.git(self.home, "ls-files", "--", ".lens"))

        alpha_status = self.status(alpha, "Alpha")
        self.assertIn(discrepancy, alpha_status.stderr)
        self.assertIn("Review the accepted restore behavior.", alpha_status.stderr)
        self.assertIn("until a migration is approved", alpha_status.stderr)
        self.assertNotIn(private, alpha_status.stdout + alpha_status.stderr)
        self.assertIn("different product", self.status(alpha, "Beta", status=1).stderr)
        foreign_watch = self.cli(
            "flow", "checkpoint", alpha, "--step", "Review marker", "--version", initial,
            "--next", "Check evidence", "--watch", f".lens/{beta}/ideas.md", status=1,
        )
        self.assertIn("Cannot watch a different Lens session", foreign_watch.stderr)
        self.assertFalse((alpha_folder / "checkpoint.json").exists())
        self.assertNotIn(discrepancy, self.status(beta, "Beta").stderr)
        self.assertEqual(original_beta, {path.name: path.read_bytes() for path in beta_folder.iterdir()
                                        if path.is_file()})
        for path, content in original_inputs.items():
            self.assertEqual(content, path.read_bytes())
        self.milestone("Two unattended passes kept the same hashes. Alpha pickup surfaced the discrepancy and migration review.")

        release = self.event(initial, 3)
        self.save_evidence(verification=verified, rules=[rule], deployments=[release])
        self.json_cli("refresh", "--json", "--product", "Alpha")
        self.assertEqual([release], self.events())
        ledger = (self.wiki / "releases.json").read_bytes()
        self.evidence_file.unlink()
        self.assertIn("Reviewed evidence is missing",
                      self.json_cli("refresh", "--json", "--product", "Alpha", status=2)["warnings"][0])
        self.assertEqual(ledger, (self.wiki / "releases.json").read_bytes())
        self.assertIn(f"**Live** at last confirmed production revision ` {initial} `", self.page())
        self.assertIn("missing, stale or conflicting production evidence", self.page())
        self.assertIn("Restore a marker on return", self.page())
        self.assertNotIn("**Rolled back**", self.page())
        self.milestone(f"Evidence loss preserved Alpha's last confirmed release {initial} and its approved intent.")


if __name__ == "__main__":
    unittest.main()
