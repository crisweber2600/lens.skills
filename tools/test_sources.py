"""Exercise registered and legacy source watches through Lens checkpoint commands."""

import hashlib
import io
import json
import os
from contextlib import chdir, redirect_stdout
from functools import partial
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch


SCRIPTS = Path(__file__).resolve().parents[1] / ".agents/skills/lens-flow/scripts"
CHECKPOINT = ("checkpoint", "--step", "Read the draft", "--version", "first", "--next", "Compare")


class WatchedSources(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.object(sys, "path", [str(SCRIPTS), *sys.path]))
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="lens-watches-"))).resolve()
        self.env = dict(os.environ, GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_COUNT="0")
        self.home = self.root / "home"
        self.topic = self.home / ".lens/watch"
        self.topic.mkdir(parents=True)
        self.mapping = self.home / "lens-repositories.json"
        self.product = self.topic / "product.json"
        self.pointer = self.topic / "checkpoint.json"

    def git(self, *args):
        result = subprocess.run(["git", "-c", "user.name=Trial", "-c", "user.email=trial@example.invalid", *args],
                                cwd=self.home, env=self.env, capture_output=True, encoding="utf-8")
        self.assertEqual(result.returncode, 0, result.stderr)

    def cli(self, action, *args, process=False):
        import flow

        argv = [str(SCRIPTS / "flow.py"), action, "watch", *args]
        if process:
            return subprocess.run([sys.executable, "-B", *argv], cwd=self.home, env=self.env,
                                  capture_output=True, encoding="utf-8")
        output = io.StringIO()
        with chdir(self.home), patch.object(sys, "argv", argv), redirect_stdout(output):
            flow.main()
        return output.getvalue().strip()

    def save(self, watches, **kwargs):
        return self.cli(*CHECKPOINT, *(arg for name in watches for arg in ("--watch", name)), **kwargs)

    def mappings(self):
        from inventory import inspect_path
        from registration import digest, encode, store

        self.repo = self.root / "service"
        self.other = self.root / "other"
        for checkout in (self.repo, self.other):
            self.git("init", "-q", str(checkout))
            for name in ("a", "b", "c", "d"):
                (checkout / name).write_bytes(name.encode())
        self.git("-C", str(self.repo), "remote", "add", "origin", "ssh://git@example.invalid/repo.git")
        identities = inspect_path(self.repo)
        self.identity = identities["repository"]
        self.alternate_identity = identities["legacy"]["repository"]
        self.assertNotEqual(self.identity, self.alternate_identity)
        store(self.mapping, dict(version=1, revision="trial", products={"alpha": "Alpha", "beta": "Beta"},
                                 repositories=[dict(id="service", name="Service", products=["alpha", "beta"]),
                                               dict(id="other", name="Other", products=["beta"])]))
        store(self.product, dict(home=str(self.home), topic="watch", product="alpha"))
        registry = self.home / ".lens/.setup"
        registry.mkdir()
        actor = digest(encode([str(Path.home().resolve()), getattr(os, "getuid", lambda: None)()]))
        self.registry = registry / (actor + ".json")
        store(self.registry, {self.identity: dict(id="service", path=str(self.repo)),
                              inspect_path(self.other)["repository"]: dict(id="other", path=str(self.other))})

    def test_unknown_repository_without_a_map(self):
        result = self.save(["repo:missing:a"], process=True)
        self.assertEqual(result.returncode, 1, result)
        self.assertIn("Unknown repository in the Home Repo map.", result.stderr)
        self.assertFalse(self.pointer.exists())

    def test_checkpoint_and_restore_batch_keep_exact_hashes_and_order(self):
        import wiki_git

        self.mappings()
        names = [f"repo:service:{name}" for name in ("c", "a", "b", "d")]
        plan = self.topic / "plan.yaml"
        plan.write_bytes(b"outcome: Save the draft\n")
        with patch.object(wiki_git, "discover_checkout", wraps=wiki_git.discover_checkout) as discover:
            revision = self.save(names)
            self.assertEqual(discover.call_count, 2)
            discover.reset_mock()
            record = json.loads(self.cli("restore"))
            self.assertEqual(discover.call_count, 2)
        self.assertEqual(record["revision"], revision)
        self.assertEqual(record["changed"], [])
        expected = {name: hashlib.sha256((self.repo / name[-1]).read_bytes()).hexdigest() for name in names}
        saved = json.loads((self.topic / "checkpoints" / f"{revision}.json").read_bytes())
        self.assertEqual(saved["sources"], expected)
        self.assertEqual(list(saved["sources"]), names)

        (self.repo / "a").unlink()
        (self.repo / "d").write_bytes(b"changed")
        restored = self.cli("restore", process=True)
        self.assertEqual(restored.returncode, 0, restored.stderr)
        self.assertEqual(json.loads(restored.stdout)["changed"], [names[1], names[3]])
        paths = (self.pointer, plan, self.registry)
        previous = [path.read_bytes() for path in paths]
        rejected = self.save([*names[:1], "repo:other:b"], process=True)
        self.assertEqual(rejected.returncode, 1, rejected)
        self.assertIn("Repository does not belong to this product.", rejected.stderr)
        self.assertEqual([path.read_bytes() for path in paths], previous)

    def test_batch_rejects_independent_authority_or_validated_root_drift(self):
        import flow
        from registration import store
        import wiki_git

        self.mappings()
        names = ["repo:service:a", "repo:service:b"]
        self.save(names)
        pointer = self.pointer.read_bytes()
        checkpoints = set((self.topic / "checkpoints").iterdir())
        product = json.loads(self.product.read_bytes())
        bindings = json.loads(self.registry.read_bytes())
        file_digest = hashlib.file_digest
        real_discover = wiki_git.discover_checkout
        for field in ("product", "identity", "root"):
            with self.subTest(field=field):
                reads = 0

                def hash_then_change(stream, algorithm):
                    nonlocal reads
                    digest = file_digest(stream, algorithm)
                    reads += 1
                    if reads == 1 and field == "product":
                        store(self.product, product | {"product": "beta"})
                    if reads == 1 and field == "identity":
                        changed = bindings.copy()
                        changed[self.alternate_identity] = changed.pop(self.identity)
                        store(self.registry, changed)
                    return digest

                def discover(path, identity):
                    checkout = real_discover(path, identity)
                    return self.other if reads and field == "root" else checkout

                try:
                    with patch.object(hashlib, "file_digest", side_effect=hash_then_change), \
                            patch.object(wiki_git, "discover_checkout", side_effect=discover) as discover_calls, \
                            self.assertRaisesRegex(ValueError, "changed while reading watched sources"):
                        self.save(names)
                    self.assertEqual(reads, 2)
                    if field == "root":
                        self.assertEqual([call.args for call in discover_calls.call_args_list],
                                         [(str(self.repo), self.identity)] * 2)
                    self.assertEqual(self.pointer.read_bytes(), pointer)
                    self.assertEqual(set((self.topic / "checkpoints").iterdir()), checkpoints)
                finally:
                    store(self.product, product)
                    store(self.registry, bindings)
        with chdir(self.home), patch.object(subprocess, "run") as command:
            with self.assertRaises(FileNotFoundError):
                flow.check(self.topic, "case", ["proof-command"], "brief", [*names, "repo:service:missing"])
        command.assert_not_called()
        self.assertIsNone(json.loads((self.topic / "case.json").read_bytes())["exit"])

    def test_restore_rechecks_each_legacy_sibling_and_keeps_order(self):
        import flow
        from continuity import key
        from registration import store

        # Give the in-process worktree probes the same isolated Git settings.
        self.enterContext(patch.object(subprocess, "check_output", partial(subprocess.check_output, env=self.env)))
        self.git("init", "-q")
        for name in ("a", "b", "local-a", "local-b"):
            (self.home / name).write_bytes(name.encode())
        self.git("add", "a", "b")
        self.git("commit", "-qm", "Trial")
        sibling = self.root / "sibling"
        self.git("worktree", "add", "-q", "--detach", str(sibling))
        store(self.home / ".lens/repos.json", {"repos": {"service": "."}})
        prefix = f"worktree:service:{sibling.name}:"
        names = [prefix + "a", "local-a", prefix + "b", "local-b"]
        revision = self.save(names)
        archive = self.topic / "checkpoints"
        record = json.loads((archive / f"{revision}.json").read_bytes())
        mixed = prefix + "repo:service:a"
        changed = list(record["sources"].items())
        changed.insert(2, (mixed, changed[0][1]))
        record["sources"] = dict(changed)
        store(archive / f"{key(record)}.json", record)
        store(self.pointer, {"revision": key(record)})
        (self.home / "local-a").write_bytes(b"changed")
        (self.home / "local-b").unlink()

        original = flow.sibling_worktree
        calls = 0

        def lookup(*args):
            nonlocal calls
            calls += 1
            if calls == 3:
                raise ValueError("The sibling binding changed before reading the second path.")
            return original(*args)

        with patch.object(flow, "sibling_worktree", side_effect=lookup):
            restored = json.loads(self.cli("restore"))
        self.assertEqual(calls, 3)
        self.assertEqual(restored["changed"], [names[1], mixed, names[2], names[3]])
