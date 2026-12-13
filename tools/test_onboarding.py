"""Exercise remote setup through the CLI with real, disposable Git repositories."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


SCRIPTS = Path(__file__).resolve().parents[1] / ".agents/skills/lens-flow/scripts"
CLI = SCRIPTS / "setup_lens.py"
FAKE_TRANSPORT = r"""
import json, os, runpy, subprocess, sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
import remotes
log, repository, mode, target = sys.argv[2:6]
install = remotes.install_clone
run = subprocess.run
def transport(argv, *args, **kwargs):
    if argv[0] != 'git' or 'clone' not in argv:
        return run(argv, *args, **kwargs)
    assert argv[:6] == ['git', '-c', 'http.followRedirects=false', 'clone', '--quiet', '--template=']
    options = argv[6:-3]
    assert not options or len(options) == 2 and options[0] == '--branch'
    assert argv[-3] == '--'
    assert kwargs['env']['GIT_ALLOW_PROTOCOL'] == 'https:ssh'
    url, destination = argv[-2:]
    destination = Path(destination)
    with open(log, 'a', encoding='utf8') as stream:
        stream.write(json.dumps([url, str(destination)]) + '\n')
    if mode == 'fail':
        destination.mkdir()
        (destination / 'partial').write_text('discard')
        return subprocess.CompletedProcess(argv, 1, stderr=b'Transport may print sensitive details.')
    result = run(['git', 'clone', '--no-local', '--quiet', *options, '--', repository, str(destination)], check=True)
    run(['git', '-C', str(destination), 'remote', 'set-url', 'origin', url], check=True)
    if mode == 'conflict':
        Path(target).mkdir()
        (Path(target) / 'other.txt').write_text('preserve')
    return result
def move(source, destination):
    if mode == 'before-install':
        os._exit(82)
    install(source, destination)
    if mode == 'interrupt':
        os._exit(81)
subprocess.run = transport
remotes.install_clone = move
sys.argv = sys.argv[6:]
runpy.run_path(sys.argv[0], run_name='__main__')
"""


class OnboardingTest(unittest.TestCase):
    reuse_url = "https://example.invalid/group/current.git"
    clone_url = "ssh://git@example.invalid/group/next.git"

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.home = self.root / "home"
        self.fixture = self.root / "fixture"
        self.log = self.root / "clones.jsonl"
        self.destination = self.root / "next"
        self.map = self.home / "lens-repositories.json"
        self.env = dict(os.environ, GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull)
        self.git(self.root, "init", "-q", str(self.home))
        self.git(self.root, "init", "-q", "-b", "main", str(self.fixture))
        (self.fixture / "hello.txt").write_text("Hello from the fixture.", encoding="utf-8")
        self.git(self.fixture, "add", "hello.txt")
        self.git(self.fixture, "-c", "user.name=Setup Test", "-c", "user.email=setup@example.invalid",
                 "commit", "-qm", "Initial")

    def git(self, cwd, *args):
        return subprocess.check_output(["git", *args], cwd=cwd, env=self.env, text=True)

    def command(self, *args, data=None, mode="success", code=0):
        proc = subprocess.run(
            [sys.executable, "-B", "-c", FAKE_TRANSPORT, str(SCRIPTS), str(self.log), str(self.fixture), mode,
             str(self.destination), str(CLI), *args],
            input=None if data is None else json.dumps(data), cwd=self.home,
            capture_output=True, encoding="utf-8", env=self.env,
        )
        self.assertEqual(proc.returncode, code, proc)
        if code:
            self.assertFalse(proc.stdout)
            return proc.stderr
        return json.loads(proc.stdout)

    def draft(self, url=None, destination=None, **sources):
        return self.command("sources", "-", data={
            **sources, "remotes": [{"url": url or self.clone_url,
                                    "destination": str(destination or self.destination)}],
        })

    def calls(self):
        if not self.log.exists():
            return []
        return [json.loads(line) for line in self.log.read_text(encoding="utf-8").splitlines()]

    def test_reuse_and_clone_only_after_current_selection(self):
        existing = self.root / "existing"
        self.git(self.root, "clone", "-q", "--no-local", str(self.fixture), str(existing))
        self.git(existing, "remote", "set-url", "origin", self.reuse_url.removesuffix(".git"))
        original = self.git(existing, "rev-parse", "HEAD")
        unused = self.root / "unused"
        draft = self.command("sources", "-", data={"paths": [str(existing)], "remotes": [
            {"url": self.reuse_url, "destination": str(unused)},
            {"url": self.clone_url, "destination": str(self.destination)},
        ]})
        self.assertIn(f"Reuse {existing} for {self.reuse_url}", draft["message"])
        self.assertIn(f"Clone {self.clone_url} to {self.destination}", draft["message"])
        selection = {str(existing): ["One", "Two"], str(self.destination): ["Two"]}
        revised = self.command("select", draft["revision"], "-", data=selection)
        self.assertIn("Stale approval", self.command("approve", draft["revision"], code=1))
        self.assertEqual(self.calls(), [])
        self.assertFalse(self.map.exists())
        self.assertFalse(self.destination.exists())
        self.assertFalse(unused.exists())

        self.command("approve", revised["revision"])
        self.assertEqual(self.command("verify")["selection"], selection)
        ((url, staged),) = self.calls()
        self.assertEqual(url, self.clone_url)
        self.assertEqual(Path(staged).parent.parent, self.destination.parent)
        self.assertFalse(Path(staged).exists())
        self.assertFalse(unused.exists())
        self.assertEqual(self.git(existing, "rev-parse", "HEAD"), original)
        self.assertEqual(self.git(existing, "remote", "get-url", "origin").strip(),
                         self.reuse_url.removesuffix(".git"))
        self.assertEqual(self.git(self.destination, "remote", "get-url", "origin").strip(), self.clone_url)
        self.assertEqual((self.destination / "hello.txt").read_text(encoding="utf-8"),
                         "Hello from the fixture.")
        raw_map = self.map.read_text(encoding="utf-8")
        self.assertNotIn(self.clone_url, raw_map)
        self.assertNotIn(str(self.root), raw_map)
        persisted = json.loads(raw_map)
        self.assertEqual([row["name"] for row in persisted["repositories"]], ["existing", "next"])
        self.assertEqual([list(map(persisted["products"].get, row["products"]))
                          for row in persisted["repositories"]], [["One", "Two"], ["Two"]])
        bound, = (self.home / ".lens/.setup").glob("*.json")
        self.assertCountEqual([item["path"] for item in json.loads(bound.read_bytes()).values()],
                              [str(existing), str(self.destination)])
        followup = self.draft(destination=unused)
        self.assertEqual(list(followup["selection"]), [str(self.destination)])
        self.assertEqual(len(self.calls()), 1)

    def test_failed_clone_and_verified_retry(self):
        draft = self.draft()
        error = self.command("approve", draft["revision"], mode="fail", code=1)
        self.assertIn("clone failed", error)
        self.assertNotIn("sensitive details", error)
        self.assertFalse(self.destination.exists())
        self.assertFalse(self.map.exists())
        self.assertFalse(list(self.root.glob(".lens-clone-*")))
        self.assertEqual(self.command("show")["status"], "saving")
        self.command("resume")
        self.assertEqual(self.command("verify")["status"], "saved")
        self.assertEqual(len(self.calls()), 2)

    def test_clone_trunk_mismatch_requires_fresh_approval_for_an_explicit_branch(self):
        self.git(self.fixture, "branch", "-m", "development")
        draft = self.draft()
        self.assertEqual(draft["trunks"][str(self.destination)]["branch"], "main")
        error = self.command("approve", draft["revision"], code=1)
        self.assertIn("selected working trunk main is unavailable", error)
        self.assertFalse(self.destination.exists())
        self.assertFalse(self.map.exists())
        self.assertFalse(list(self.root.glob(".lens-clone-*")))

        # The advertised default still differs from the explicitly chosen trunk.
        self.git(self.fixture, "branch", "integration/stable")
        self.command("restart", draft["revision"])
        fresh = self.draft()
        selected = self.command("set-trunk", fresh["revision"], str(self.destination), "integration/stable")
        self.assertEqual(len(self.calls()), 1)
        result = self.command("approve", selected["revision"])
        self.assertEqual(result["status"], "saved")
        self.assertEqual(self.git(self.destination, "branch", "--show-current").strip(), "integration/stable")
        self.assertEqual(json.loads(self.map.read_bytes())["repositories"][0]["trunk"], "integration/stable")
        self.assertEqual({self.git(self.fixture, "rev-parse", "integration/stable").strip()},
                         {row["revision"] for row in result["wiki"]["pending"]})

    def test_interruption_after_verified_clone_does_not_retry_transport(self):
        draft = self.draft()
        self.command("approve", draft["revision"], mode="interrupt", code=81)
        self.assertTrue(self.destination.is_dir())
        self.assertFalse(self.map.exists())
        self.command("resume")
        self.assertEqual(self.command("verify")["status"], "saved")
        self.assertEqual(len(self.calls()), 1)

    def test_interruption_before_install_reuses_verified_staging(self):
        draft = self.draft()
        self.command("approve", draft["revision"], mode="before-install", code=82)
        self.assertFalse(self.destination.exists())
        (_, staging), = self.calls()
        self.assertTrue(Path(staging).is_dir())
        self.assertFalse(self.map.exists())
        self.command("resume")
        self.assertEqual(self.command("verify")["status"], "saved")
        self.assertFalse(Path(staging).parent.exists())
        self.assertEqual(len(self.calls()), 1)

    def test_changed_staged_refs_and_files_block_recovery(self):
        draft = self.draft()
        self.command("approve", draft["revision"], mode="before-install", code=82)
        (_, staging), = self.calls()
        checkout = Path(staging)
        head = checkout / ".git" / self.git(checkout, "symbolic-ref", "HEAD").strip()
        head.unlink(missing_ok=True)
        (checkout / ".git/packed-refs").unlink(missing_ok=True)
        (checkout / "hello.txt").write_text("An unapproved change.", encoding="utf-8")
        self.assertIn("staged checkout changed", self.command("resume", code=1))
        self.assertFalse(self.map.exists())
        self.assertFalse(self.destination.exists())
        self.assertEqual((checkout / "hello.txt").read_text(encoding="utf-8"), "An unapproved change.")
        self.assertEqual(len(self.calls()), 1)

    def test_changed_installed_files_block_recovery(self):
        draft = self.draft()
        self.command("approve", draft["revision"], mode="interrupt", code=81)
        (self.destination / "hello.txt").write_text("An unapproved change.", encoding="utf-8")
        self.assertIn("cloned checkout changed", self.command("resume", code=1))
        self.assertFalse(self.map.exists())
        self.assertEqual((self.destination / "hello.txt").read_text(encoding="utf-8"), "An unapproved change.")
        self.assertEqual(len(self.calls()), 1)

    def test_empty_clone_is_valid(self):
        empty = self.root / "empty"
        self.git(self.root, "init", "-q", "-b", "main", str(empty))
        self.fixture = empty
        self.command("approve", self.draft()["revision"])
        self.assertEqual(self.command("verify")["status"], "saved")
        self.assertEqual(list(self.destination.iterdir()), [self.destination / ".git"])

    def test_ssh_reuse_preserves_login_and_absolute_path(self):
        existing = self.root / "existing"
        self.git(self.root, "init", "-q", str(existing))
        self.git(existing, "remote", "add", "origin", "alice@example.invalid:repo.git")
        for remote in ("ssh://bob@example.invalid/repo.git", "bob@example.invalid:repo.git",
                       "ssh://alice@example.invalid/repo.git", "https://example.invalid/repo.git"):
            with self.subTest(remote=remote):
                draft = self.draft(remote, paths=[str(existing)])
                self.assertIn(f"Clone {remote} to {self.destination}", draft["message"])
                self.assertNotIn(f"Reuse {existing} for {remote}", draft["message"])
        self.git(existing, "remote", "set-url", "origin", "alice@example.invalid:/repo.git")
        absolute = "ssh://alice@example.invalid/repo.git"
        self.assertEqual(self.draft(absolute, paths=[str(existing)])["selection"], {str(existing): ["existing"]})
        self.assertEqual(self.calls(), [])

    def test_https_ipv6_address_does_not_collide_with_port(self):
        existing = self.root / "existing"
        self.git(self.root, "init", "-q", str(existing))
        self.git(existing, "remote", "add", "origin", "https://[2001:db8::1]:443/repo.git")
        remote = "https://[2001:db8::1:443]/repo.git"
        draft = self.draft(remote, paths=[str(existing)])
        self.assertIn(f"Clone {remote} to {self.destination}", draft["message"])
        self.assertEqual(self.calls(), [])

    def test_clone_does_not_dirty_an_excluded_source_checkout(self):
        sandbox = self.root / "sandbox"
        self.git(self.root, "init", "-q", str(sandbox))
        parent = sandbox / "subdir"
        parent.mkdir()
        error = self.command("sources", "-", data={"folders": [str(self.root)], "remotes": [
            {"url": self.clone_url, "destination": str(parent / "next")},
        ]}, code=1)
        self.assertIn("outside existing source checkouts", error)
        self.assertEqual(self.calls(), [])
        self.assertFalse((parent / "next").exists())

    def test_changed_destination_is_preserved_before_or_during_clone(self):
        draft = self.draft()
        self.destination.mkdir()
        self.assertIn("destination changed", self.command("approve", draft["revision"], code=1))
        self.assertEqual(self.calls(), [])
        self.destination.rmdir()
        self.assertIn("destination changed", self.command("approve", draft["revision"], mode="conflict", code=1))
        self.assertEqual((self.destination / "other.txt").read_text(encoding="utf-8"), "preserve")
        self.assertFalse(self.map.exists())
        self.assertEqual(len(self.calls()), 1)
        self.assertIn("destination changed", self.command("resume", code=1))
        self.assertEqual(len(self.calls()), 1)
        self.assertFalse(list(self.root.glob(".lens-clone-*")))

    def test_conflicting_map_rejects_current_approval_without_transport(self):
        draft = self.draft()
        other = self.command("--topic", "other", "empty")
        self.command("--topic", "other", "approve", other["revision"])
        self.assertIn("Stale map", self.command("approve", draft["revision"], code=1))
        self.assertEqual(self.calls(), [])
        self.assertFalse(self.destination.exists())

    def test_different_checkouts_of_same_remote_are_alternatives(self):
        alternatives = [self.root / name for name in ("first", "second")]
        for path in alternatives:
            self.git(self.root, "init", "-q", str(path))
            self.git(path, "remote", "add", "origin", self.reuse_url)
        draft = self.draft(self.reuse_url, paths=list(map(str, alternatives)))
        self.assertEqual(draft["selection"], {})
        self.assertEqual(draft["excluded"], list(map(str, alternatives)))
        self.assertIn("choose one", draft["message"])
        self.command("select", draft["revision"], "-", data={str(path): ["One"] for path in alternatives}, code=1)
        edited = self.command("select", draft["revision"], "-", data={str(alternatives[1]): ["One", "Two"]})
        self.command("approve", edited["revision"])
        self.assertEqual(self.calls(), [])
        self.assertFalse(self.destination.exists())

    def test_bad_sources_do_not_replace_an_existing_draft(self):
        previous = self.command("empty")
        secret = "very-private-token"
        for remote in (f"https://{secret}@example.invalid/repo", f"https://example.invalid/repo?token={secret}",
                       "ext::ssh bad", "file:///ignored", "-x"):
            with self.subTest(remote=remote.split(":")[0]):
                error = self.command("sources", "-", data={"remotes": [{
                    "url": remote, "destination": str(self.destination),
                }]}, code=1)
                self.assertNotIn(secret, error)
                self.assertIn("credential-free", error)
                self.assertEqual(self.command("show")["revision"], previous["revision"])
        for relative in ("next", str(self.home / ".lens/next")):
            self.command("sources", "-", data={"remotes": [
                {"url": self.clone_url, "destination": relative},
            ]}, code=1)
        self.assertEqual(self.calls(), [])
        self.assertEqual(self.command("show")["revision"], previous["revision"])
        self.assertFalse(any(secret in path.read_text(encoding="utf-8")
                             for path in (self.home / ".lens").rglob("*.json")))


if __name__ == "__main__":
    unittest.main()
