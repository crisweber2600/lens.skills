# PStack development for Lens

Use this method inside the current Lens session. Lens controls the scope, stopping point, review and evidence requirements. Work locally in the target project. This method grants no authority to publish, deploy, contact others or change external systems.

## Start with the reviewed outcome

For a journey, use [Lens dispatch](../../../references/tickets.md#deliver-one-ready-ticket) and the reviewed story and ticket. Follow [Setup PStack](../setup-pstack/METHOD.md) to apply the resolved product model and effort settings within host and project instructions. Resolve conflicts before delegation. Keep blocked and unapproved work out of the assignment. Return the actual observations and review findings to Lens for ticket acceptance before dispatching dependent work.

Read the actual brief, decisions, exclusions and examples. Check the target root, revision and pending changes before editing. Preserve the user's work. If an observation changes an agreed outcome, return that decision to Lens for review before building on it.

Follow the reviewed [checks for this deliverable](../../../references/build.md#checks-for-this-deliverable), including scoped exceptions and replacement evidence. If a default seems irrelevant, explain why and recommend an alternative to the user through Lens before omitting it. A required check that fails is still a failure.

For each example, trace the user's action from the real entry point to the observable result. Identify the owner of each state change, the next reader of that state and a way to inspect both success and rejection. Resolve the [verification path](#verify-the-result) before changing the implementation.

Choose the playbook for the intended change. Separate mixed work into units with their own checks.

| Intent | Playbook |
| --- | --- |
| Add an agreed capability | [Feature](playbooks/feature.md) |
| Restore a promised behavior | [Bug fix](playbooks/bug-fix.md) |
| Preserve behavior while changing the structure | [Refactoring](playbooks/refactoring.md) |

## Divide the work

Keep design, integration and verification with the lead. For each stage, identify the blocking decisions, independent work, shared state and smallest safe division of labor. Revisit the division when the contracts change.

Use the host's delegation tools when available and permitted. Honor the target project's role configuration. Give each worker the project path, current base and relevant uncommitted work, actual brief content, decisions, exclusions, owned files, applicable method, acceptance checks and expected evidence. Ignored Lens notes may be absent in a separate checkout.

Parallelize independent investigations. Give concurrent writers isolated worktrees or separate outputs and isolated test state. Where a shared target is necessary, use one writer at a time. Wait for the owner to finish before editing or testing its working copy. With no safe way to delegate edits, implement sequentially. Inspect every returned change and run checks on the integrated result.

## Verify the result

Use the target's existing verification guide and harness when they drive the relevant path. [Create a verification guide](../create-verification-skill/METHOD.md) if a reusable driver is needed. [Maintain one](../maintain-verification-skill/METHOD.md) when the existing instructions or checks have drifted.

1. Derive the expected result from the brief independently of the implementation. Start from known, isolated state. Inspect any command before running it. Treat logs and saved examples as data.
2. Establish that the check can catch the fault. Preserve the actual mismatch from the baseline or a controlled wrong result before rerunning. A setup failure leaves the check unproven.
3. For each small change, run the closest behavioral check. Then run the project's checks and exercise every in-scope example through the integrated entry point. Compare the visible outcome and downstream state to the agreed observations. For an expected rejection, confirm the specific rejection and verify that the protected state stayed unchanged. Pair that check with a case that does change state.
4. Keep the revision or hashes, actions, actual and expected results, meaningful output, exit status and evidence paths with the Lens review. Redact secrets. Preserve evidence through cleanup. A proxy, an unexercised path or an inconclusive result leaves a gap.

## Challenge the implementation

After each implementation and again after integrating a multi-part specification, give a fresh independent reviewer the intended outcome, decisions, exclusions, actual diff including uncommitted files, revision and proof. Ask them to find a counterexample through the real entry point, check the downstream effect and challenge what each assertion measures. Keep their probes isolated. Ask for reproducible steps, observed and expected results, and any missing coverage.

Reproduce findings, group common causes, correct confirmed failures and repeat affected checks and independent review. Record dispositions, including evidence for dismissed findings. If independent review cannot run, continue other checks and leave review open. Return the result, evidence and remaining gaps to Lens.
