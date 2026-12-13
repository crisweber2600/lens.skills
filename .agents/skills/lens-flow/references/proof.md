# Verify a reviewed journey

Run these commands from the target project root with the local Lens Flow helper. Use the current brief and the approved cases. Keep the receipts, manifests, captures and reports under the selected scope. A mapped journey uses its own directory under `.lens/<topic>/journeys/<journey>/`. Select that journey with `--journey <journey>` after the topic argument. An ordinary topic uses `.lens/<topic>/`.

## Require a current assignment

After approved handoff, run `flow dispatch <topic> --journey <id> [ticket] --implementer "worker identity"` for each ready ticket before its checks. A plain preview is for planning. Dispatch records who owns the work. It cannot prove that they executed it. Inspect the actual commands, outcomes and independent findings. Never reuse a historical summary as an observation. For a linked worktree of a repository in a legacy `.lens/repos.json` map, use `--source worktree:<registered-name>:<sibling-folder>:<relative-file>`. The worktree must belong to that same Git repository.

## Record the real result

For a journey use [the ticket board](tickets.md#deliver-one-ready-ticket) to select ready work. Attest the assigned examples before seeking independent ticket acceptance. For a multi-ticket journey, record each acceptance in dependency order. Rerunning a prerequisite check reopens dependent evidence.

**For multiple tickets**, once the board shows every ticket accepted, run every case again against the assembled change. Add `--integrated` to both `check` and `attest`. Keep fresh captures, observations and a new recording of the integrated success run. Use the integrated observation hashes for the final independent review. For example, for one case run these commands with actual files and a trusted assertion.

```text
flow check <topic> --journey <id> --integrated --source <additional-file> success -- <command>
flow attest <topic> --journey <id> --integrated success evidence/combined/success.json
```

The integrated commands automatically watch all sources from the individual tickets. Include any additional integration sources with `--source`. Receipts live under `integration/`, separately from the original ticket checks. `finish` and `report` require current ticket acceptances and distinct integrated runs. A single ticket uses the normal checks below once.

For a scoped journey insert `--journey <id>` immediately after `<topic>` in **every** command below. For example, use `flow check <topic> --journey <id> --source <file> success -- <command>` and `flow attest <topic> --journey <id> success evidence/observation.json`. Use `repo:<repo-id>:relative/path` to watch a registered checkout. These commands run from the Home Repo. Run the trusted driver in the correct checkout and observe the real downstream state.

Run a trusted assertion command for every case with `flow check <topic> --source <file> <case> -- <command> <args>`. Watch the relevant implementation, scripts and assertions by repeating `--source`. Drive the actual entry point and reopen the resulting state in a fresh reader. An expected rejection should assert the exact failure and that the protected state stayed unchanged.

Lens sets `LENS_PROOF_RUN` in the check command's environment. A harness can copy that value into a sanitized capture or print it in a separate terminal inside the recording. For example, `python -c "import os; print('LENS_PROOF_RUN=' + os.environ['LENS_PROOF_RUN'])"` prints the marker from inside the check process or a child it launches. The completed receipt also retains the run ID. Keep the marker out of the user's product flow. Retain a fresh capture of the actual interaction and downstream readback for each check. Put exactly one line of the form `LENS_PROOF_RUN=<id>` in the UTF-8 capture. Keep the observed data and the marker together. Preserve negative controls or extra artifacts with unique names. A simulated product, edited run identifier, or copied command output cannot substitute for a capture of the supported path.

Record the full successful journey as MP4 or WebM. Keep the current success marker visible, such as in the harness output immediately around the recorded interaction. Keep BDD and edge-case observations as separate per-case evidence. An explicitly approved transcript exception may be recorded as `journey.recording: transcript` for a scoped, nonvisual CLI or library journey, or `proof.recording: transcript` for an ordinary topic. The transcript needs the same current success marker plus the complete interaction, observed result and downstream state. Harness and UI journeys require video.

## Save each observation

Create `evidence/` under the scope directory and keep the case capture and observation manifest there. Use distinct files per run and retain old files for review. File references are relative to the scope directory. Use forward slashes and regular files without links.

Write a JSON observation manifest under `evidence/` with these fields, substituting actual observations:

```json
{
  "run": "<run from current check receipt>",
  "observer": "<person or agent who observed this check>",
  "entry": "<actual entry point and action>",
  "outcome": "<concrete visible outcome and exact rejection, if applicable>",
  "downstream": "<separate readback, and what was preserved or changed>",
  "capture": {
    "path": "evidence/<case>-<run>.txt",
    "sha256": "<SHA-256 of capture file>"
  }
}
```

Add a `supporting` list of `{"path": "...", "sha256": "..."}` entries for additional captures, state snapshots, assertions, or negative controls from the run. Save before and after snapshots to distinct files, even when their hashes match. Obtain a file hash, for example, with `python -c "import hashlib,sys; print(hashlib.sha256(open(sys.argv[1], 'rb').read()).hexdigest())" <file>`. For a large recording, stream it with `hashlib.file_digest` in Python 3.11+.

Run `flow attest <topic> <case> evidence/<case>-<run>.json`. It prints the observation path and SHA-256. The saved observation contains the exact receipt and the evidence references. Repeat for each in-scope case, including the required success and boundary cases.

## Finish with independent review

Give a fresh reviewer the approved brief and prototype, changed sources, recent receipt and observation for every case, original captures and recording. Have them reproduce counterexamples where they can safely do so. Ask them to compare actual behavior with the approved BDD outcomes and readback, play the recording or inspect the approved transcript, inspect the marker, and compare the real journey with the approved prototype, including steps, controls and displayed information. Record unresolved findings and return to the affected decision or check. The reviewer must be independent of implementation and observation.

Save the reviewer's result as a JSON manifest under `evidence/`. Every case in the approved scope needs its observation hash from `flow attest` and a concrete review finding.

```json
{
  "reviewer": "<independent reviewer>",
  "checks": {
    "success": {
      "observation": "<SHA-256 printed by attest>",
      "finding": "<specific assessment of observed outcome and readback>"
    },
    "boundary": {
      "observation": "<SHA-256 printed by attest>",
      "finding": "<specific assessment of observed rejection and preserved state>"
    }
  },
  "accepted": true,
  "disposition": "<reproduced findings, dispositions, and remaining gaps if any>",
  "alignment": "<what the real journey does compared with the approved behavior>",
  "prototype": {
    "path": "<approved scope-relative prototype path>",
    "sha256": "<SHA-256 of the prototype the reviewer used>"
  },
  "recording": {
    "path": "evidence/<journey>-<success-run>.mp4",
    "sha256": "<SHA-256 of the recording the reviewer played>",
    "kind": "video",
    "run": "<run from current success receipt>",
    "marker_at": "00:00:05",
    "review": "<what was seen and the outcome demonstrated by the recording>"
  }
}
```

Omit `prototype` only for an ordinary topic without an approved prototype and compare the behavior with the reviewed brief. For an approved transcript exception use `"kind": "transcript"`, omit `marker_at`, and reference the separate transcript. Set `accepted` to true only after every required case and the recording support the approved behavior and blocking findings are resolved.

Run `flow finish <topic> evidence/review-<run>.json`. Retain the printed Markdown report path. Run `flow report <topic>` to revalidate the currently saved result. A new receipt, failed command, watched source change, changed artifact or changed approval can leave the current result open even when earlier reports remain on disk. Keep failed receipts and earlier evidence.

For every delivery, run `flow complete <topic> --journey <id>` in a fresh process. It revalidates the saved report and prints one `Lens verified` line with the exact report filename. Use it only for this revision and include the link in the same statement as the delivery claim. A checkpoint stores working notes. It cannot grant completion. Legacy standalone reports remain readable. Use a reviewed journey for a new delivery.

The helper checks scope, freshness, hashes, provenance bindings and required review fields. It does not establish a person's identity, play a recording, recognize all manipulations or judge whether a capture proves the promised behavior. Those judgments belong to the independent reviewer. Local proof records assume trusted control of the checkout and the harness.

## Inspect delivery stages

Run these commands in the Home Repo. Replace the example topic, journey and candidate values. The optional PR check uses the live worker for the specified setup topic (default `setup`).

```powershell
$flow = '.agents/skills/lens-flow/scripts/flow.py'
uv run --script $flow stages example --journey export
uv run --script $flow stages example --journey export --repository $repoId --pr 42 --merge $mergeSha
uv run --script $flow record-release example --journey export evidence/deploy.json
uv run --script $flow record-release example --journey export evidence/scheduled.json
uv run --script $flow stages example --journey export
```

Read each field separately. `local` reruns `complete`. `pullRequest` is unchecked unless you specify an exact repository, PR and merge SHA. It requires a [live approval](pr-review.md). `deployment` describes the last independently observed activation or rollback. `production` shows the latest accepted observation for each trigger on that activation, including failed outcomes. A new activation clears those current observations. Missing evidence means unconfirmed. Inspect the timestamps and revisions. These are independent records and may refer to different commits.

For each event, retain a private JSON manifest and a separate normalized provider readback under the selected journey's `evidence/`. For example, use the following shape for `evidence/scheduled.json` after recording deployment `release-8`. Replace the sample values and hash the exact readback file.

```json
{
  "topic": "example", "journey": "export", "repository": "<repository ID>",
  "target": "export-service", "environment": "production",
  "deployment": "release-8", "revision": "<full lower-case Git SHA>",
  "kind": "runtime", "trigger": "scheduled", "outcome": "passed", "run": "job-312",
  "observed": "2026-04-04T09:15:00Z", "observer": "Alex", "reviewer": "Sam",
  "finding": "The scheduler started job 312 and the consumer opened the new export.",
  "capture": {"path": "evidence/scheduled-readback.json", "sha256": "<SHA-256>"}
}
```

- For `deploy` or `rollback` omit `trigger`, `outcome` and `run`. Use a unique deployment ID for each activation. Record in observation order with timezone-aware timestamps. Track one repository and target per journey. A bound product requires a registered repository from that product.
- The readback JSON repeats all manifest fields except `observer`, `reviewer`, `finding` and `capture`. Include a `source` string identifying the independent system of record and a `downstream` string describing the observed effect. Keep the original provider response available privately for the reviewer.
- For `runtime` use the actual `manual`, `scheduled`, `event` or `interactive` trigger, the provider run ID and `passed` or `failed`. Use a distinct execution for every claim. A manual success cannot establish scheduled behavior. A process exit alone cannot establish the downstream result.

The helper reopens the local release history, manifests and capture hashes on every read. It depends on independently collected provider evidence and trusted reviewers. It cannot authenticate the author's identity or discover intervening deployments on its own. Recording an observation never deploys code, votes, or closes a journey.
