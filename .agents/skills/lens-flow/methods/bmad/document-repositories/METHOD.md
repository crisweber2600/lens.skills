# Document a repository

At initial setup, apply this method to each registered repository in scope. When adding a repository, apply it to the new repository and trace any documented paths that now cross into it. Use the repository ID and the inspected revision for each source pointer.

## Reconnaissance

1. Start with the tracked tree, project instructions, README, build and run declarations, CI, existing architecture notes, ADRs, and tests. Read the files behind those leads. Group a large repository by runnable entry point or independently owned subsystem, then ask bounded factual questions for each group: where does it start, what does it do, what owns the state, and what depends on the result?
2. Trace the real entry point through wiring and implementation to the observable outcome. Follow dependencies across repository boundaries only where the evidence supports the link. Find which tests cover the path and what their assertions establish. Record examined coverage and gaps. A tree listing, manifest, or test name alone shows where to look.
3. Keep a source pointer beside each material claim. For code, use the repository ID, full revision, path, and relevant lines or symbol. For documents, use a stable path or link plus a section. Record conflicting accounts and missing access separately from established facts. Trace historical rationale to the decision or change that records it.

## Ingest and summarize

Summarize existing material in place. Retain its scope, conditions, and attribution. Link to the source rather than copying private material or exposing local checkout paths. Distinguish documented intent, observed code, exercised behavior, and deployment evidence. Read a decision in its owning record before attributing it to a product.

Capture project context that helps a reader or agent navigate or verify the repo. Include source-backed warnings about generated files, ownership, non-obvious commands or prerequisites, and known pitfalls when they change how someone works. Preserve existing instruction files. Put any proposed migration in the findings.

## Index and review

Give each repository overview a concise entry in the wiki index. Use links from product pages to the repositories that support them, and point from the overview to the authoritative source for detail. For a long source document, link directly to the relevant sections and preserve the original. Order a walkthrough by a few entry points and then by concern so a reader can follow each mechanism across files. Apply [writing for agents](../../pocock/writing-for-agents/METHOD.md) and [technical writing](../../pstack/technical-writing/METHOD.md) while shaping the overview.

Review the result for evidence gaps, missing entry points or downstream consumers, unresolved links, and unclear structure or prose. Apply the [Lens adversarial review](../review/lens-adversarial.md) to high-impact claims. For each finding, name the page and claim, explain the issue, and point to the evidence or missing check. Correct substantiated findings before using the page.
