"""Exercise wiki discovery and release readback with real disposable Git repositories."""

import json
from contextlib import chdir
import os
from pathlib import Path, PurePosixPath
import subprocess
import sys
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch


SCRIPTS = Path(__file__).resolve().parents[1] / ".agents/skills/lens-flow/scripts"


class PathClassificationTest(unittest.TestCase):
    def test_git_paths_keep_native_suffixes_case_rules_and_classification_order(self):
        self.enterContext(patch.object(sys, "path", [str(SCRIPTS), *sys.path]))
        from wiki_documents import catalog
        from wiki_git import public_path, source_groups

        for path in ("", ".", "../main.py", "src/./main.py", "src//main.py", "src/main.py/",
                     "/main.py", "//host/main.py", "src\\main.py", "C:/main.py", "src/\tmain.py",
                     "src/.EnV.local/main.py", ".GIT/config", ".lens/notes", "Vendor/main.py",
                     "src/NODE_MODULES/main.py", ".venv/a.py", "__pycache__/main.py"):
            with self.subTest(path=path):
                self.assertFalse(public_path(path))

        paths = [
            "main.ts", "src/index.JS", "src/PROGRAM.CS", "src/Server.js", "src/server.js",
            "DOCS/design.md", "docs/adr/choice.md", "DOCS/Guide.MD", "docs/.md",
            "docs/.notes.md", "docs/notes.md.", "docs/notes.ẞ", "docs/..md",
            "src/Z.PROTO", "src/a.proto", ".github/workflows/check.yml", "skills/team/SKILL.md",
        ]
        self.assertTrue(all(map(public_path, paths)))
        directories, extensions, entrypoints, architecture, migrations = source_groups(paths)
        self.assertEqual(
            list(directories), ["(repository root)", "src/", "DOCS/", "docs/", ".github/", "skills/"],
        )
        native_suffixes = [PurePosixPath(path).suffix.lower() for path in paths]
        self.assertEqual(dict(extensions), {suffix: native_suffixes.count(suffix)
                                            for suffix in native_suffixes if suffix})
        self.assertEqual(entrypoints, ["main.ts", "src/PROGRAM.CS", "src/server.js"])
        self.assertEqual(architecture, ["docs/adr/choice.md"])
        self.assertEqual(migrations, ["skills/team/SKILL.md"])
        self.assertEqual(catalog(paths), {
            "Glossaries and decisions": ["docs/adr/choice.md"],
            "API and data contracts": ["src/Z.PROTO", "src/a.proto"],
            "Tests, scenarios and continuous integration": [".github/workflows/check.yml"],
            "Other documentation": [
                path for path in paths[5:13]
                if path != "docs/adr/choice.md" and PurePosixPath(path.casefold()).suffix == ".md"
            ],
        })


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

    def register(self, products, *, defer=False):
        draft = self.cli("setup_lens.py", "scan", str(self.root))
        selected = self.cli("setup_lens.py", "select", draft["revision"], json.dumps({"service": products}))
        result = self.cli("setup_lens.py", *(["--skip-aspire"] if defer else []), "approve", selected["revision"])
        mapping = json.loads((self.home / "lens-repositories.json").read_bytes())
        self.products = {value: key for key, value in mapping["products"].items()}
        self.repository, = [row["id"] for row in mapping["repositories"]]
        self.technical = self.home / "wiki/repositories" / f"{self.repository}.md"
        return result

    def evidence(self, **data):
        self.evidence_path.write_text(json.dumps({"version": 1, **data}), encoding="utf-8")

    def refresh(self, *args, status=0):
        return self.cli("refresh.py", "--json", *args, status=status)

    def home_snapshot(self):
        return {path.relative_to(self.home): path.read_bytes() if path.is_file() else None
                for path in self.home.rglob("*")}

    def assert_bindings(self, result, available, unavailable):
        self.assertEqual(len(available) + len(unavailable), result["checked"])
        self.assertCountEqual(available, result["available"])
        self.assertCountEqual(unavailable, result["unavailable"])
        self.assertEqual(bool(unavailable), bool(result["warnings"]))
        for identifier in unavailable:
            self.assertTrue(any(identifier in warning for warning in result["warnings"]))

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

    def test_binding_probe_scopes_both_entry_points_to_the_configured_local_trunk(self):
        self.commit("main", {"src/main.py": "print('ready')"})
        self.git(self.repo, "branch", "development/stable")
        self.register(["Alpha", "Shared"], defer=True)
        mapping_path = self.home / "lens-repositories.json"
        mapping = json.loads(mapping_path.read_bytes())
        mapping["repositories"][0]["trunk"] = "development/stable"
        mapping["products"].update({"other": "Other", "empty": "Empty"})
        mapping["repositories"].append({"id": "missing", "name": "Unavailable", "products": ["other"]})
        mapping_path.write_text(json.dumps(mapping), encoding="utf-8")
        before = self.home_snapshot()
        for command, product in ((("refresh.py",), "aLPHa"), (("flow.py", "refresh"), self.products["Alpha"])):
            with self.subTest(command=command):
                result = self.cli(*command, "--check-bindings", "--json", "--product", product)
                self.assert_bindings(result, [self.repository], [])
        self.enterContext(patch.object(sys, "path", [str(SCRIPTS), *sys.path]))
        import wiki
        with patch.object(wiki, "_bound_path", wraps=wiki._bound_path) as resolve, \
             patch.object(wiki.LocalGit, "command", autospec=True, side_effect=wiki.LocalGit.command) as git:
            self.assert_bindings(wiki.check_bindings(self.home, "Alpha"), [self.repository], [])
        self.assertEqual([self.repository], [step.args[0] for step in resolve.call_args_list])
        commands = [step.args[1:] for step in git.call_args_list]
        self.assertEqual(1, sum("refs/heads/development/stable" in args for args in commands))
        self.assertFalse(any(args[0] in {"ls-tree", "cat-file", "rev-list", "fetch"} for args in commands))
        self.assert_bindings(self.refresh("--check-bindings", "--product", "Empty"), [], [])
        self.assert_bindings(self.refresh("--check-bindings", status=2), [self.repository], ["missing"])
        self.git(self.repo, "branch", "-D", "development/stable")
        self.assert_bindings(self.refresh("--check-bindings", "--product", "Alpha", status=2), [], [self.repository])
        self.assertEqual(before, self.home_snapshot())

    def test_binding_probe_in_fresh_home_preserves_map_and_wiki(self):
        self.commit("main", {"base.txt": "starting point"})
        self.register(["Alpha"], defer=True)
        (self.home / ".lens").rename(self.root / "original-private-state")
        before = self.home_snapshot()
        for scope in ((), ("--product", "Alpha")):
            self.assert_bindings(self.refresh("--check-bindings", *scope, status=2), [], [self.repository])
        for scope in ("unknown", "", "  "):
            result = subprocess.run(
                [sys.executable, "-B", SCRIPTS / "refresh.py", "--check-bindings", "--json",
                 "--product", scope], cwd=self.home, env=self.env, capture_output=True,
            )
            self.assertEqual(1, result.returncode, result)
            self.assertTrue(result.stderr)
        self.assertFalse((self.home / ".lens").exists())
        self.assertEqual(before, self.home_snapshot())

    def test_binding_probe_rejects_unsafe_map_and_redacts_private_binding_data(self):
        self.commit("main", {"base.txt": "starting point"})
        self.register(["Alpha"], defer=True)
        binding_path, = (self.home / ".lens/.setup").glob("*.json")
        binding = json.loads(binding_path.read_bytes())
        identity, = binding
        secret = str(self.root / "private-missing-checkout")
        missing = {**binding[identity], "path": secret}
        for raw in (b"{broken", json.dumps({identity: missing}).encode(),
                    json.dumps({**binding, "other-identity": missing}).encode()):
            binding_path.write_bytes(raw)
            for options in (("--json",), ()):
                result = subprocess.run(
                    [sys.executable, "-B", SCRIPTS / "refresh.py", "--check-bindings", *options],
                    cwd=self.home, env=self.env, capture_output=True,
                )
                self.assertEqual(2, result.returncode, result)
                self.assertNotIn(b"private-missing-checkout", result.stdout + result.stderr)
                if options:
                    self.assert_bindings(json.loads(result.stdout), [], [self.repository])
                else:
                    self.assertIn(self.repository.encode(), result.stderr)
            self.assertEqual(raw, binding_path.read_bytes())
        mapping_path = self.home / "lens-repositories.json"
        mapping = json.loads(mapping_path.read_bytes())
        mapping["repositories"][0]["id"] = "../private"
        raw = json.dumps(mapping).encode()
        mapping_path.write_bytes(raw)
        result = subprocess.run(
            [sys.executable, "-B", SCRIPTS / "refresh.py", "--check-bindings", "--json"],
            cwd=self.home, env=self.env, capture_output=True,
        )
        self.assertEqual(1, result.returncode, result)
        self.assertTrue(result.stderr)
        self.assertEqual(raw, mapping_path.read_bytes())

    def test_shared_checkout_work_is_bounded_per_pass_and_findings_stay_scoped(self):
        self.commit("shared", {"AGENTS.md": "shared", "docs/CONTRIBUTING.md": "notes"})
        self.register(["Alpha", "Beta", "Gamma"], defer=True)
        self.enterContext(patch.object(sys, "path", [str(SCRIPTS), *sys.path]))
        import refresh
        import wiki
        with patch.object(wiki, "source_groups", wraps=wiki.source_groups) as classify, \
             patch.object(refresh, "read_map", wraps=refresh.read_map) as maps:
            result = refresh.once(self.home)
        self.assertEqual([], result["changed"])
        self.assertEqual(6, len(result["findings"]))
        self.assertEqual({key: 2 for key in self.products.values()},
                         {key: len(items) for key, items in result["pending"].items()})
        self.assertEqual(1, classify.call_count)
        self.assertLessEqual(maps.call_count, 1)

        latest = self.commit("new migration", {"src/CLAUDE.md": "review"})
        scoped = self.refresh("--product", "Alpha")
        self.assertEqual(3, len(scoped["findings"]))
        self.assertTrue(all(latest in row["message"] for row in scoped["findings"]))
        pending = json.loads((self.home / ".lens/.refresh/pending.json").read_bytes())
        self.assertEqual(scoped["findings"], pending[self.products["Alpha"]])
        for product in ("Beta", "Gamma"):
            key = self.products[product]
            self.assertEqual(result["pending"][key], pending[key])

    def test_unavailable_namesakes_remain_distinct_within_each_wiki_scope(self):
        shared_path, alpha_path = "private-shared/web", "private-alpha/web"
        for path in (shared_path, alpha_path):
            self.git(self.root, "init", "-q", "-b", "main", path)
        draft = self.cli("setup_lens.py", "scan", str(self.root))
        selected = self.cli("setup_lens.py", "select", draft["revision"],
                            json.dumps({shared_path: ["Alpha", "Beta"], alpha_path: ["Alpha"]}))
        self.cli("setup_lens.py", "--skip-aspire", "approve", selected["revision"])
        mapping_path = self.home / "lens-repositories.json"
        map_bytes = mapping_path.read_bytes()
        mapping = json.loads(map_bytes)
        self.products = {label: key for key, label in mapping["products"].items()}
        alpha, beta = (self.products[label] for label in ("Alpha", "Beta"))
        shared, = [row["id"] for row in mapping["repositories"] if beta in row["products"]]
        alpha_only, = [row["id"] for row in mapping["repositories"] if beta not in row["products"]]
        ids = (shared, alpha_only)

        def assert_distinct(lines):
            self.assertEqual(2, len(lines), lines)
            for identifier in ids:
                self.assertEqual(1, sum(identifier in line for line in lines), lines)
            for line in lines:
                self.assertEqual(1, sum(identifier in line for identifier in ids), line)
                for path in (shared_path, alpha_path):
                    self.assertNotIn(path.split("/")[0], line)

        self.assert_bindings(self.refresh("--check-bindings", status=2), [], ids)
        full = self.refresh(status=2)
        assert_distinct(full["warnings"])
        pending_path = self.home / ".lens/.refresh/pending.json"
        pending = json.loads(pending_path.read_bytes())
        self.assertEqual(["discrepancy", "discrepancy"], [row["kind"] for row in pending[alpha]])
        assert_distinct([row["message"] for row in pending[alpha]])

        index_path = self.home / "wiki/README.md"
        index = index_path.read_text(encoding="utf-8")
        rows = [line for line in index.splitlines() if line.startswith("- web")]
        assert_distinct(rows)
        self.assertTrue(all("](repositories/" not in line for line in rows))
        alpha_page = self.product_page()
        alpha_bytes = alpha_page.read_bytes()
        assert_distinct([line for line in alpha_bytes.decode().splitlines() if line.startswith("## web")])

        beta_page = self.product_page("Beta")
        beta_bytes = beta_page.read_bytes()
        scoped = self.refresh("--product", "Beta", status=2)
        self.assertEqual(["Repository web has no verified readable local main. "
                          "Check its binding and configured branch."], scoped["warnings"])
        self.assertEqual(pending[beta], scoped["findings"])
        self.assertEqual(pending, json.loads(pending_path.read_bytes()))
        self.assertEqual(alpha_bytes, alpha_page.read_bytes())
        self.assertEqual(beta_bytes, beta_page.read_bytes())
        self.assertNotIn(alpha_only.encode(), beta_bytes)
        self.assertEqual(index, index_path.read_text(encoding="utf-8"))

        checkout = self.root / shared_path
        self.git(checkout, "commit", "--allow-empty", "-qm", "First working trunk")
        self.assert_bindings(self.refresh("--check-bindings", status=2), [shared], [alpha_only])
        repaired = self.refresh("--product", "Alpha", status=2)
        warning, = repaired["warnings"]
        self.assertIn(alpha_only, warning)
        self.assertNotIn(shared, warning)
        technical = self.home / "wiki/repositories" / f"{shared}.md"
        overview = technical.read_bytes()

        self.git(checkout, "switch", "-qc", "topic")
        self.git(checkout, "branch", "-D", "main")
        assert_distinct(self.refresh("--product", "Alpha", status=2)["warnings"])
        sections = alpha_page.read_text(encoding="utf-8").split("\n## ")[1:]
        sections = [section for section in sections if section.startswith("web")]
        assert_distinct([section.splitlines()[0] for section in sections])
        shared_section, = [section for section in sections if shared in section.splitlines()[0]]
        self.assertIn(f"[Technical overview](../repositories/{shared}.md)", shared_section)
        self.assertEqual(overview, technical.read_bytes())
        self.assertEqual(beta_bytes, beta_page.read_bytes())
        self.assertEqual(pending, json.loads(pending_path.read_bytes()))
        self.assertEqual(map_bytes, mapping_path.read_bytes())

    def test_wiki_file_size_limit_includes_bytes_added_after_sizing(self):
        self.enterContext(patch.object(sys, "path", [str(SCRIPTS), *sys.path]))
        import wiki
        path = self.home / "input"
        limit = 16 * 1024 * 1024
        with path.open("wb") as stream:
            stream.truncate(limit)
        self.assertEqual(limit, len(wiki._read(path)))
        with patch.object(os, "fstat", return_value=SimpleNamespace(st_size=100)):
            self.assertEqual(limit, len(wiki._read(path)))
            with path.open("ab") as stream:
                stream.write(b"x")
            with self.assertRaisesRegex(ValueError, "exceeds"):
                wiki._read(path)

    def test_working_trunk_drives_setup_source_reviews_and_refresh(self):
        main = self.commit("main", {"base.txt": "starting point"})
        self.git(self.repo, "switch", "-qc", "development/stable")
        trunk = self.commit("trunk", {"src/main.py": "print('on the working trunk')"})
        self.git(self.repo, "switch", "-qc", "topic", "main")
        self.commit("topic", {"topic.txt": "exclude from the working tree inventory"})
        self.git(self.repo, "update-ref", "refs/remotes/origin/development/stable", trunk)
        self.git(self.repo, "symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/development/stable")

        self.register(["Alpha", "Beta"])
        mapping_path = self.home / "lens-repositories.json"
        mapping = json.loads(mapping_path.read_bytes())
        self.assertEqual(mapping["repositories"][0]["trunk"], "development/stable")
        overview = self.technical.read_text(encoding="utf-8")
        self.assertIn(f"Local development/stable at ` {trunk} `", overview)
        self.assertIn("src/main.py", overview)
        self.assertIn("refs/heads/topic", overview)
        self.assertNotIn("topic.txt", overview)
        self.assertEqual("topic", self.git(self.repo, "branch", "--show-current"))

        evidence = self.scoped(revision=trunk, behavior="Verified on working trunk", paths=["src/main.py"])
        self.evidence(verification=[evidence])
        self.refresh()
        product_page = self.product_page().read_text(encoding="utf-8")
        self.assertIn(f"**Implemented** on local development/stable at ` {trunk} `", product_page)
        self.assertIn("**Awaiting release.**", product_page)

        reviews = self.refresh()["documentation"]
        self.assertEqual({trunk}, {item["revision"] for item in reviews})
        review = dict(repository=self.repository, revision=trunk, sections={
            name: dict(text="Observed on the working trunk.", paths=["src/main.py"])
            for name in ("purpose", "architecture", "verification")
        })
        self.assert_rejected_review(dict(review, revision=main))
        self.cli("setup_lens.py", "document", json.dumps(review))
        self.assertIn("Observed on the working trunk.", self.technical.read_text(encoding="utf-8"))
        draft = self.cli("setup_lens.py", "scan", str(self.root))
        selected = self.cli("setup_lens.py", "select", draft["revision"], json.dumps({"service": ["Alpha"]}))
        edited = self.cli("setup_lens.py", "set-trunk", selected["revision"], "service", "main")
        self.cli("setup_lens.py", "approve", edited["revision"])
        updated = json.loads(mapping_path.read_bytes())
        self.assertEqual(updated["products"], mapping["products"])
        self.assertEqual(updated["repositories"], [{**mapping["repositories"][0], "trunk": "main"}])
        self.assertEqual({main}, {item["revision"] for item in self.refresh()["documentation"]})
        self.assertIn("**Current implementation unknown.**", self.product_page().read_text(encoding="utf-8"))

    def test_working_trunk_rejects_non_branches_and_reports_a_removed_branch(self):
        trunk = self.commit("main", {"base.txt": "starting point"})
        self.git(self.repo, "tag", "release")
        self.git(self.repo, "branch", "development")
        draft = self.cli("setup_lens.py", "scan", str(self.root))
        for value in ("release", "HEAD", trunk, "main~1", "refs/heads/main", "@{-1}"):
            result = subprocess.run(
                [sys.executable, "-B", SCRIPTS / "setup_lens.py", "set-trunk", draft["revision"], "service", value],
                cwd=self.home, env=self.env, capture_output=True, encoding="utf-8", check=False,
            )
            self.assertEqual(1, result.returncode, result)
            self.assertIn("working trunk", result.stderr)
        edited = self.cli("setup_lens.py", "set-trunk", draft["revision"], "service", "development")
        self.cli("setup_lens.py", "approve", edited["revision"])
        self.git(self.repo, "branch", "-D", "development")
        refreshed = self.refresh(status=2)
        self.assertTrue(any("local development" in warning for warning in refreshed["warnings"]))
        self.assertEqual({None}, {item["revision"] for item in refreshed["documentation"]})

    def test_verify_recovers_interrupted_index_and_tracks_scoped_source_reviews(self):
        main = self.commit("first", {"main.py": "print(1)"})
        self.register(["Alpha", "Beta"])
        overview = self.technical.read_bytes()
        self.technical.unlink()
        state = self.cli("setup_lens.py", "verify")["wiki"]
        self.assertEqual("indexed", state["status"])
        self.assertEqual(3, len(state["pending"]))
        self.assertEqual(overview, self.technical.read_bytes())

        def review(product, names, statement):
            return dict(repository=self.repository, product=product, revision=main,
                        sections={name: dict(text=statement, paths=["main.py"]) for name in names})

        records = [review(None, ["purpose", "architecture", "verification"], "Shared source inspection.")]
        for label in ("Alpha", "Beta"):
            records.append(review(self.products[label], ["usage", "domain", "decisions"], f"{label} review only."))
        invalid = dict(records[1], product="unknown")
        self.assert_rejected_review([records[0], invalid])
        self.assertFalse((self.home / "wiki/sources").exists())
        manual = overview + b"Keep my edits.\n"
        self.technical.write_bytes(manual)
        result = self.cli("setup_lens.py", "document", json.dumps(records))
        self.assertEqual("incomplete", result["wiki"]["status"])
        self.assertTrue(result["warnings"])
        self.assertEqual(manual, self.technical.read_bytes())
        self.technical.write_bytes(overview)
        self.assertEqual("current", self.cli("setup_lens.py", "verify")["wiki"]["status"])
        self.assertIn(b"Shared source inspection.", self.technical.read_bytes())
        self.assertNotIn(b"Beta review only", self.product_page().read_bytes())
        self.assertIn(b"Beta review only", self.product_page("Beta").read_bytes())
        self.assertEqual([], self.refresh()["changed"])
        later = self.commit("change", {"main.py": "print(2)"})
        state = self.cli("setup_lens.py", "verify")["wiki"]
        self.assertEqual({later}, {row["revision"] for row in state["pending"]})
        self.assertNotIn(b"Shared source inspection.", self.technical.read_bytes())
        self.assertTrue(list((self.home / "wiki/sources").rglob(f"*{main}.json")))
        self.assert_rejected_review(records)

    def assert_rejected_review(self, records):
        command = [sys.executable, "-B", SCRIPTS / "setup_lens.py", "document", "-"]
        result = subprocess.run(command, cwd=self.home, env=self.env, capture_output=True,
                                input=json.dumps(records), encoding="utf-8")
        self.assertEqual(1, result.returncode, result)
        self.assertIn("Setup Lens:", result.stderr)
        self.assertNotIn("Traceback", result.stderr)

    def test_devin_service_proposal_explains_how_to_defer_aspire(self):
        self.commit("service", {"main.py": "from http.server import HTTPServer"})
        setup = ("setup_lens.py", "--harness", "devin")
        draft = self.cli(*setup, "scan", str(self.root))
        selected = self.cli(*setup, "select", draft["revision"], json.dumps({"service": ["Trial"]}))
        self.assertIn("--skip-aspire", selected["message"])
        result = self.cli(*setup, "--skip-aspire", "approve", selected["revision"])
        self.assertEqual(result["aspire"], {"status": "deferred"})
        self.assertEqual(result["wiki"]["status"], "indexed")
        # An empty addition still refreshes all registered services in this Home.
        empty = self.cli(*setup, "empty")
        self.assertIn("--skip-aspire", empty["message"])
        again = self.cli(*setup, "--skip-aspire", "approve", empty["revision"])
        self.assertEqual(again["aspire"], {"status": "deferred"})
        self.assertFalse((self.home / ".codex").exists())

    def test_automatic_aspire_failure_keeps_the_map_and_is_recoverable(self):
        self.commit("service", {"main.py": "from http.server import HTTPServer"})
        draft = self.cli("setup_lens.py", "scan", str(self.root))
        selected = self.cli("setup_lens.py", "select", draft["revision"], json.dumps({"service": ["Alpha"]}))
        self.enterContext(patch.object(sys, "path", [str(SCRIPTS), *sys.path]))
        import setup_lens
        import aspire_setup
        with chdir(self.home), patch.object(aspire_setup, "run", return_value={"status": "error"}) as bootstrap:
            result = setup_lens.run(SimpleNamespace(action="approve", revision=selected["revision"],
                                                    topic="setup", skip_aspire=False))
            bootstrap.assert_called_once_with(self.home)
            self.assertEqual("error", result["aspire"]["status"])
            self.assertEqual("indexed", result["wiki"]["status"])
            verified = setup_lens.run(SimpleNamespace(action="verify", topic="setup"))
            self.assertEqual("saved", verified["status"])
            self.assertEqual(result["wiki"], verified["wiki"])
            bootstrap.assert_called_once()
            bootstrap.return_value = {"status": "ready"}
            self.assertEqual({"status": "ready"}, setup_lens.run(SimpleNamespace(action="aspire-setup")))
            self.assertEqual(2, bootstrap.call_count)

    def test_cli_only_checkout_keeps_review_options_without_provisioning(self):
        self.commit("command line tools", {
            "format/pyproject.toml": '[project.scripts]\nformat="cli:main"',
            "docs/package.json": '{"scripts":{"dev":"vitepress dev"}}',
            "tool/main.go": "package main\nfunc main(){}",
            "helper/Cargo.toml": '[package]\nname="helper"',
            "helper/src/main.rs": "fn main(){}",
            "samples/Api.csproj": '<Project Sdk="Microsoft.NET.Sdk.Web" />',
            "fixtures/apphost.cs": "var app = DistributedApplication.CreateBuilder(args);",
            "Dockerfile.dockerignore": "bin",
            "weather/main.py": "import aiohttp\nsession = aiohttp.ClientSession()",
            "build-cli/package.json": '{"scripts":{"dev":"node ./cli.js"},"devDependencies":{"vite":"5"}}',
        })
        result = self.register(["Alpha"], defer=True)
        self.assertEqual(7, len(result["wiki"]["apphosts"]["services"]))
        self.assertEqual(1, len(result["wiki"]["apphosts"]["existing"]))
        self.assertFalse(result["wiki"]["apphosts"]["applicable"])
        self.assertNotIn("aspire", result)
        scoped = self.cli("setup_lens.py", "apphost-candidates", "--product", "Alpha")
        self.assertEqual("inspect", scoped["workflow"]["action"])
        self.assertNotIn("skill", scoped["workflow"])
        self.commit("serve", {"web/package.json": '{"scripts":{"start":"node ./index.js"}}',
                              "web/index.js": "require('http').createServer().listen(8080)"})
        self.assertTrue(self.cli("setup_lens.py", "apphost-candidates")["applicable"])
        route = self.cli("setup_lens.py", "apphost-candidates", "--product", "Alpha")["workflow"]
        self.assertEqual("wire", route["action"])
        native = self.home / "aspire" / "existing" / "apphost.mts"
        native.parent.mkdir(parents=True)
        native.write_text("const builder = await createBuilder()", "utf-8")
        route = self.cli("setup_lens.py", "apphost-candidates", "--product", "Alpha")["workflow"]
        self.assertEqual("review-existing", route["action"])
        self.assertEqual("const builder = await createBuilder()", native.read_text("utf-8"))

    def test_polyglot_discovery_uses_committed_code_and_public_lookup_terms(self):
        self.commit("services", {
            "web/package.json": '{"scripts":{"dev":"vite"},"dependencies":{"ioredis":"*","private-module":"*"}}',
            "lib/package.json": '{"name":"library"}',
            "api/main.py": "from fastapi import FastAPI",
            "api/pyproject.toml": '[project]\nname = "private-service"\ndependencies = ["fastapi", "psycopg"]',
            "worker/main.go": "package main\nfunc main(){}",
            "job/pom.xml": "<artifactId>spring-boot-starter-web</artifactId>",
            "core/Cargo.toml": '[package]\nname="core"',
            "core/src/main.rs": "fn main(){}",
            "image/Dockerfile": "FROM scratch",
            "site/composer.json": '{"require":{"laravel/framework":"*"}}',
            "local/apphost.mts": "import {createBuilder} from './.modules/aspire.js';",
        })
        (self.repo / "lib/package.json").write_text('{"scripts":{"start":"unreviewed"}}', "utf-8")
        result = self.register(["Alpha"], defer=True)
        self.assertEqual("deferred", result["aspire"]["status"])
        candidates = result["wiki"]["apphosts"]
        self.assertEqual(self.cli("setup_lens.py", "apphost-candidates"), candidates)
        self.assertCountEqual([s["kind"] for s in candidates["services"]],
                              ["node", "python", "python", "java", "go", "rust", "container", "executable"])
        self.assertEqual(["local/apphost.mts"], [s["path"] for s in candidates["existing"]])
        scoped = self.cli("setup_lens.py", "apphost-candidates", "--product", "alpha")
        self.assertEqual("review-existing", scoped["workflow"]["action"])
        self.assertFalse(scoped["workflow"]["available"])
        queries = {row["path"]: row["queries"] for row in candidates["lookups"]}
        self.assertEqual(["javascript", "redis"], queries["web/package.json"])
        self.assertEqual(["postgres", "python"], queries["api/pyproject.toml"])
        self.assertEqual(["php"], queries["site/composer.json"])
        self.assertNotIn("private", str(queries))
        self.assertNotIn("aspire", self.cli("setup_lens.py", "verify"))
        self.assertFalse((self.home / "aspire").exists())

    def test_setup_apphost_binds_and_diagrams_an_added_product_service(self):
        project = '<Project Sdk="Microsoft.NET.Sdk.Web" />'
        self.commit("initial", {"Api.csproj": project})
        self.register(["Alpha", "Beta"], defer=True)
        first = {"name": "dev", "product": self.products["Alpha"],
                 "services": {"api": {"repository": self.repository, "path": "Api.csproj"}}}
        draft = self.cli("setup_lens.py", "apphost-propose", json.dumps(first))
        self.assertFalse((self.home / "aspire").exists())
        self.cli("setup_lens.py", "apphost-approve", draft["revision"])
        client = self.root / "client"
        self.git(self.root, "init", "-q", "-b", "main", client.name)
        (client / "package.json").write_text('{"scripts":{"start":"node server.js"}}', encoding="utf-8")
        (client / "server.js").write_text("console.log('web')", encoding="utf-8")
        self.git(client, "add", ".")
        self.git(client, "commit", "-qm", "client")
        added = self.cli("setup_lens.py", "sources", json.dumps({"paths": [str(client)]}))
        added = self.cli("setup_lens.py", "select", added["revision"], json.dumps({str(client): ["Alpha"]}))
        outcome = self.cli("setup_lens.py", "--skip-aspire", "approve", added["revision"])
        candidates = outcome["wiki"]["apphosts"]["services"]
        self.assertEqual(2, len(candidates))
        alpha = self.cli("setup_lens.py", "apphost-candidates", "--product", "Alpha")
        beta = self.cli("setup_lens.py", "apphost-candidates", "--product", self.products["Beta"])
        self.assertEqual("extend", alpha["workflow"]["action"])
        self.assertEqual(["dev"], alpha["workflow"]["managed"])
        self.assertEqual("wire", beta["workflow"]["action"])
        self.assertEqual([], beta["workflow"]["managed"])
        self.assertEqual("aspireify", beta["workflow"]["skill"])
        self.assertEqual(["Api.csproj"], [s["path"] for s in beta["services"]])
        self.assertEqual([], beta["lookups"])
        client_service, = (item for item in candidates if item["path"] == "package.json")
        client_service["launch"] = {"executable": "node", "args": ["server.js"]}
        updated = dict(first, services={"web": client_service}, references={"web": ["api"]})
        draft = self.cli("setup_lens.py", "apphost-propose", json.dumps(updated))
        self.assertNotIn("mermaid", self.product_page().read_text("utf-8"))
        self.cli("setup_lens.py", "apphost-approve", draft["revision"])
        page = self.product_page().read_text("utf-8")
        self.assertIn("../../aspire/dev/AppHost.csproj", page)
        self.assertIn('["web"] --> s0["api"]', page)
        self.assertNotIn("aspire/dev", self.product_page("Beta").read_text("utf-8"))
        bindings = self.cli("setup_lens.py", "apphost-env", "dev")
        self.assertEqual(set(bindings.values()), {str(client), str(self.repo)})
        self.assertEqual([], self.refresh()["changed"])
        self.assertFalse(self.git(client, "status", "--short"))
        self.assertFalse(self.git(self.repo, "status", "--short"))
        program = self.home / "aspire/dev/Program.cs"
        edited = program.read_bytes() + b"// User changes\n"
        program.write_bytes(edited)
        route = self.cli("setup_lens.py", "apphost-candidates", "--product", "Alpha")["workflow"]
        self.assertEqual("inspect", route["action"])
        self.assertIn("Preserve", route["reason"])
        self.assertEqual(edited, program.read_bytes())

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

    def test_historical_citations_match_only_exact_public_regular_files(self):
        name = "src/café [1].py"
        self.commit("historical files", {name: "pass", ".env.local": "ignored", "other.txt": "unrelated"})
        blob = self.git(self.repo, "rev-parse", "HEAD:other.txt")
        for mode, path in (("120000", "link"), ("100755", "script")):
            self.git(self.repo, "update-index", "--add", "--cacheinfo", f"{mode},{blob},{path}")
        self.git(self.repo, "commit", "-qm", "historical modes")
        old = self.git(self.repo, "rev-parse", "HEAD")
        (self.repo / name).unlink()
        current = self.commit("advance trunk", {"current.py": "pass"})
        self.enterContext(patch.object(sys, "path", [str(SCRIPTS), *sys.path]))
        import wiki_git
        checkout = wiki_git.Checkout(self.repo)
        self.assertTrue(checkout.contains(old))
        self.assertFalse(checkout.has_paths(current, [name]))
        with patch.object(wiki_git, "public_path", wraps=wiki_git.public_path) as checked:
            self.assertTrue(checkout.has_paths(old, [name, "script"]))
        self.assertNotIn("other.txt", [call.args[0] for call in checked.call_args_list])
        for missing in ("current.py", "src", "link", ".env.local", "src/*.py", name.upper()):
            with self.subTest(missing=missing):
                self.assertFalse(checkout.has_paths(old, [name, missing]))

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
