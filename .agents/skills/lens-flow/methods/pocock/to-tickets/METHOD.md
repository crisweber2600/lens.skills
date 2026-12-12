# Turn a reviewed spec into tickets

Use the reviewed Lens PRD, user stories, and proof plan. Read the relevant project code and respect its glossary and ADRs. Identify the smallest slices that can each demonstrate an end-to-end outcome. Each slice covers the layers required by its behavior and fits a fresh implementation context. If prerequisite work gates a slice, give it a separate ticket with a verifiable completion condition.

Give each ticket a stable ID and an outcome-focused title. Link the stories and reviewed decisions it implements. Describe the behavior from the user's perspective, supply acceptance criteria and identify the entry point and observable effects that will prove it. List the exact IDs of genuine blockers. Keep cross-ticket dependencies acyclic and order blockers before dependents.

When a mechanical change spans the codebase and a vertical slice cannot keep the code working, use expand–contract. Add the compatible form first, migrate callers in verifiable batches, and remove the old form after all batches pass. If an integration branch is required, make the final integrated verification an explicit dependency before claiming completion.

Review the proposed graph and scope with the user in the existing conversation. Resolve unnecessary dependencies, oversized slices, and unclaimed acceptance criteria. Save one local record per approved ticket. A ticket is ready when all its blockers are complete. Approval of the breakdown and authorization to develop are separate decisions.

After development is authorized, pass the eligible slice and its reviewed inputs to the [Lens build process](../../../references/build.md), which uses bundled PStack. A completed slice follows Lens proof and review before it can unblock dependents. Resume from the eligible tickets and verify the integrated outcome against the PRD.
