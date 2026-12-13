"""Repository-scoped REST operations for the Lens/PStack approval worker."""

import base64
import json
import re
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener


CONTEXT = "Lens/PStack"
ADO_CONTEXT = {"genre": "Lens", "name": "PStack"}
SHA = r"[0-9a-f]{40}"
DIGEST = r"[0-9a-f]{64}"
GUID = r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}"
MAX_BODY = 4 * 1024 * 1024
MAX_PAGES = 20
PAIR_FIELDS = ("number", "target", "head", "base", "merge", "author", "iteration")


class ProviderError(RuntimeError):
    """The live provider could not establish the requested state."""


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _https(method, url, headers, body):
    opener = build_opener(ProxyHandler({}), _NoRedirect())
    data = json.dumps(body).encode() if body is not None else None
    try:
        with opener.open(Request(url, data, headers, method=method), timeout=15) as response:
            payload = response.read(MAX_BODY + 1)
            if len(payload) > MAX_BODY:
                raise ProviderError("Provider response exceeded the size limit")
            return json.loads(payload), response.headers
    except HTTPError as error:
        error.close()
        raise ProviderError(f"Provider returned HTTP {error.code}") from None
    except (URLError, TimeoutError, OSError, ValueError):
        raise ProviderError("Provider HTTPS or JSON response failed") from None


def _object(value):
    return value if isinstance(value, dict) else {}


def _field(data, *keys):
    for key in keys:
        data = _object(data).get(key)
    return data


def _sha(value):
    return value if isinstance(value, str) and re.fullmatch(SHA, value) else ""


def _identity(value):
    return str(value).lower() if type(value) in (str, int) else ""


def _number(value):
    if type(value) is not int or not 1 <= value <= 2_147_483_647:
        raise ProviderError("Expected a positive provider identifier")
    return value


def _record_id(value):
    if type(value) is not int or value < 1:
        raise ProviderError("Provider returned an invalid record ID")
    return value


def _component(value):
    if (
        not isinstance(value, str)
        or not value.strip()
        or value in (".", "..")
        or re.search(r"[/\\\x00-\x1f]", value)
    ):
        raise ProviderError("Invalid repository scope")
    return quote(value, safe="")


def _pair(snapshot):
    return tuple(snapshot.get(key) for key in PAIR_FIELDS)


class Provider:
    """Authenticate as the configured dedicated reviewer and verify live state."""

    def __init__(self, config, token, *, transport=None):
        self.github = config.get("provider") == "github"
        if not self.github and config.get("provider") != "ado":
            raise ProviderError("Expected GitHub or Azure DevOps")
        self.repository = config["repository"]
        parts = self.repository.split("/")
        if len(parts) != (2 if self.github else 3):
            raise ProviderError("Invalid repository scope")
        paths = [_component(part) for part in parts]
        self.trunk = config["trunk"]
        for part in self.trunk.split("/"):
            _component(part)
        if self.trunk.startswith("refs/"):
            raise ProviderError("Expected a short trunk branch name")
        self.reviewer = _identity(config.get("reviewer"))
        reviewer_pattern = r"[1-9][0-9]*" if self.github else GUID
        if not re.fullmatch(reviewer_pattern, self.reviewer):
            raise ProviderError("Expected a stable provider reviewer ID")
        checks = config.get("checks")
        if not isinstance(checks, list) or not 1 <= len(checks) <= 20:
            raise ProviderError("Expected between one and twenty required CI checks")
        check_pattern = r".+@[1-9][0-9]*" if self.github else r"[1-9][0-9]*"
        if any(not isinstance(check, str) or not re.fullmatch(check_pattern, check) for check in checks):
            raise ProviderError("Expected GitHub check name@app_id or Azure DevOps build definition ID")
        if self.github and any(check.rsplit("@", 1)[0].casefold() == CONTEXT.casefold() for check in checks):
            raise ProviderError("Lens status cannot also be an independent CI check")
        self.checks = tuple(dict.fromkeys(checks))
        if not isinstance(token, str) or not token or re.search(r"\s", token):
            raise ProviderError("Missing or invalid reviewer credential")
        self.transport = transport or _https
        self.headers = {
            "Accept": "application/json",
            "Content-Type": "application/json",
            "User-Agent": "Lens-PR-review",
            "Authorization": f"Bearer {token}",
        }
        if self.github:
            self.origin = "https://api.github.com"
            self.repo_path = "/repos/" + "/".join(paths)
            self.pr_path = self.repo_path + "/pulls"
            self.headers["Accept"] = "application/vnd.github+json"
            self.headers["X-GitHub-Api-Version"] = "2022-11-28"
        else:
            self.origin = "https://dev.azure.com"
            self.org_path = f"/{paths[0]}"
            self.project_path = f"{self.org_path}/{paths[1]}"
            self.repo_path = f"{self.project_path}/_apis/git/repositories/{paths[2]}"
            self.pr_path = self.repo_path + "/pullRequests"
            self.headers["Authorization"] = "Basic " + base64.b64encode(f":{token}".encode()).decode()

    def _request(self, path, *, method="GET", query=None, body=None):
        parameters = dict(query or {})
        if not self.github:
            parameters.setdefault("api-version", "7.1")
        url = self.origin + path
        if parameters:
            url += "?" + urlencode(parameters)
        return self.transport(method, url, self.headers.copy(), body)

    def _get(self, path, query=None):
        return self._request(path, query=query)[0]

    def _write(self, path, method, body):
        return self._request(path, method=method, body=body)[0]

    def _rows(self, path, query=None, *, key=None, ado_skip=False):
        parameters = dict(query or {})
        for page in range(MAX_PAGES):
            if self.github:
                parameters.update(per_page=100, page=page + 1)
            elif ado_skip:
                parameters.update({"$top": 100, "$skip": page * 100})
            payload, headers = self._request(path, query=parameters)
            rows = payload if self.github and key is None else _field(payload, key or "value")
            if not isinstance(rows, list) or any(not isinstance(row, dict) for row in rows):
                raise ProviderError("Provider returned a malformed list")
            yield from rows
            if self.github:
                if 'rel="next"' not in (headers.get("Link") or "") and len(rows) < 100:
                    return
            elif ado_skip:
                if len(rows) < 100:
                    return
            else:
                continuation = headers.get("x-ms-continuationtoken")
                if not continuation:
                    return
                parameters["continuationToken"] = continuation
        raise ProviderError("Provider pagination exceeded the page limit")

    def _authenticate(self):
        if self.github:
            ids = [_field(self._get("/user"), "id")]
        else:
            connection = self._get(self.org_path + "/_apis/connectionData", {"api-version": "7.1-preview.1"})
            ids = [_field(connection, key, "id") for key in ("authenticatedUser", "authorizedUser")]
        if any(_identity(identity) != self.reviewer for identity in ids):
            raise ProviderError("Credential does not belong to the configured dedicated reviewer")

    def open_prs(self):
        if self.github:
            rows = self._rows(self.pr_path, {"state": "open", "base": self.trunk})
            return [
                _number(row.get("number")) for row in rows
                if row.get("state") == "open" and _field(row, "base", "ref") == self.trunk
            ]
        rows = self._rows(self.pr_path, {
            "searchCriteria.status": "active",
            "searchCriteria.targetRefName": f"refs/heads/{self.trunk}",
        }, ado_skip=True)
        return [
            _number(row.get("pullRequestId")) for row in rows
            if row.get("status") == "active" and row.get("targetRefName") == f"refs/heads/{self.trunk}"
        ]

    def _pr(self, number):
        return f"{self.pr_path}/{_number(number)}"

    def _github_ref(self, branch):
        ref = f"heads/{branch}"
        path = "/".join(_component(part) for part in ref.split("/"))
        result = self._get(f"{self.repo_path}/git/ref/{path}")
        if _field(result, "ref") == f"refs/{ref}":
            return _sha(_field(result, "object", "sha"))
        return ""

    def _ado_ref(self, ref):
        if not ref.startswith("refs/heads/"):
            return ""
        rows = self._rows(self.repo_path + "/refs", {"filter": ref.removeprefix("refs/")})
        matches = [row for row in rows if row.get("name") == ref]
        return _sha(matches[0].get("objectId")) if len(matches) == 1 else ""

    def _github_candidate(self, number, pr):
        state = {
            "number": number,
            "target": _field(pr, "base", "ref") or "",
            "head": _sha(_field(pr, "head", "sha")),
            "base": _sha(_field(pr, "base", "sha")),
            "merge": "",
            "author": _identity(_field(pr, "user", "id")),
        }
        base_repo = str(_field(pr, "base", "repo", "full_name")).casefold()
        head_repo = str(_field(pr, "head", "repo", "full_name")).casefold()
        if pr.get("number") != number or base_repo != self.repository.casefold():
            raise ProviderError("GitHub response did not describe the selected repository and PR")
        state["in_scope"] = pr.get("state") == "open" and state["target"] == self.trunk
        if not state["in_scope"]:
            return state, "PR is closed or targets another branch"
        if head_repo != base_repo:
            return state, "PR source is a fork or unavailable"
        if pr.get("draft") is not False or pr.get("auto_merge") is not None:
            return state, "PR is draft or configured to auto-merge"
        if pr.get("mergeable") is not True:
            return state, "GitHub has not produced a conflict-free test merge"
        merge = _sha(pr.get("merge_commit_sha"))
        if not merge or not state["head"] or not state["base"]:
            return state, "GitHub did not identify the test merge and its parents"
        source = _field(pr, "head", "ref")
        if not isinstance(source, str) or not source or self._github_ref(source) != state["head"]:
            return state, "GitHub test merge does not use the live PR head"
        if self._github_ref(self.trunk) != state["base"]:
            return state, "GitHub test merge does not use the live trunk"
        commit = self._get(f"{self.repo_path}/git/commits/{merge}")
        parents = [_field(parent, "sha") for parent in (_field(commit, "parents") or [])]
        if _field(commit, "sha") != merge or parents != [state["base"], state["head"]]:
            return state, "GitHub test merge parents do not match trunk and PR head"
        state["merge"] = merge
        return state, ""

    def _ado_candidate(self, number, pr):
        trunk = f"refs/heads/{self.trunk}"
        target = pr.get("targetRefName") or ""
        state = {
            "number": number,
            "target": target.removeprefix("refs/heads/"),
            "head": _sha(_field(pr, "lastMergeSourceCommit", "commitId")),
            "base": _sha(_field(pr, "lastMergeTargetCommit", "commitId")),
            "merge": "",
            "author": _identity(_field(pr, "createdBy", "id")),
        }
        repository = _object(pr.get("repository"))
        repo_id = _identity(repository.get("id"))
        _, project, name = self.repository.lower().split("/")
        aliases = (repo_id, _identity(repository.get("name")))
        project_aliases = tuple(_identity(_field(repository, "project", field)) for field in ("id", "name"))
        if (
            pr.get("pullRequestId") != number or name not in aliases
            or project not in project_aliases or not re.fullmatch(GUID, repo_id)
        ):
            raise ProviderError("Azure DevOps response did not describe the selected repository and PR")
        state["repository_id"] = repo_id
        state["in_scope"] = pr.get("status") == "active" and target == trunk
        if not state["in_scope"]:
            return state, "PR is inactive or targets another branch"
        if pr.get("supportsIterations") is True:
            iterations = list(self._rows(self._pr(number) + "/iterations"))
            if iterations:
                latest = max(iterations, key=lambda row: _record_id(row.get("id")))
                state["iteration"] = latest["id"]
                state["iteration_head"] = _field(latest, "sourceRefCommit", "commitId")
        if pr.get("forkSource") is not None:
            return state, "PR source is a fork"
        if pr.get("isDraft") is not False or pr.get("autoCompleteSetBy") is not None:
            return state, "PR is draft or configured to auto-complete"
        if pr.get("mergeStatus") != "succeeded" or pr.get("supportsIterations") is not True:
            return state, "Azure DevOps has not produced a conflict-free iteration merge"
        merge = _sha(_field(pr, "lastMergeCommit", "commitId"))
        if not merge or not state["head"] or not state["base"]:
            return state, "Azure DevOps did not identify the test merge and its parents"
        if self._ado_ref(trunk) != state["base"] or self._ado_ref(pr.get("sourceRefName") or "") != state["head"]:
            return state, "Azure DevOps test merge does not use the live branch heads"
        commit = self._get(f"{self.repo_path}/commits/{merge}")
        if _field(commit, "commitId") != merge or _field(commit, "parents") != [state["base"], state["head"]]:
            return state, "Azure DevOps test merge parents do not match trunk and PR head"
        if state.get("iteration_head") != state["head"]:
            return state, "Azure DevOps source iteration does not match PR head"
        state["merge"] = merge
        return state, ""

    def _github_ci(self, state):
        latest = {}
        endpoint = f"{self.repo_path}/commits/{state['merge']}/check-runs"
        for run in self._rows(endpoint, {"filter": "all"}, key="check_runs"):
            name, app = run.get("name"), _field(run, "app", "id")
            key = f"{name}@{app}"
            if key not in self.checks or _sha(run.get("head_sha")) != state["merge"]:
                continue
            identifier = _record_id(run.get("id"))
            if identifier > latest.get(key, (0, False))[0]:
                latest[key] = (identifier, run.get("status") == "completed" and run.get("conclusion") == "success")
        return all(latest.get(check, (0, False))[1] for check in self.checks)

    def _ado_ci(self, state):
        branch = f"refs/pull/{state['number']}/merge"
        for definition in self.checks:
            builds = self._get(self.project_path + "/_apis/build/builds", {
                "definitions": definition, "branchName": branch, "reasonFilter": "pullRequest",
                "repositoryId": state["repository_id"], "repositoryType": "TfsGit",
                "queryOrder": "queueTimeDescending", "$top": 1,
            })
            rows = _field(builds, "value")
            if not isinstance(rows, list) or len(rows) != 1:
                return False
            build = _object(rows[0])
            if (
                _identity(_field(build, "definition", "id")) != definition
                or _identity(_field(build, "repository", "id")) != state["repository_id"]
                or build.get("sourceBranch") != branch or build.get("sourceVersion") != state["merge"]
                or build.get("reason") != "pullRequest" or build.get("status") != "completed"
                or build.get("result") != "succeeded"
            ):
                return False
        return True

    def _github_status(self, state):
        if not state["merge"]:
            return {}
        path = f"{self.repo_path}/commits/{state['merge']}/statuses"
        return next((row for row in self._rows(path) if row.get("context", "").casefold() == CONTEXT.casefold()), {})

    def _github_approval(self, state):
        number = state["number"]
        owned = []
        history = {}
        unowned = False
        pattern = rf"Lens/PStack PR #{number} ({SHA}) ({DIGEST})"
        for review in self._rows(self._pr(number) + "/reviews"):
            if (
                _identity(_field(review, "user", "id")) != self.reviewer
                or review.get("state") not in ("APPROVED", "CHANGES_REQUESTED", "DISMISSED")
            ):
                continue
            match = re.fullmatch(pattern, review.get("body") or "")
            if match and review.get("state") in ("APPROVED", "DISMISSED") and _sha(review.get("commit_id")):
                merge, proof = match.groups()
                history.setdefault(merge, set()).add(proof)
                if review["state"] == "APPROVED":
                    owned.append((review, merge, proof))
            elif review.get("state") != "DISMISSED":
                unowned = True
        status = self._github_status(state)
        expected = f"PR #{number} "
        ours = (
            _identity(_field(status, "creator", "id")) == self.reviewer
            and re.fullmatch(rf"{expected}(pending|{DIGEST})", status.get("description") or "") is not None
        )
        digest = status["description"].removeprefix(expected) if ours and status.get("state") == "success" else ""
        approved = any(
            merge == state["merge"] and review["commit_id"] == state["head"] and proof == digest
            for review, merge, proof in owned
        )
        stale = [
            merge for merge, proofs in history.items()
            if merge != state["merge"] and self._github_owned_success(state, merge, proofs)
        ]
        return {
            "approval_rows": owned, "review_history": history, "stale_statuses": stale,
            "current_status": status, "status_owned": ours,
            "proof": digest if approved and not unowned else "", "unowned_vote": unowned,
            "approved": approved and not unowned,
            "managed": bool(owned or stale) or (ours and status.get("state") == "success"),
        }

    def _ado_approval(self, state, pr):
        number = state["number"]
        statuses = [
            row for row in self._rows(self._pr(number) + "/statuses") if row.get("context") == ADO_CONTEXT
        ]
        pattern = rf"PR #{number} ({SHA}) (pending|{DIGEST})"
        owned = [
            row for row in statuses
            if _identity(_field(row, "createdBy", "id")) == self.reviewer
            and re.fullmatch(pattern, row.get("description") or "")
        ]
        by_iteration = {}
        for row in statuses:
            iteration = row.get("iterationId")
            prior = by_iteration.get(iteration, {})
            if _record_id(row.get("id")) > prior.get("id", 0):
                by_iteration[iteration] = row
        status = by_iteration.get(state.get("iteration", -1), {})
        stale = [
            row for iteration, row in by_iteration.items()
            if type(iteration) is int and iteration > 0 and iteration != state.get("iteration")
            and row in owned and row.get("state") == "succeeded"
        ]
        description = re.fullmatch(pattern, status.get("description") or "") if status in owned else None
        reviewer = next((
            row for row in pr.get("reviewers", []) if _identity(row.get("id")) == self.reviewer
        ), {})
        vote = reviewer.get("vote", 0)
        # The dedicated account's +10 may only be withdrawn if a Lens publication
        # reached its pre-vote or success step on this PR.
        manageable = any(not row["description"].endswith(" pending") for row in owned)
        approved = bool(
            vote == 10 and description and status.get("state") == "succeeded"
            and description[1] == state["merge"] and re.fullmatch(DIGEST, description[2])
        )
        return {
            "current_status": status, "status_owned": status in owned, "vote": vote, "stale_statuses": stale,
            "status_merge": description[1] if description else "",
            "status_proof": description[2] if description else "",
            "unowned_vote": vote != 0 and (vote != 10 or not manageable),
            "proof": description[2] if approved else "", "approved": approved,
            "managed": (
                bool(stale) or (manageable and vote == 10)
                or (status in owned and status.get("state") == "succeeded")
            ),
        }

    def _live(self, number, *, ci=True):
        pr = self._get(self._pr(number))
        if not isinstance(pr, dict):
            raise ProviderError("Provider returned a malformed PR")
        if self.github:
            state, reason = self._github_candidate(number, pr)
            state.update(self._github_approval(state))
        else:
            state, reason = self._ado_candidate(number, pr)
            state.update(self._ado_approval(state, pr))
        if not reason and (not state["author"] or state["author"] == self.reviewer):
            reason = "PR author is missing or is the dedicated reviewer"
        if not reason and state["unowned_vote"]:
            reason = "Dedicated reviewer has an unmanaged vote"
        if not reason and state["current_status"] and not state["status_owned"]:
            reason = "Lens/PStack is owned by another publication"
        state.update(reason=reason, eligible=not reason, ci=False)
        state.setdefault("iteration", None)
        if not reason and ci:
            state["ci"] = self._github_ci(state) if self.github else self._ado_ci(state)
        if reason:
            state.update(proof="", approved=False)
        return state

    def snapshot(self, number):
        self._authenticate()
        state = self._live(number)
        return {
            key: state[key] for key in (
                "number", "head", "base", "merge", "target", "author", "eligible",
                "reason", "ci", "approved", "proof", "managed", "iteration",
            )
        }

    def _status(self, state, digest, *, succeeded=False):
        if not state["in_scope"] or (state["current_status"] and not state["status_owned"]):
            return
        number = state["number"]
        if self.github:
            if not state["merge"]:
                return
            path = f"{self.repo_path}/statuses/{state['merge']}"
            body = {
                "context": CONTEXT, "state": "success" if succeeded else "pending",
                "description": f"PR #{number} {digest}",
            }
        else:
            merge = state["merge"] or state["status_merge"]
            if not merge or state["iteration"] is None:
                return
            path = f"{self._pr(number)}/iterations/{state['iteration']}/statuses"
            body = {
                "context": ADO_CONTEXT, "state": "succeeded" if succeeded else "pending",
                "description": f"PR #{number} {merge} {digest}",
            }
        current = state["current_status"]
        if current.get("state") != body["state"] or current.get("description") != body["description"]:
            self._write(path, "POST", body)

    def _ado_vote(self, number, vote):
        path = f"{self._pr(number)}/reviewers/{self.reviewer}"
        self._write(path, "PUT", {"id": self.reviewer, "vote": vote})

    def _withdraw(self, number, state):
        if self.github:
            for row, _, _ in state["approval_rows"]:
                self._write(f"{self._pr(number)}/reviews/{_record_id(row['id'])}/dismissals", "PUT", {
                    "event": "DISMISS", "message": "Lens proof no longer covers the current PR candidate.",
                })
        elif state["managed"] and state["vote"] == 10 and not state["unowned_vote"]:
            self._ado_vote(number, 0)

    def _github_owned_success(self, state, merge, proofs):
        status = self._github_status(dict(state, merge=merge))
        number = state["number"]
        if (
            status.get("state") == "success"
            and _identity(_field(status, "creator", "id")) == self.reviewer
            and status.get("description") in {f"PR #{number} {proof}" for proof in proofs}
        ):
            return status
        return {}

    def _invalidate_github_history(self, state):
        # GitHub can dismiss a review without clearing the commit status.
        for merge in state["stale_statuses"]:
            status = self._github_owned_success(state, merge, state["review_history"][merge])
            if status:
                stale = dict(state, merge=merge, current_status=status, status_owned=True, in_scope=True)
                self._status(stale, "pending")
                if self._github_status(stale).get("state") != "pending":
                    raise ProviderError("Stale GitHub success status remains after reset")

    def _invalidate_history(self, state):
        if self.github:
            self._invalidate_github_history(state)
            return
        for status in state["stale_statuses"]:
            _, _, merge, digest = status["description"].split()
            stale = dict(
                state, merge=merge, iteration=status["iterationId"], current_status=status,
                status_owned=True, in_scope=True,
            )
            # Preserve the proof marker until the previous iteration's vote has
            # been withdrawn. This marker cannot count as a success.
            self._status(stale, digest)

    def reset(self, number):
        self._authenticate()
        state = self._live(number, ci=False)
        # Preserve the pre-vote ownership marker if the vote withdrawal needs
        # to be retried after the status has been put back to pending.
        marker = state.get("status_proof") or "pending"
        self._status(state, marker)
        self._invalidate_history(state)
        state = self._live(number, ci=False)
        self._withdraw(number, state)
        state = self._live(number, ci=False)
        if state["managed"]:
            raise ProviderError("Lens-owned approval or success status remains after reset")
        if marker != "pending":
            self._status(state, "pending")

    def _assert_current(self, number, expected):
        current = self._live(number)
        if _pair(current) != _pair(expected) or not current["eligible"] or not current["ci"]:
            raise ProviderError("PR candidate or required CI changed before approval")
        return current

    def _verify_publication(self, number, expected, proof_digest):
        verified = self.snapshot(number)
        if (
            _pair(verified) != _pair(expected) or not verified["eligible"]
            or not verified["approved"] or verified["proof"] != proof_digest or not verified["ci"]
        ):
            raise ProviderError("Approval and status did not read back on the current candidate")
        return verified

    def publish(self, number, snapshot, proof_digest):
        if not isinstance(proof_digest, str) or not re.fullmatch(DIGEST, proof_digest):
            raise ProviderError("Expected a SHA-256 proof digest")
        self._authenticate()
        state = self._live(number)
        if (
            _pair(snapshot) != _pair(state) or not snapshot.get("eligible")
            or not snapshot.get("ci") or not state["eligible"] or not state["ci"]
        ):
            raise ProviderError("PR candidate or required CI changed before approval")
        try:
            if state["proof"] == proof_digest:
                return self._verify_publication(number, state, proof_digest)
            self._status(state, state.get("status_proof") or "pending")
            self._invalidate_history(state)
            self._withdraw(number, state)
            current = self._assert_current(number, state)
            if self.github:
                self._write(self._pr(number) + "/reviews", "POST", {
                    "event": "APPROVE", "commit_id": state["head"],
                    "body": f"Lens/PStack PR #{number} {state['merge']} {proof_digest}",
                })
            else:
                self._status(current, proof_digest)
                self._assert_current(number, state)
                self._ado_vote(number, 10)
            current = self._assert_current(number, state)
            self._status(current, proof_digest, succeeded=True)
            return self._verify_publication(number, state, proof_digest)
        except ProviderError as error:
            try:
                self.reset(number)
            except ProviderError as reset_error:
                raise ProviderError(
                    f"Approval failed and pending state could not be restored ({reset_error})"
                ) from error
            raise
