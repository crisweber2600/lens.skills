# Event-driven PStack PR review

Set up one optional review profile per registered repository in the selected Lens Home Repo. Start in `observe` to exercise the installed worker and retain proof without voting. Choose `approve` only after the repository owner has verified the protected merge path and separately authorized publication. The worker handles open, same-repository, non-draft PRs into the registered trunk. It requires the provider's conflict-free test merge and successful independent CI on that exact commit.

## Propose and approve the local profile

Run from the Home Repo with Python 3.11+. Use the same Home Repo, OS account and setup topic for configuration, the worker and live readback.

```powershell
$setup = '.agents/skills/lens-flow/scripts/setup_lens.py'
$worker = '.agents/skills/lens-flow/scripts/pr_worker.py'
python -B $setup --topic setup pr-options
Get-Content -Raw ./pr-profile.json | python -B $setup --topic setup pr-propose $repoId -
python -B $setup --topic setup pr-approve $repoId $revision
python -B $setup --topic setup pr-verify $repoId
```

Set `$repoId` to the ID returned by `pr-options`. Present the exact proposal and use its `revision` after explicit approval. Supply JSON directly or use `-` to read JSON from stdin. The profile must match the registered origin. Changes to the trunk, driver or listed inputs require a fresh proposal and approval. `pr-verify` confirms local configuration. A repository administrator provisions permissions and branch protection. Setup can propose and install the webhook separately.

Example GitHub profile. Replace the account's numeric user ID and each `check name@app_id` with values from the required CI check runs.

```json
{
  "provider": "github",
  "repository": "example-owner/example-repo",
  "reviewer": "102345678",
  "checks": ["Integration tests@15368"],
  "validator": "review-drivers/validate.py",
  "review": "review-drivers/review.py",
  "inputs": ["review-drivers/scenarios.md"],
  "scenarios": ["Save and reload a draft", "Reject an empty draft"],
  "mode": "observe"
}
```

Example Azure DevOps profile. Use the dedicated reviewer's identity GUID and the independent PR build definition IDs as strings.

```json
{
  "provider": "ado",
  "repository": "example-org/ExampleProject/ExampleRepo",
  "reviewer": "11111111-2222-4333-8444-555555555555",
  "checks": ["42"],
  "validator": "review-drivers/validate.py",
  "review": "review-drivers/review.py",
  "inputs": ["review-drivers/scenarios.md"],
  "scenarios": ["Save and reload a draft", "Reject an empty draft"],
  "mode": "observe"
}
```

For publication, propose `"mode": "approve"` with `"protected": true` and `"exclusiveMerger"` set to the sole merge job's provider user ID as a string (GitHub numeric ID or Azure GUID). Use a different identity from the reviewer. This is the owner's attestation of the controls below. Lens cannot infer effective organizational permissions from the profile. Keep observation mode if any control is unavailable. A profile accepts one to twenty distinct checks and requires named workflow scenarios. Keep credentials out of profiles and driver files.

## Prepare the trusted drivers

Create two distinct Python programs in the trusted Home Repo. List their other trusted inputs as Home-relative paths so Lens fingerprints them with the programs. The worker passes the approved source bytes on stdin to isolated Python (`-I -B`) and starts in the role's private run directory with a reduced environment. Read `request.json` in that directory. Regular imports from the Home Repo and the role directory are unavailable by default. Arrange any approved resources explicitly. Run the exact assigned revision in a separate isolated runner without access to the Home Repo, provider credentials or worker state. Treat candidate code and its output as untrusted data.

- Every request includes `run`, `pair`, `profile`, `repository`, `provider`, `scenarios` and `role`. The pair includes `number`, `target`, `head`, `base`, `merge`, `author` and `iteration`. Echo `run`, `pair` and `role` in one JSON object on stdout.
- The validator runs once with role `baseline` at `revision = pair.base` and once with role `candidate` at `revision = pair.merge`. Echo `revision` and return `results` keyed by every supplied scenario. Each row must contain `passed: true` and nonempty `entry` and `downstream` strings describing what the runner observed. Keep the scenarios repeatable with controlled inputs, and include normal and edge-case behavior through the real entry points.
- The independent review uses role `review` and receives both structured results in `inputs` plus their raw artifact digests in `hashes`. Give the reviewer the bundled PStack [verification method](../methods/pstack/create-verification-skill/METHOD.md) and [adversarial review playbook](../methods/bmad/review/lens-adversarial.md). Inspect the actual baseline and candidate artifacts in the sibling role directories before issuing a verdict. Return `accepted: true`, an exact copy of `hashes`, a substantive `finding` and an independent `reviewer` identity distinct from the PR author. Return `accepted: false` to hold the pair.
- Each successful driver exits zero and writes a nonempty `evidence.log` in its role directory with the raw results or review record. Include the tested revision and observed results so the baseline and candidate logs are distinct. The worker retains the request, stdout, stderr and evidence for each role. Reserve stdout for the JSON response and use stderr for diagnostics.

In the Lens source repository, run `python -B -m unittest discover -s tools -p test_pr_providers.py` for deterministic provider contract tests against in-memory REST services. Verify the installed worker separately with a disposable provider PR and the required branch policies.

## Configure the listener and provider subscriptions

Inject `LENS_REVIEW_TOKEN` into the trusted worker environment from the provisioned secret store. Give the dedicated identity scoped API access to read repository state and CI. For `approve`, it also needs to publish and withdraw its own approvals and statuses. Restrict the account's use to this worker. Set `LENS_WEBHOOK_SECRET` to a separate random secret of at least 32 characters. Keep both out of CI running PR code and out of logs.

Start the worker with the command below. Terminate TLS at a reverse proxy that forwards only the configured `/lens/<repository-id>` POST route to the loopback listener. Preserve the body, provider headers and a single `Content-Length`. Limit the body to 2 MiB and restrict access to the provider upstream where practical.

```powershell
python -B $worker --topic setup serve $repoId --port 8765
```

### Install with Setup Lens

Use a dedicated, short-lived administrator environment with `LENS_HOOK_ADMIN_TOKEN` for repository webhook administration on GitHub or service hook administration and project, repository and build read access on Azure DevOps. Keep that token out of the worker. Supply the worker's `LENS_WEBHOOK_SECRET` separately for installation. Use 32–256 visible ASCII characters. The plan is local and contains no credentials.

```powershell
$endpoint = "https://hooks.example.org/lens/$repoId"
python -B $setup --topic setup pr-hook-plan $repoId $endpoint
# After the owner approves that exact endpoint, event list and provider scope
python -B $setup --topic setup pr-hook-install $repoId $hookRevision
python -B $setup --topic setup pr-hook-verify $repoId
```

Use the plan's `revision` for `$hookRevision`. The installer creates missing subscriptions and reopens their IDs and configuration. It preserves matching hooks and stops on conflicting ones. Azure build filters require unique definition names for the selected IDs. For partial installs inspect the provider first. Retry the same approved revision when an earlier create is confirmed or was definitively rejected. An ambiguous write without readback needs administrator reconciliation before retry. A changed profile needs a fresh plan. Do not silently replace a previous endpoint. Confirmation still shows `delivery: test-required` because a configuration readback cannot establish that the secret matches, the listener received an event or the vote succeeded. See the [GitHub webhook API](https://docs.github.com/en/rest/repos/webhooks) and [Azure DevOps subscriptions API](https://learn.microsoft.com/en-us/rest/api/azure/devops/hooks/subscriptions/create?view=azure-devops-rest-7.1).

### Manual subscription option and permissions

- **GitHub**. Create a repository webhook in **Settings > Webhooks** with the HTTPS URL, `application/json`, the separate secret and SSL verification enabled. Subscribe to **Pull requests**, **Pushes** and **Check runs**. The worker verifies `X-Hub-Signature-256`. Use a dedicated user token whose authenticated GitHub ID matches the profile. Confirm permissions to read contents, checks, reviews and statuses, then grant status and PR review write permissions for approval mode. Include the dedicated reviewer in the branch's review dismissal permissions so the worker can withdraw its own stale approval. [Event and payload reference](https://docs.github.com/en/webhooks/webhook-events-and-payloads) · [Signature verification](https://docs.github.com/en/webhooks/using-webhooks/validating-webhook-deliveries) · [Review REST permissions](https://docs.github.com/en/rest/pulls/reviews#dismiss-a-review-for-a-pull-request) · [Status REST permissions](https://docs.github.com/en/rest/commits/statuses)
- **Azure DevOps**. In **Project settings > Service hooks**, use **Web Hooks** with HTTPS Basic auth, username `lens` and the webhook secret as password. Use full resource details. Subscribe to **Pull request created**, **Pull request updated**, **Code pushed** and **Build completed**. Scope Git events to the repository, keep pushes from both source and target branches, and include build completions for all configured definitions and outcomes. Use a dedicated PAT with repository and build access and PR voting and iteration-status permissions for approval mode. [Web Hook setup](https://learn.microsoft.com/en-us/azure/devops/service-hooks/services/webhooks?view=azure-devops) · [Event filters and payloads](https://learn.microsoft.com/en-us/azure/devops/service-hooks/events?view=azure-devops) · [Review vote REST permissions](https://learn.microsoft.com/en-us/rest/api/azure/devops/git/pull-request-reviewers/create-pull-request-reviewer?view=azure-devops-rest-7.1) · [Iteration status REST permissions](https://learn.microsoft.com/en-us/rest/api/azure/devops/git/pull-request-iteration-statuses/create?view=azure-devops-rest-7.1)

### Protect the merge path

Run every required CI definition from trusted configuration outside the candidate's control. Protect the actual workflow identity and inputs. A matching check name, application ID or build definition alone cannot establish this. Restrict completion to a single trusted merge job whose identity matches `exclusiveMerger`. That job must run the live verifier synchronously on **every** attempt. Confirm that a user, a reviewer and a stopped worker cannot complete a disposable PR before enabling votes. If the hosting plan or permissions cannot enforce this, keep `observe`.

On GitHub require PR reviews, stale approval dismissal, strict up-to-date checks, the independent CI checks, `Lens/PStack` on the test merge and a separate required verifier for the exact merge. Restrict merges and remove bypasses. Pin required checks to their trusted apps where supported. On Azure DevOps require blocking automatic PR build validation with immediate expiration when the target changes, vote reset on source updates and a blocking `Lens/PStack` status. Set the dedicated reviewer as the authorized status identity, apply by default and reset on source updates. Add a separate blocking exact-merge verifier and restrict bypasses, direct pushes and merge permissions. Use regular protected PR completion with automatic merge and merge queues disabled for this flow. [GitHub protected branches](https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-protected-branches/about-protected-branches) · [Azure Repos branch policies](https://learn.microsoft.com/en-us/azure/devops/repos/git/branch-policies?view=azure-devops) · [Azure Repos external status policy](https://learn.microsoft.com/en-us/azure/devops/repos/git/pr-status-policy?view=azure-devops)

The separate required verifier runs from trusted configuration and checks the full merge SHA supplied by the protected merge job. Keep it and the Lens verdict out of the profile's `checks` so independent CI can finish before Lens publishes. Arrange for the verifier to run again after publication and after changes to the tested pair. Keep reviewer credentials in the listener. Run the verifier on the trusted worker host with the same approved Home, topic and OS identity. It makes an authenticated request using a fresh nonce and the session key in the private `listener.json`. Never expose `/_verify` through the proxy or copy this file into a PR job. The worker reopens the live provider state and retained artifacts and signs the response. A stopped worker, obsolete configuration, lost evidence or different merge fails the command.

```powershell
python -B $worker --topic setup verify $repoId --pr $prNumber --merge $mergeSha
```

Run that live verification immediately before the authorized merge and hold on any error or candidate change. The provider review and status writes have no atomic compare-and-swap guard for the full pair. An existing green result for an unchanged pair has no automatic Lens expiration. A cached status can survive an outage or pause. The exclusive merger must reject cached results, timeouts and nonzero exits. Do not authorize a merge from the badge.

## Verify delivery, recover and pause

Check provider delivery history for a successful POST, then inspect the worker outcome. HTTP `202` means the request was queued, ignored or deduplicated. In an approved test repository, verify a matching PR reaches `observed` in observe mode. Before relying on publication, exercise approval under the intended protection and verify that a new source commit, target advance or lost required CI blocks merge until fresh evidence passes. Review and status must both read back and the live verifier must succeed for the exact SHA.

```powershell
python -B $worker --topic setup inspect $repoId
# Stop serve before retrying. Restart it after retry completes.
python -B $worker --topic setup retry $repoId
python -B $setup --topic setup pr-pause $repoId $revision
```

Inspect shows the latest 30 delivery records. The queue stores delivery IDs and body digests so redelivery of an accepted ID does not repeat it. A normal restart drains pending events. For failed deliveries already accepted by the worker, inspect the retained run and use `retry`. Redeliver events that failed before enqueue from provider history when available. A held independent verdict is retained for that pair and profile.

Keep the SQLite queue and raw run files private and available under `.lens/.setup/reviews/<scope-hash>/`. Changing or losing proof files breaks live verification. Reapprove after worker or trusted driver changes and restart the listener. Obsolete listeners refuse new deliveries. Stop the service to stop receiving deliveries. `pr-pause` uses the current approved revision to invalidate the local profile and live verifier. For a pause that must block remote merges immediately, have the provider owner block completion or clear the existing published success through the provider before relying on the pause.
