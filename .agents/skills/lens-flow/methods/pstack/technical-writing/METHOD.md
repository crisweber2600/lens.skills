# Write and check the technical overview

Use this method after repository reconnaissance and when reviewing the wiki that Setup Lens produces.

## Choose the reader's purpose

Use explanation for the architecture, reference for lookup, and how-to instructions for a known goal. If a tutorial exists, link it where a reader needs practice. Keep each section focused on one purpose. Lead with the component and its role, then walk through what happens from input to result. Define terms on first use and use a diagram only where it clarifies the flow.

Use the trace in [Architect](../architect/METHOD.md) to name callers, data owners, downstream consumers, and observed failure or retry paths. For how it works, follow the implementation at the inspected revision. For why it works that way, cite an ADR, commit, or maintainer decision. Mark an inference as such when the record leaves the reason open.

Name the real commands, paths, interfaces, and settings. Put prerequisites and conditions before the instructions they govern. Use numbered steps for procedures and lead each step with its action. State the expected observable result. Cut filler and preserve material uncertainty and source links when editing.

## Check the page

Review the paths, links, version scope, commands, and assertions against their owning sources. Use the [verification method](../create-verification-skill/METHOD.md) or [existing guide](../maintain-verification-skill/METHOD.md) when safe execution is in scope. Start from the normal entry point, observe the result, and independently check the downstream effect. Record the revision and any required prerequisite. Label coverage as static inspection when execution is unavailable or outside the task. Use the [wiki evidence contract](../../../references/wiki.md#supply-reviewed-evidence) for any verified feature or release claims.
