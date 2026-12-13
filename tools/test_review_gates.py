"""Installed worker trials using the actual adapters against in-memory provider responses."""
import base64
import hashlib
import hmac
import http.client
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
import zipfile

ROOT = Path(__file__).resolve().parents[1]
SKILLS = Path(".agents/skills")
SCRIPTS = SKILLS / "lens-flow/scripts"
MERGE = "c"*40
SECRET = "webhook-secret-for-local-tests-only"
REVIEWER = "aaaaaaaa-0000-0000-0000-000000000002"


# Only this test process supplies drivers and controlled HTTP transports.
DRIVER = """
import json, os
from pathlib import Path
assert "LENS_WEBHOOK_SECRET" not in os.environ and "LENS_REVIEW_TOKEN" not in os.environ
r = json.loads(Path("request.json").read_bytes())
data = dict(run=r["run"], role=r["role"], pair=r["pair"])
"""

CHECK = DRIVER + """
assert r["revision"] == r["pair"]["base" if r["role"]=="baseline" else "merge"]
Path("fixture").write_text("note saved")
value = Path("fixture").read_text()
Path("evidence.log").write_text(r["revision"]+" "+value)
print(json.dumps(dict(data, revision=r["revision"],
    results={"save-note":dict(passed=value=="note saved",entry="exercise save",downstream=value)})))
"""

REVIEW = DRIVER + """
import hashlib
for name, sha in r["hashes"].items():
    assert hashlib.sha256((Path("..") / name).read_bytes()).hexdigest()==sha
Path("evidence.log").write_text("Reviewed both notes and preserved input.")
print(json.dumps(dict(data, hashes=r["hashes"],accepted=True,reviewer="external reviewer",
                      finding="Both runs contain the original text.")))
"""

# Keep product imports ahead of the test fixture's own source path.
LISTENER = """
import sys, json
from pathlib import Path
sys.path.insert(0,str(Path(sys.argv[1]).resolve()))
import pr_worker, pr_providers
sys.path.insert(0,sys.argv[2])
import test_pr_providers as fixture
transport = fixture.GitHub() if sys.argv[3]=="github" else fixture.AzureDevOps()
provider_name=sys.argv[3]
key=sys.argv[4]
def mock(method, url, headers, body):
    if Path("drift").exists():
        if provider_name == "github":
            transport.pr["head"]["sha"] = fixture.NEW_HEAD
        else:
            transport.live_base = fixture.NEW_HEAD
    result = transport.response(method, url, headers, body)
    if method != "GET":
        with open("writes.jsonl", "a", encoding="utf-8") as f:
            print(json.dumps([method,url.split('?')[0],body]),file=f)
    return result
pr_providers._https = mock
sys.argv=["pr_worker.py","serve",key,"--port","0"]
pr_worker.main()
"""


class GateTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="lens gates ")
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name).resolve()
        self.home = self.base / "Home"
        self.home.mkdir()
        self.env = dict(os.environ, GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1",
                        PYTHONUTF8="1", PYTHONDONTWRITEBYTECODE="1")
        if hasattr(self, "package"):
            with zipfile.ZipFile(self.package) as z:
                z.extractall(self.home)
                for name in z.namelist():
                    self.assertEqual((self.home/name).read_bytes(), (ROOT/name).read_bytes())
                self.note("ZIP", len(z.namelist()), "installed files compared with source")
        else:
            shutil.copytree(ROOT / SKILLS, self.home / SKILLS, ignore=shutil.ignore_patterns("__pycache__"))
        self.repo = self.base / "project"
        self.git("init", "-q", str(self.home))
        self.git("init", "-q", "-b", "develop", str(self.repo))
        self.git("-C", str(self.repo), "-c", "user.name=Trial", "-c", "user.email=trial@localhost",
                 "commit", "-q", "--allow-empty", "-m", "base")
        (self.home / "validate.py").write_text(CHECK, encoding="utf8")
        (self.home / "review.py").write_text(REVIEW, encoding="utf8")

    def note(self, *args):
        if os.environ.get("LENS_PROOF_RUN"):
            print(*args, flush=True)

    def git(self, *args):
        subprocess.run(["git", *args], cwd=self.home, env=self.env, capture_output=True, check=True)

    def cli(self, script, *args, data=None, fails=False):
        result = subprocess.run([sys.executable, "-B", str(SCRIPTS/script), *args],
                                cwd=self.home, env=self.env, input=json.dumps(data) if data else None,
                                capture_output=True, text=True, encoding="utf8", timeout=40)
        self.assertEqual(bool(result.returncode), fails, result.stderr)
        self.assertNotIn("Traceback", result.stderr)
        if script == "setup_lens.py" and not fails:
            value=json.loads(result.stdout)
            self.note("$ setup_lens",args[0], value.get("status",""), value.get("message","").strip()[:160])
        if fails:
            self.note("refused", args[0], result.stderr.strip()[:135])
            return result.stderr
        return result.stdout

    def setup(self, *args, data=None):
        return json.loads(self.cli("setup_lens.py", *args, data=data))

    def prepare(self, provider, mode="approve"):
        self.provider = provider
        github = provider == "github"
        origin = "https://github.com/demo/fictional.git" if github else "https://dev.azure.com/org/Project/_git/Repo"
        self.git("-C", str(self.repo), "remote", "add", "origin", origin)
        draft = self.setup("scan", str(self.repo))
        key, = draft["selection"]
        self.assertIn("develop", draft["message"])
        choice = self.setup("set-trunk", draft["revision"], key, "develop")
        saved = self.setup("approve", choice["revision"])
        self.assertEqual(saved["prReview"], self.setup("pr-options")["repositories"])
        self.key = saved["prReview"][0]["id"]
        self.assertEqual(saved["prReview"][0]["trunk"], "develop")
        self.note("Setup Lens", provider, "approved trunk", saved["prReview"][0]["trunk"], self.key)
        self.settings = dict(provider=provider, repository="demo/fictional" if github else "org/Project/Repo",
                             checks=["CI@88" if github else "88"], reviewer="99" if github else REVIEWER,
                             scenarios=["save-note"], validator="validate.py", review="review.py",
                             mode=mode, protected=True, exclusiveMerger="101" if github else "b"*8+REVIEWER[8:])
        self.configure()

    def configure(self):
        plan = self.setup("pr-propose", self.key, "-", data=self.settings)
        self.assertEqual(plan["status"], "pending")
        saved = self.setup("pr-approve", self.key, plan["revision"])
        self.assertEqual(saved, self.setup("pr-verify", self.key))
        self.assertEqual(saved["config"]["mode"], self.settings["mode"])
        self.note("Profile reopened", saved["config"]["mode"], saved["events"])
        self.revision = saved["revision"]
        self.path, = self.home.glob(".lens/.setup/reviews/*")

    def listen(self):
        proc = subprocess.Popen([sys.executable, "-I", "-B", "-c", LISTENER, str(SCRIPTS),
                                 str(ROOT / "tools"), self.provider, self.key],
                                cwd=self.home, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                encoding="utf8", env=dict(self.env, LENS_WEBHOOK_SECRET=SECRET, LENS_REVIEW_TOKEN="dummy"))
        def cleanup():
            proc.terminate()
            proc.communicate(timeout=8)
        self.addCleanup(cleanup)
        row = proc.stdout.readline()
        if not row.startswith("{"):
            self.fail(row+proc.communicate(timeout=4)[0])
        self.port = json.loads(row)["listening"]
        self.listener = proc

    def post(self, delivery, *, valid=True, push=False, ci=False, expected=202):
        github = self.provider == "github"
        if github:
            payload = dict(repository=dict(full_name="demo/fictional"), action="opened", number=3,
                           ref="refs/heads/develop")
            if ci:
                payload.update(action="completed", check_run=dict(name="CI",app=dict(id=88)))
            body = json.dumps(payload).encode()
            headers = {"X-GitHub-Event": "check_run" if ci else "push" if push else "pull_request",
                       "X-GitHub-Delivery": delivery,
                       "X-Hub-Signature-256":"sha256="+hmac.new(SECRET.encode(),body,hashlib.sha256).hexdigest()}
        else:
            body = json.dumps(dict(eventType="git.push" if push else "git.pullrequest.created",id=delivery,
                                  resource=dict(pullRequestId=3,repository=dict(
                                      name="Repo",project=dict(name="Project"))))).encode()
            if ci:
                body = json.dumps(dict(eventType="build.complete", id=delivery,
                                       resource=dict(definition=dict(id=88),project=dict(name="Project")))).encode()
            headers = {"Authorization": "Basic "+base64.b64encode(("lens:"+SECRET).encode()).decode()}
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=6)
        try:
            conn.request("POST", "/lens/"+self.key, body, headers if valid else {})
            response = conn.getresponse()
            response.read()
            self.note("Webhook", self.provider, delivery, response.status)
            self.assertEqual(response.status, expected)
        finally:
            conn.close()

    def inspect(self, delivery):
        for _ in range(45):
            rows = self.cli("pr_worker.py", "inspect", self.key)
            for row in map(json.loads,rows.splitlines()):
                if row["delivery"] == delivery and row["state"] != "pending":
                    self.note("Event reopened", json.dumps(row))
                    return row["results"][0]
            time.sleep(0.1)
        self.fail("Timed out waiting for worker readback")

    def writes(self):
        log = self.home / "writes.jsonl"
        return [json.loads(s) for s in log.read_text("utf8").splitlines()] if log.exists() else []

    def exercise(self, provider):
        self.prepare(provider)
        endpoint = "https://hooks.example.test/lens/" + self.key
        plan = self.setup("pr-hook-plan", self.key, endpoint)
        self.assertEqual(plan["endpoint"], endpoint)
        self.assertEqual(plan["profileRevision"], self.revision)
        self.assertEqual(plan["delivery"], "test-required")
        self.assertEqual(plan["events"], self.setup("pr-verify", self.key)["events"])
        self.note("Hook plan", plan["events"], "delivery", plan["delivery"])
        self.cli("setup_lens.py", "pr-hook-install", self.key, "stale", fails=True)
        self.cli("setup_lens.py", "pr-hook-verify", self.key, fails=True)
        self.listen()
        self.post("bad", valid=False, expected=400)
        self.assertFalse(self.writes())
        self.post("creation")
        result = self.inspect("creation")
        self.assertEqual(result["state"], "approved", self.writes())
        def verify(merge=MERGE, fails=False):
            return self.cli("pr_worker.py", "verify", self.key, "--pr", "3", "--merge", merge, fails=fails)
        self.assertEqual(json.loads(verify()), result)
        self.note("Live verifier confirmed exact merge", MERGE)
        verify("d"*40, fails=True)
        writes = self.writes()
        self.note("Provider writes", [(w[0],w[1].split("/")[-1],w[2].get("vote",w[2].get("state",w[2].get("event")))) for w in writes])
        self.assertTrue(any(w[2].get("vote")==10 or w[2].get("event")=="APPROVE" for w in writes))
        self.assertFalse(any("/merge" in w[1] for w in writes))
        self.post("creation")
        self.post("trunk", push=True)
        self.assertEqual(self.inspect("trunk"), result)
        self.assertEqual(writes,self.writes())
        manifest, = (self.path/"runs").glob("*/manifest.json")
        self.assertEqual(hashlib.sha256(manifest.read_bytes()).hexdigest(),result["proof"])
        data = json.loads(manifest.read_bytes())
        for name,sha in data["files"].items():
            self.assertEqual(hashlib.sha256((manifest.parent/name).read_bytes()).hexdigest(),sha)
        self.note("Reopened",len(data["files"]),"artifacts, digest",result["proof"],"duplicate caused no write")
        (manifest.parent/"candidate/evidence.log").unlink()
        verify(fails=True)
        self.post("lost-raw", push=True)
        self.assertEqual(self.inspect("lost-raw")["state"],"held")
        self.assertTrue(any(w[2].get("vote")==0 or w[1].endswith("/dismissals") for w in self.writes()))
        self.note("Lost evidence blocked and owned vote withdrawn.")


    def test_offline_worker_cannot_confirm_green(self):
        self.prepare("github")
        self.listen()
        self.post("live")
        result = self.inspect("live")
        verify = ("pr_worker.py", "verify", self.key, "--pr", "3", "--merge", MERGE)
        self.assertEqual(json.loads(self.cli(*verify)), result)
        writes = self.writes()
        self.listener.terminate()
        self.listener.wait(timeout=8)
        self.cli(*verify, fails=True)
        self.assertEqual(self.writes(), writes)
        self.assertEqual(self.inspect("live"), result)
        self.note("Fresh live verification blocked with a cached green record and the listener stopped.")

    def test_github(self):
        self.exercise("github")

    def test_ado(self):
        self.exercise("ado")

    def drift(self, provider):
        self.prepare(provider)
        self.listen()
        self.post("build", ci=True)
        result = self.inspect("build")
        self.assertEqual(result["state"], "approved")
        verify = ("pr_worker.py", "verify", self.key, "--pr", "3", "--merge", MERGE)
        self.assertEqual(json.loads(self.cli(*verify)), result)
        (self.home / "drift").touch()
        self.note(provider, "moved", "source" if provider == "github" else "target", "before the next event")
        self.cli(*verify, fails=True)
        self.post("changed", push=True)
        self.assertEqual(self.inspect("changed")["state"], "held")
        self.assertTrue(any(w[2].get("vote")==0 or w[1].endswith("/dismissals") for w in self.writes()))
        self.note(provider, "stale approval withdrawn after drift")

    def test_github_source_drift(self):
        self.drift("github")

    def test_ado_target_drift(self):
        self.drift("ado")

    def test_review_hold(self):
        self.prepare("github")
        (self.home/"review.py").write_text(REVIEW.replace("accepted=True", "accepted=False"), encoding="utf8")
        self.configure()
        self.listen()
        self.post("review")
        self.assertEqual(self.inspect("review")["state"],"held")
        self.post("repeat",ci=True)
        self.assertEqual(self.inspect("repeat")["state"],"held")
        self.assertEqual(len(list((self.path / "runs").glob("*/hold.json"))), 1)
        self.assertEqual(self.writes(),[])

    def test_observe_and_profile_change(self):
        self.prepare("github","observe")
        self.listen()
        self.post("trial")
        self.assertEqual(self.inspect("trial")["state"],"observed")
        self.assertEqual(self.writes(),[])
        (self.home/"review.py").write_text(REVIEW+"\n",encoding="utf8")
        self.cli("setup_lens.py","pr-verify",self.key,fails=True)
        self.post("edited", expected=503)
        self.assertNotIn("edited", self.cli("pr_worker.py","inspect",self.key))
        self.assertEqual(self.writes(),[])
        self.assertEqual(self.setup("pr-pause",self.key,self.revision)["status"],"paused")
        self.post("paused", expected=503)
        self.cli("setup_lens.py","pr-verify",self.key,fails=True)

    def test_profile_guards(self):
        self.prepare("ado")
        for change in (dict(repository="org/Project/Other"), dict(protected=False), dict(exclusiveMerger=REVIEWER), dict(exclusiveMerger=None), dict(reviewer="any"),
                       dict(token="not-a-secret"),dict(review="validate.py"),dict(checks=[])):
            self.cli("setup_lens.py","pr-propose",self.key,"-",data=dict(self.settings,**change),fails=True)
        self.assertEqual(self.setup("pr-verify",self.key)["revision"],self.revision)
        dependency = self.home / SCRIPTS / "inventory.py"
        dependency.write_bytes(dependency.read_bytes() + b"\n")
        reason = self.cli("setup_lens.py","pr-verify",self.key,fails=True)
        self.assertIn("worker or trusted driver changed", reason)

    def test_runtime_proof_is_scoped_to_a_deployment_and_trigger(self):
        def flow(action,*args, fails=False):
            output=self.cli("flow.py",action,"field-test",*args,fails=fails)
            if not fails and action in ("stages","record-release"):
                stage = json.loads(output)
                deployment=stage["deployment"]
                self.note(action,"local",stage["local"],"PR",stage["pullRequest"],"deployment",
                          deployment["deployment"] if isinstance(deployment,dict) else deployment,
                          "runtime",sorted(stage["production"]) if isinstance(stage["production"],dict)
                          else stage["production"])
                return stage
        scope = ("--journey","export")
        flow("start","--topic","Release","--goal","Verify the scheduled export")
        flow("note","user","idea","Inspect the export target.")
        flow("plan","--outcome","Observe export","--question","Which run?")
        flow("journey","export","--decision","d1","--outcome","Verify export")
        j=self.home/".lens/field-test/journeys/export"
        (j/"evidence").mkdir()
        self.assertEqual(flow("stages",*scope)["production"],"unconfirmed")

        def record(label,kind,activation="first",trigger=None,*,fail=False,alter=False,reviewer="Kim",run=None,topic="field-test"):
            row=dict(topic=topic,journey="export",repository="trial",target="exporter",kind=kind,revision=MERGE,environment="production",deployment=activation,
                     observed="2025-02-02T12:00:00+00:00")
            if trigger:
                row.update(trigger=trigger,outcome="passed",run=run or label)
            witness=dict(row,source="Isolated provider readback",downstream="Observed release "+label)
            if alter:
                witness.update(trigger="manual")
            raw=json.dumps(witness).encode()
            name="evidence/"+label+".json"
            (j/name).write_bytes(raw)
            row.update(observer="Alex",reviewer=reviewer,finding="Reopened the named environment.",
                       capture=dict(path=name,sha256=hashlib.sha256(raw).hexdigest()))
            manifest="evidence/"+label+"-record.json"
            (j/manifest).write_text(json.dumps(row),encoding="utf8")
            return flow("record-release",*scope,manifest,fails=fail)

        record("other-topic","deploy",fail=True,topic="foreign")
        record("early","runtime",trigger="manual",fail=True)
        record("self","deploy",fail=True,reviewer="Alex")
        self.assertEqual(record("activation","deploy")["production"],"unconfirmed")
        record("foreign","runtime","other",trigger="scheduled",fail=True)
        record("mislabeled","runtime",trigger="scheduled",alter=True,fail=True)
        record("on-demand","runtime",trigger="manual")
        self.assertEqual(set(flow("stages",*scope)["production"]),{"manual"})
        record("reuse","runtime",trigger="scheduled",run="on-demand",fail=True)
        record("overnight","runtime",trigger="scheduled")
        reopened=flow("stages",*scope)
        self.assertEqual(set(reopened["production"]),{"manual","scheduled"})
        self.assertEqual(reopened["local"],"open")
        self.assertEqual(reopened["pullRequest"],"unchecked")
        record("revert","rollback","second")
        record("reuse-after-rollback","runtime","second",trigger="manual",run="overnight",fail=True)
        self.assertEqual(flow("stages",*scope)["production"],"unconfirmed")
        (j/"evidence/on-demand.json").write_text("changed",encoding="utf8")
        flow("stages",*scope,fails=True)
