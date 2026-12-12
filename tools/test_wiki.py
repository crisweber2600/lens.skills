"""Exercise wiki discovery and release readback with real disposable Git repositories."""

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


SCRIPTS = Path(__file__).resolve().parents[1] / ".agents/skills/lens-flow/scripts"


class WikiTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.home = self.root / "home"
        self.repo = self.root / "service"
        self.env = dict(os.environ, GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1")
        self.git(self.root, "init", "-q", "-b", "main", "home")
        self.git(self.root, "init", "-q", "-b", "main", "service")
        self.evidence_path = self.home / "lens-evidence.json"

    def git(self, cwd, *args):
        return subprocess.check_output(
            ["git", "-c", "user.name=Test", "-c", "user.email=test@example.invalid", *args],
            cwd=cwd, env=self.env, text=True,
        ).strip()

    def cli(self, script, *args, status=0):
        result = subprocess.run(
            [sys.executable, "-B", SCRIPTS / script, *args], cwd=self.home, env=self.env,
            capture_output=True, encoding="utf-8", check=False,
        )
        self.assertEqual(result.returncode, status, result)
        return json.loads(result.stdout)

    def commit(self, message, files):
        for name, content in files.items():
            path = self.repo / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content, encoding="utf-8")
        self.git(self.repo, "add", ".")
        self.git(self.repo, "commit", "-qm", message)
        return self.git(self.repo, "rev-parse", "HEAD")

    def register(self, products):
        draft = self.cli("setup_lens.py", "scan", str(self.root))
        selected = self.cli("setup_lens.py", "select", draft["revision"], json.dumps({"service": products}))
        self.cli("setup_lens.py", "approve", selected["revision"])
        mapping = json.loads((self.home / "lens-repositories.json").read_bytes())
        self.products = {value: key for key, value in mapping["products"].items()}
        self.repository, = [row["id"] for row in mapping["repositories"]]
        self.technical = self.home / "wiki/repositories" / f"{self.repository}.md"

    def evidence(self, **data):
        self.evidence_path.write_text(json.dumps({"version": 1, **data}), encoding="utf-8")

    def refresh(self, *args, status=0):
        return self.cli("refresh.py", "--json", *args, status=status)

    def product_page(self, product="Alpha"):
        return self.home / "wiki/products" / f"{self.products[product]}.md"

    def scoped(self, product="Alpha", feature="billing", **row):
        return {
            "product": self.products[product], "repository": self.repository,
            "feature": feature, "source": "reviewed-record", **row,
        }

    def event(self, revision, sequence, **fields):
        return self.scoped(**{
            "revision": revision, "sequence": sequence, "environment": "production",
            "action": "release", "confirmed": True, **fields,
        })

    def test_empty_setup_refresh_is_idempotent(self):
        draft = self.cli("setup_lens.py", "empty")
        self.cli("setup_lens.py", "approve", draft["revision"])
        self.refresh()
        self.assertIn("No products are registered", (self.home / "wiki/README.md").read_text(encoding="utf-8"))
        self.assertEqual([], self.refresh()["changed"])

    def test_explicit_hidden_checkout_and_scanned_linked_worktree(self):
        hidden = self.root / ".hidden"
        self.git(self.root, "init", "-q", "-b", "main", hidden.name)
        self.git(hidden, "commit", "--allow-empty", "-qm", "Initial hidden revision")
        draft = self.cli("setup_lens.py", "sources", json.dumps({"paths": [str(hidden)]}))
        selected = self.cli("setup_lens.py", "select", draft["revision"],
                            json.dumps({str(hidden): ["Alpha"]}))
        self.cli("setup_lens.py", "approve", selected["revision"])

        revision = self.commit("initial", {"src/main.py": "print('initial')"})
        nested = self.root / "nested"
        nested.mkdir()
        self.git(self.repo, "worktree", "add", "-q", "--detach", str(nested / "review"))
        draft = self.cli("setup_lens.py", "scan", str(self.root))
        selected = self.cli("setup_lens.py", "select", draft["revision"],
                            json.dumps({"nested/review": ["Beta"]}))
        self.cli("setup_lens.py", "approve", selected["revision"])
        mapping = json.loads((self.home / "lens-repositories.json").read_bytes())
        self.refresh()
        pages = {row["name"]: (self.home / "wiki/repositories" / f"{row['id']}.md").read_text(encoding="utf-8")
                 for row in mapping["repositories"]}
        self.assertIn(self.git(hidden, "rev-parse", "HEAD"), pages[".hidden"])
        self.assertIn(revision, pages["review"])

    def test_divergent_main_live_revision_and_rollback_with_missing_evidence(self):
        start = self.commit("initial", {"src/main.py": "print('initial')", "AGENTS.md": "internal text"})
        self.register(["Alpha", "Beta"])
        self.git(self.repo, "checkout", "-qb", "billing")
        branch = self.commit("billing implementation", {"src/main.py": "print('billing')"})
        row = self.scoped(revision=branch, behavior="Bill purchases", paths=["src/main.py"])
        self.evidence(
            verification=[row], pull_requests=[self.scoped(description="Billing work", state="open")],
            plans=[self.scoped(description="Billing plan")],
        )
        page = self.product_page()
        summary = self.refresh("--product", "alpha")
        self.assertTrue(all(item["product"] == self.products["Alpha"] for item in summary["findings"]))
        self.assertIn("Current implementation unknown", page.read_text(encoding="utf-8"))
        self.assertIn("refs/heads/billing", self.technical.read_text(encoding="utf-8"))
        self.assertIn("Open pull requests", page.read_text(encoding="utf-8"))

        self.git(self.repo, "checkout", "-q", "main")
        self.git(self.repo, "merge", "--no-ff", "-qm", "merge billing", "billing")
        main = self.git(self.repo, "rev-parse", "HEAD")
        self.refresh("--product", "Alpha")
        self.assertIn("Current implementation unknown", page.read_text(encoding="utf-8"))

        verified = self.scoped(revision=main, behavior="Bill purchases", paths=["src/main.py"])
        staged = self.event(main, 1, environment="staging")
        unrelated = self.event(main, 1, product="Beta")
        self.evidence(
            verification=[verified], deployments=[staged, unrelated],
            usage=[self.scoped(description="Only Alpha uses billing")],
            pull_requests=[self.scoped(description="Closed billing PR", state="closed")],
            rules=[self.scoped(intent="Refunds are approved", approved=True)],
            discrepancies=[self.scoped(revision=main, description="Refund operation is absent.",
                                       recommendation="Review accepted refund behavior.")],
        )
        self.refresh()
        current = page.read_text(encoding="utf-8")
        self.assertIn("**Awaiting release.**", current)
        self.assertIn("**Implemented**", current)
        self.assertIn("Only Alpha uses billing", current)
        self.assertIn("Refunds are approved", current)
        self.assertIn("Discrepancy", current)
        self.assertNotIn("Open pull requests", current)
        self.assertIn("Closed billing PR", current)
        beta = self.product_page("Beta").read_bytes()
        self.assertNotIn(b"Only Alpha uses billing", beta)
        self.assertNotIn(b"**Live**", beta)
        self.assertEqual([], self.refresh()["changed"])

        unconfirmed = self.event(main, 2, confirmed=False)
        self.evidence(verification=[verified], deployments=[unconfirmed])
        self.refresh("--product", "Alpha")
        self.assertIn("Production status unknown", page.read_text(encoding="utf-8"))
        self.assertEqual(beta, self.product_page("Beta").read_bytes())

        released = self.event(main, 2)
        self.evidence(verification=[verified], deployments=[released])
        self.refresh("--product", "Alpha")
        live = page.read_text(encoding="utf-8")
        self.assertIn(f"**Live** at last confirmed production revision ` {main} `", live)
        newer = self.commit("add credits", {"src/main.py": "print('billing with credits')"})
        verified_again = self.scoped(revision=newer, behavior="Bill purchases with credits")
        self.evidence(verification=[verified, verified_again], deployments=[released])
        self.refresh("--product", "Alpha")
        live = page.read_text(encoding="utf-8")
        self.assertIn(f"production revision ` {main} `", live)
        self.assertIn(f"**Implemented** on local main at ` {newer} `", live)
        self.assertIn("has no current production confirmation", live)

        bad = self.event(newer, 3, action="rollback")
        self.evidence(verification=[verified, verified_again], deployments=[released, bad])
        self.refresh("--product", "Alpha")
        self.assertIn("**Live**", page.read_text(encoding="utf-8"))
        self.assertNotIn("**Rolled back**", page.read_text(encoding="utf-8"))

        rollback = self.event(main, 3, action="rollback", restored_revision=start)
        self.evidence(verification=[verified, verified_again], deployments=[released, rollback])
        self.refresh("--product", "Alpha")
        rolled_back = page.read_text(encoding="utf-8")
        self.assertIn("**Rolled back**", rolled_back)
        self.assertIn("**Implemented**", rolled_back)
        self.assertIn(f"Production restored ` {start} `", rolled_back)
        ledger = self.home / "wiki/releases.json"
        checkpoint = ledger.read_bytes()
        self.evidence_path.unlink()
        summary = self.refresh("--product", "Alpha", status=2)
        self.assertIn("**Rolled back**", page.read_text(encoding="utf-8"))
        self.assertIn("missing, stale or conflicting", page.read_text(encoding="utf-8"))
        self.assertEqual(checkpoint, ledger.read_bytes())
        self.assertTrue(any(item["kind"] == "discrepancy" for item in summary["findings"]))

    def test_checkout_and_manual_edits_are_protected(self):
        tracked = self.commit("initial", {
            "src/main.py": "print('initial')", ".lens/private/checkpoint.md": "PRIVATE PAYLOAD",
            "docs/architecture.md": "unreviewed content", ".agents/skills/example/SKILL.md": "candidate",
        })
        self.register(["Alpha"])
        before_main = self.git(self.repo, "rev-parse", "HEAD")
        dirty = self.repo / "src/local-only.py"
        dirty.write_text("dirty", encoding="utf-8")
        private = self.home / ".lens/foreign/checkpoint.md"
        private.parent.mkdir()
        private.write_text("SEPARATE TOPIC", encoding="utf-8")
        self.evidence(verification=[self.scoped(revision=tracked, behavior="invalid source", paths=["not-tracked"])])
        info = self.refresh()
        technical = self.technical.read_text(encoding="utf-8")
        self.assertIn("docs/architecture.md", technical)
        self.assertIn("src/main.py", technical)
        for forbidden in ("PRIVATE PAYLOAD", ".lens/private", "local-only.py", "unreviewed content", str(self.root)):
            self.assertNotIn(forbidden, technical)
        self.assertNotIn("**Implemented**", self.product_page().read_text(encoding="utf-8"))
        self.assertTrue(any(item["kind"] == "migration" for item in info["findings"]))
        self.assertEqual(before_main, self.git(self.repo, "rev-parse", "HEAD"))
        self.assertIn("?? src/local-only.py", self.git(self.repo, "status", "--short"))
        self.assertEqual("SEPARATE TOPIC", private.read_text(encoding="utf-8"))

        page = self.product_page()
        human = page.read_bytes() + b"Human addition\n"
        page.write_bytes(human)
        self.evidence(rules=[self.scoped(intent="New reviewed rule", approved=True)])
        info = self.refresh(status=2)
        self.assertTrue(any("manual edits" in warning for warning in info["warnings"]))
        self.assertEqual(human, page.read_bytes())

        self.repo.rename(self.root / "old")
        self.git(self.root, "init", "-q", "-b", "main", "service")
        self.commit("unrelated", {"alien/main.py": "wrong repository"})
        self.refresh(status=2)
        self.assertEqual(technical, self.technical.read_text(encoding="utf-8"))

    def test_stale_release_and_rollback_to_older_verified_feature(self):
        first = self.commit("first billing version", {"src/main.py": "print('first')"})
        second = self.commit("second billing version", {"src/main.py": "print('second')"})
        self.register(["Alpha"])
        verified = [self.scoped(revision=first, behavior="Bill purchases"),
                    self.scoped(revision=second, behavior="Bill purchases with credits")]
        initial = self.event(first, 1)
        update = self.event(second, 2)
        self.evidence(verification=verified, deployments=[initial, update])
        self.refresh()
        page = self.product_page()
        self.assertIn(f"production revision ` {second} `", page.read_text(encoding="utf-8"))

        self.evidence(verification=verified, deployments=[initial])
        self.refresh()
        self.assertIn(f"production revision ` {second} `", page.read_text(encoding="utf-8"))

        rollback = self.event(second, 3, action="rollback", restored_revision=first)
        conflict = self.event(first, 3)
        self.evidence(verification=verified, deployments=[initial, update, rollback, conflict])
        self.refresh()
        self.assertNotIn("**Rolled back**", page.read_text(encoding="utf-8"))
        self.assertIn("missing, stale or conflicting", page.read_text(encoding="utf-8"))

        self.evidence(verification=verified, deployments=[initial, update, rollback])
        self.refresh()
        self.assertIn(f"Production restored ` {first} `", page.read_text(encoding="utf-8"))
        self.assertIn("restored revision also has verified behavior", page.read_text(encoding="utf-8"))
        for path in (page, self.home / "wiki/releases.json"):
            path.write_bytes(path.read_bytes().replace(b"\n", b"\r\n"))
        self.assertEqual([], self.refresh()["changed"])

        self.evidence(verification=verified, deployments=[initial, update, rollback, self.event(second, 4)])
        result = self.refresh()
        self.assertIn("wiki/releases.json", result["changed"])
        self.assertIn(f"production revision ` {second} `", page.read_text(encoding="utf-8"))

    def test_missing_intent_and_malformed_deployments(self):
        revision = self.commit("initial", {"src/main.py": "print('initial')"})
        self.register(["Alpha", "Beta"])
        verified = [self.scoped(revision=revision, behavior="Process purchases")]
        original = self.scoped(intent="Refunds are approved", approved=True)
        self.evidence(verification=verified, rules=[original])
        self.refresh()
        page = self.product_page()
        checkpoint = self.home / "wiki/approved-intent.json"
        previous = checkpoint.read_bytes()
        self.evidence_path.unlink()
        first = self.refresh("--product", "Alpha", status=2)
        self.assertIn("Reviewed evidence is missing", first["warnings"][0])
        self.assertIn("Refunds are approved", page.read_text(encoding="utf-8"))
        self.assertIn("last approved intent", page.read_text(encoding="utf-8"))
        self.assertNotIn("Refunds are approved", self.product_page("Beta").read_text(encoding="utf-8"))
        self.assertEqual(previous, checkpoint.read_bytes())

        self.evidence_path.write_text("{", encoding="utf-8")
        self.refresh("--product", "Alpha", status=2)
        self.assertIn("Refunds are approved", page.read_text(encoding="utf-8"))
        self.assertEqual(previous, checkpoint.read_bytes())

        self.evidence(verification=verified, rules={}, deployments={"unexpected": True})
        result = self.refresh("--product", "Alpha", status=2)
        self.assertIn("Production status unknown", page.read_text(encoding="utf-8"))
        self.assertNotIn("Awaiting release", page.read_text(encoding="utf-8"))
        self.assertIn("Refunds are approved", page.read_text(encoding="utf-8"))
        self.assertTrue(any("Reconcile" in row["message"] for row in result["findings"]))

        self.evidence(verification=verified, rules=[original], deployments=[None])
        result = self.refresh("--product", "Alpha", status=2)
        self.assertIn("Production status unknown", page.read_text(encoding="utf-8"))
        self.assertTrue(any("Reconcile" in row["message"] for row in result["findings"]))

        approved = self.scoped(intent="Refunds require review", approved=True)
        self.evidence(verification=verified, rules=[approved])
        self.refresh("--product", "Alpha")
        self.assertNotIn("Refunds are approved", page.read_text(encoding="utf-8"))
        self.assertIn("Refunds require review", page.read_text(encoding="utf-8"))
        self.evidence(verification=verified, rules=[])
        self.refresh("--product", "Alpha")
        self.assertNotIn("Approved intent", page.read_text(encoding="utf-8"))

    def test_contradicted_checkpoint_blocks_new_events_until_reconciled(self):
        first = self.commit("first", {"src/main.py": "print('first')"})
        second = self.commit("second", {"src/main.py": "print('second')"})
        self.register(["Alpha"])
        verified = [self.scoped(revision=first, behavior="First billing version"),
                    self.scoped(revision=second, behavior="Second billing version")]
        deployed = self.event(second, 1)
        self.evidence(verification=verified, deployments=[deployed])
        self.refresh()
        checkpoint = self.home / "wiki/releases.json"
        previous = checkpoint.read_bytes()
        rollback = self.event(second, 2, action="rollback", restored_revision=first)
        self.evidence(verification=verified, deployments=[self.event(first, 1), rollback])
        for _ in range(2):
            self.refresh()
            published = self.product_page().read_text(encoding="utf-8")
            self.assertIn(f"production revision ` {second} `", published)
            self.assertIn("missing, stale or conflicting", published)
            self.assertNotIn("**Rolled back**", published)
            self.assertEqual(previous, checkpoint.read_bytes())

        self.evidence(verification=verified, deployments=[deployed, rollback])
        self.refresh()
        self.assertIn("**Rolled back**", self.product_page().read_text(encoding="utf-8"))



if __name__ == "__main__":
    unittest.main()
