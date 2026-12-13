"""Contract tests exercise both provider adapters through an in-memory REST service."""

import sys
import unittest
from pathlib import Path
from urllib.parse import parse_qs, urlsplit


SCRIPTS = Path(__file__).resolve().parents[1] / ".agents" / "skills" / "lens-flow" / "scripts"
sys.path.insert(0, str(SCRIPTS))
from pr_providers import ADO_CONTEXT, CONTEXT, Provider, ProviderError  # noqa: E402


HEAD = "a" * 40
BASE = "b" * 40
MERGE = "c" * 40
NEW_HEAD = "d" * 40
PROOF = "e" * 64
AUTHOR = "aaaaaaaa-0000-0000-0000-000000000001"
REVIEWER = "aaaaaaaa-0000-0000-0000-000000000002"
REPOSITORY = "aaaaaaaa-0000-0000-0000-000000000003"


class GitHub:
    def __init__(self):
        self.repo = {"full_name": "demo/fictional"}
        self.pr = {
            "number": 3, "state": "open", "draft": False, "mergeable": True,
            "merge_commit_sha": MERGE, "auto_merge": None, "user": {"id": 12},
            "head": {"sha": HEAD, "ref": "feature", "repo": self.repo},
            "base": {"sha": BASE, "ref": "develop", "repo": self.repo},
        }
        self.parents = [BASE, HEAD]
        self.checks = [{
            "id": 50_000_000_000, "name": "CI", "app": {"id": 88}, "head_sha": MERGE,
            "status": "completed", "conclusion": "success",
        }]
        self.auth = 99
        self.writes = []
        self.reviews = []
        self.statuses = []
        self.drift_on_approval = False

    def provider(self):
        return Provider({
            "provider": "github", "repository": "demo/fictional", "trunk": "develop",
            "reviewer": "99", "checks": ["CI@88"],
        }, "dummy", transport=self.response)

    def response(self, method, url, headers, body):
        route = urlsplit(url)
        assert route.netloc == "api.github.com" and route.scheme == "https"
        assert headers["Authorization"] == "Bearer dummy"
        path = route.path.removeprefix("/repos/demo/fictional")
        query = parse_qs(route.query)
        if method != "GET":
            self.writes.append((method, path, body))
        if method == "GET" and path == "/user":
            return {"id": self.auth}, {}
        if method == "GET" and path == "/pulls":
            assert query["base"] == ["develop"] and query["state"] == ["open"]
            return [self.pr], {}
        if method == "GET" and path == "/pulls/3":
            return self.pr, {}
        if method == "GET" and path == "/git/ref/heads/develop":
            return {"ref": "refs/heads/develop", "object": {"sha": BASE}}, {}
        if method == "GET" and path == "/git/ref/heads/feature":
            return {"ref": "refs/heads/feature", "object": {"sha": self.pr["head"]["sha"]}}, {}
        if method == "GET" and path == f"/git/commits/{MERGE}":
            return {"sha": MERGE, "parents": [{"sha": sha} for sha in self.parents]}, {}
        if method == "GET" and path == f"/commits/{MERGE}/check-runs":
            return {"check_runs": self.checks}, {}
        if method == "GET" and path == f"/commits/{MERGE}/statuses":
            return self.statuses, {}
        if method == "GET" and path == "/pulls/3/reviews":
            return self.reviews, {}
        if method == "POST" and path == "/pulls/3/reviews":
            assert body["event"] == "APPROVE" and body["commit_id"] == HEAD
            row = dict(body, id=90_000_000_000, user={"id": 99}, state="APPROVED")
            self.reviews.append(row)
            if self.drift_on_approval:
                self.pr["head"]["sha"] = NEW_HEAD
            return row, {}
        if method == "PUT" and path == "/pulls/3/reviews/90000000000/dismissals":
            assert body["event"] == "DISMISS"
            self.reviews[-1]["state"] = "DISMISSED"
            return self.reviews[-1], {}
        if method == "POST" and path == f"/statuses/{MERGE}":
            assert body["context"] == CONTEXT
            row = dict(body, creator={"id": 99})
            self.statuses.insert(0, row)
            return row, {}
        raise AssertionError((method, path, query))


class AzureDevOps:
    def __init__(self):
        self.pr = {
            "pullRequestId": 3, "status": "active", "isDraft": False,
            "repository": {"id": REPOSITORY, "name": "Repo", "project": {"name": "Project"}},
            "targetRefName": "refs/heads/develop", "sourceRefName": "refs/heads/feature",
            "createdBy": {"id": AUTHOR}, "mergeStatus": "succeeded", "supportsIterations": True,
            "lastMergeSourceCommit": {"commitId": HEAD}, "lastMergeTargetCommit": {"commitId": BASE},
            "lastMergeCommit": {"commitId": MERGE}, "reviewers": [{"id": AUTHOR, "vote": 5}],
        }
        self.build = {
            "definition": {"id": 88}, "repository": {"id": REPOSITORY}, "sourceVersion": MERGE,
            "sourceBranch": "refs/pull/3/merge", "reason": "pullRequest",
            "status": "completed", "result": "succeeded",
        }
        self.statuses = []
        self.writes = []
        self.live_base = BASE
        self.live_head = HEAD
        self.iteration = 1
        self.drift_on_vote = False
        self.drift_on_success = False
        self.reject_withdrawal = False

    def provider(self):
        return Provider({
            "provider": "ado", "repository": "org/Project/Repo", "trunk": "develop",
            "reviewer": REVIEWER, "checks": ["88"],
        }, "dummy", transport=self.response)

    def response(self, method, url, headers, body):
        route = urlsplit(url)
        assert route.netloc == "dev.azure.com" and route.scheme == "https"
        assert headers["Authorization"] == "Basic OmR1bW15"
        path = route.path
        query = parse_qs(route.query)
        if method != "GET":
            self.writes.append((method, path, body))
        if method == "GET" and path == "/org/_apis/connectionData":
            return {"authenticatedUser": {"id": REVIEWER}, "authorizedUser": {"id": REVIEWER}}, {}
        if method == "GET" and path == "/org/Project/_apis/build/builds":
            assert query["definitions"] == ["88"] and query["branchName"] == ["refs/pull/3/merge"]
            assert query["repositoryId"] == [REPOSITORY] and query["$top"] == ["1"]
            return {"value": [self.build]}, {}
        path = path.removeprefix("/org/Project/_apis/git/repositories/Repo")
        if method == "GET" and path == "/pullRequests":
            assert query["searchCriteria.targetRefName"] == ["refs/heads/develop"]
            return {"value": [self.pr]}, {}
        if method == "GET" and path == "/pullRequests/3":
            return self.pr, {}
        if method == "GET" and path == "/pullRequests/3/iterations":
            return {"value": [{"id": self.iteration, "sourceRefCommit": {"commitId": self.live_head}}]}, {}
        if method == "GET" and path == "/refs":
            filter_name = query["filter"][0]
            sha = self.live_base if filter_name == "heads/develop" else self.live_head
            return {"value": [{"name": f"refs/{filter_name}", "objectId": sha}]}, {}
        if method == "GET" and path == f"/commits/{MERGE}":
            return {"commitId": MERGE, "parents": [BASE, HEAD]}, {}
        if method == "GET" and path == "/pullRequests/3/statuses":
            return {"value": self.statuses}, {}
        if method == "POST" and path == "/pullRequests/3/iterations/1/statuses":
            assert body["context"] == ADO_CONTEXT
            # Model upsert semantics, so overwriting the last marker can lose it.
            row = dict(body, id=len(self.writes), iterationId=1, createdBy={"id": REVIEWER})
            self.statuses[:] = [row]
            if body["state"] == "succeeded" and self.drift_on_success:
                self.live_base = NEW_HEAD
            return row, {}
        if method == "PUT" and path == f"/pullRequests/3/reviewers/{REVIEWER}":
            assert body["id"] == REVIEWER and body["vote"] in (0, 10)
            if self.reject_withdrawal and body["vote"] == 0:
                raise ProviderError("Provider returned HTTP 403")
            self.pr["reviewers"][1:] = [body]
            if body["vote"] == 10 and self.drift_on_vote:
                self.live_base = NEW_HEAD
            return body, {}
        raise AssertionError((method, path, query))


class ProviderTests(unittest.TestCase):
    def test_both_publish_with_readback_then_reset_idempotently(self):
        for api in (GitHub(), AzureDevOps()):
            with self.subTest(provider=type(api).__name__):
                provider = api.provider()
                self.assertEqual(provider.open_prs(), [3])
                state = provider.snapshot(3)
                self.assertTrue(state["eligible"] and state["ci"])
                self.assertEqual((state["head"], state["base"], state["merge"]), (HEAD, BASE, MERGE))
                result = provider.publish(3, state, PROOF)
                self.assertEqual(result["proof"], PROOF)
                self.assertTrue(result["approved"] and result["managed"])
                before = len(api.writes)
                self.assertEqual(provider.publish(3, state, PROOF)["proof"], PROOF)
                self.assertEqual(len(api.writes), before)
                provider.reset(3)
                result = provider.snapshot(3)
                self.assertFalse(result["approved"] or result["managed"])
                self.assertEqual(result["proof"], "")
                before = len(api.writes)
                provider.reset(3)
                self.assertEqual(len(api.writes), before)

    def test_github_wrong_scope_or_reviewer_cannot_write(self):
        api = GitHub()
        provider = api.provider()
        state = provider.snapshot(3)
        api.pr["base"]["repo"] = {"full_name": "another/repo"}
        with self.assertRaisesRegex(ProviderError, "selected repository"):
            provider.publish(3, state, PROOF)
        api.auth = 12
        with self.assertRaisesRegex(ProviderError, "configured dedicated reviewer"):
            provider.reset(3)
        self.assertEqual(api.writes, [])

    def test_github_requires_pinned_and_latest_exact_candidate_check(self):
        api = GitHub()
        provider = api.provider()
        good = api.checks[0].copy()
        api.checks[0]["app"] = {"id": 888}
        self.assertFalse(provider.snapshot(3)["ci"])
        api.checks[:] = [good, dict(good, id=60_000_000_000, status="in_progress", conclusion=None)]
        self.assertFalse(provider.snapshot(3)["ci"])
        api.checks[:] = [dict(good, head_sha=HEAD)]
        self.assertFalse(provider.snapshot(3)["ci"])
        api.checks[:] = [good]
        api.parents.reverse()
        self.assertFalse(provider.snapshot(3)["eligible"])
        self.assertEqual(api.writes, [])

    def test_github_drift_after_review_dismisses_only_lens_vote(self):
        api = GitHub()
        provider = api.provider()
        state = provider.snapshot(3)
        api.reviews.append({"id": 17, "user": {"id": 12}, "state": "APPROVED"})
        api.drift_on_approval = True
        with self.assertRaisesRegex(ProviderError, "changed"):
            provider.publish(3, state, PROOF)
        self.assertEqual([row["state"] for row in api.reviews], ["APPROVED", "DISMISSED"])
        self.assertEqual(api.statuses[0]["state"], "pending")

    def test_github_never_overwrites_foreign_context(self):
        api = GitHub()
        provider = api.provider()
        state = provider.snapshot(3)
        api.statuses.append({"context": CONTEXT, "creator": {"id": 10}, "state": "success"})
        with self.assertRaisesRegex(ProviderError, "changed"):
            provider.publish(3, state, PROOF)
        provider.reset(3)
        self.assertEqual(api.writes, [])

    def test_github_trunk_drift_after_success_invalidates_old_merge_status(self):
        class DriftingGitHub(GitHub):
            def response(self, method, url, headers, body):
                result = super().response(method, url, headers, body)
                if method == "POST" and "/statuses/" in url and body["state"] == "success":
                    self.pr["base"]["sha"] = NEW_HEAD
                return result

        api = DriftingGitHub()
        provider = api.provider()
        with self.assertRaisesRegex(ProviderError, "did not read back"):
            provider.publish(3, provider.snapshot(3), PROOF)
        self.assertEqual(api.statuses[0]["state"], "pending")
        self.assertEqual(api.reviews[0]["state"], "DISMISSED")

    def test_github_uses_dismissed_review_to_invalidate_stale_success(self):
        api = GitHub()
        provider = api.provider()
        provider.publish(3, provider.snapshot(3), PROOF)
        api.pr["base"]["sha"] = NEW_HEAD
        api.reviews[0]["state"] = "DISMISSED"
        self.assertTrue(provider.snapshot(3)["managed"])
        provider.reset(3)
        self.assertEqual(api.statuses[0]["state"], "pending")
        self.assertFalse(provider.snapshot(3)["managed"])
        before = len(api.writes)
        provider.reset(3)
        self.assertEqual(len(api.writes), before)

    def test_github_stale_review_does_not_own_another_pr_status_on_same_merge(self):
        api = GitHub()
        provider = api.provider()
        provider.publish(3, provider.snapshot(3), PROOF)
        api.pr["base"]["sha"] = NEW_HEAD
        api.statuses[0]["description"] = f"PR #4 {PROOF}"
        provider.reset(3)
        self.assertEqual(api.statuses[0]["state"], "success")
        self.assertEqual(api.reviews[0]["state"], "DISMISSED")

    def test_github_readback_checks_matching_proof_fast_path(self):
        api = GitHub()
        provider = api.provider()
        state = provider.snapshot(3)
        provider.publish(3, state, PROOF)

        class DriftingProvider(Provider):
            def snapshot(self, number):
                api.pr["base"]["sha"] = NEW_HEAD
                return super().snapshot(number)

        retry = DriftingProvider({
            "provider": "github", "repository": "demo/fictional", "trunk": "develop",
            "reviewer": "99", "checks": ["CI@88"],
        }, "dummy", transport=api.response)
        with self.assertRaisesRegex(ProviderError, "did not read back"):
            retry.publish(3, state, PROOF)
        self.assertEqual(api.statuses[0]["state"], "pending")
        self.assertEqual(api.reviews[0]["state"], "DISMISSED")

    def test_ado_requires_exact_build_and_active_trunk(self):
        api = AzureDevOps()
        provider = api.provider()
        api.build["sourceVersion"] = HEAD
        self.assertFalse(provider.snapshot(3)["ci"])
        api.build["sourceVersion"] = MERGE
        api.pr["autoCompleteSetBy"] = {"id": AUTHOR}
        self.assertFalse(provider.snapshot(3)["eligible"])
        api.pr.pop("autoCompleteSetBy")
        api.pr["targetRefName"] = "refs/heads/other"
        self.assertEqual(provider.open_prs(), [])
        self.assertFalse(provider.snapshot(3)["eligible"])
        self.assertEqual(api.writes, [])

    def test_ado_drift_after_vote_revokes_only_owned_vote(self):
        for drift_flag in ("drift_on_vote", "drift_on_success"):
            with self.subTest(drift=drift_flag):
                api = AzureDevOps()
                provider = api.provider()
                state = provider.snapshot(3)
                setattr(api, drift_flag, True)
                with self.assertRaises(ProviderError):
                    provider.publish(3, state, PROOF)
                self.assertEqual(api.pr["reviewers"], [{"id": AUTHOR, "vote": 5}, {"id": REVIEWER, "vote": 0}])
                self.assertEqual(api.statuses[0]["state"], "pending")

    def test_ado_snapshot_binds_the_source_iteration(self):
        api = AzureDevOps()
        provider = api.provider()
        state = provider.snapshot(3)
        self.assertEqual(state["iteration"], 1)
        with self.assertRaisesRegex(ProviderError, "changed"):
            provider.publish(3, dict(state, iteration=2), PROOF)
        self.assertEqual(api.writes, [])

    def test_ado_source_drift_invalidates_previous_iteration_success(self):
        api = AzureDevOps()
        provider = api.provider()
        provider.publish(3, provider.snapshot(3), PROOF)
        api.live_head = NEW_HEAD
        api.iteration = 2
        api.pr["reviewers"][-1]["vote"] = 0
        self.assertTrue(provider.snapshot(3)["managed"])
        provider.reset(3)
        self.assertEqual(api.statuses[0]["state"], "pending")
        self.assertFalse(provider.snapshot(3)["managed"])

    def test_ado_reset_preserves_ownership_if_vote_withdrawal_fails(self):
        api = AzureDevOps()
        provider = api.provider()
        provider.publish(3, provider.snapshot(3), PROOF)
        api.reject_withdrawal = True
        with self.assertRaisesRegex(ProviderError, "HTTP 403"):
            provider.reset(3)
        self.assertEqual(api.statuses[0]["state"], "pending")
        self.assertTrue(provider.snapshot(3)["managed"])
        api.reject_withdrawal = False
        provider.reset(3)
        self.assertEqual(api.pr["reviewers"][-1]["vote"], 0)
        self.assertFalse(provider.snapshot(3)["managed"])


if __name__ == "__main__":
    unittest.main()
