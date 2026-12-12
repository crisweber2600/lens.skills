# Maintain the Home Repo wiki

Run `flow refresh` from the Home Repo for a single local pass. Use `--product` with the registered product ID or name to limit the pass to its product page and its linked repositories. Setup, session return and verified work use the same refresh. An optional harness schedule can run the same command and leave findings for the next relevant session.

The Home Repo map is shared. Local checkout bindings are read only for the current user and matched against the repository identity before Git is inspected. Refresh reads the current local `refs/heads/main`, which may lag the upstream copy. It discovers tracked source layout, potential entry points, architecture documents, build manifests, instruction and skill migration candidates, and unmerged local and cached remote refs. It can operate offline and never changes a checkout. Paths in a technical overview refer to that repository and Git revision. For example, use `git show <revision>:<path>` to inspect a file. Branches, manifests and filenames provide leads for inspection. A filename or merge is insufficient to establish a behavior.

Inspect `wiki/README.md`, `wiki/repositories/<id>.md` and `wiki/products/<id>.md`. These pages are generated. Keep approved manual knowledge in its source documents, and maintain the evidence that links to it. Refresh preserves edited pages and reports a conflict. `wiki/releases.json` retains the last confirmed production checkpoint for each feature and is generated alongside them. Review changes in Git as part of sharing the Home Repo. An unavailable checkout leaves its existing technical overview in place and marks current local discovery unavailable.

## Supply reviewed evidence

The harness can maintain `lens-evidence.json` in the Home Repo. Use the map's product and repository IDs, and a stable lowercase feature slug with hyphens. Each entry needs its own scoped evidence reference. Use a revision, relative document reference, PR identifier, test receipt or production deployment identifier another reviewer can inspect. Only include material approved for sharing. Keep personal paths, credentials, private notes, other topics and raw conversation transcripts out of evidence. The refresh does not open evidence references or execute code from the repository.

Use one JSON object with `"version": 1` and the arrays below. All arrays are optional. Each row requires `product`, `repository`, `feature` and a nonempty `source` string.

| Array | Additional fields | Reviewed source and wiki effect |
| --- | --- | --- |
| `verification` | Full commit SHA in `revision`, `behavior`, optional `paths` array | Corroborate the feature through the real entry point and inspect the downstream result at that revision. Source paths must be regular Git blobs at that revision. Only a match to local main describes current implementation. Keep historical rows to substantiate deployments. |
| `deployments` | Full SHA in `revision`, positive integer `sequence`, `environment`, `action` and `confirmed`. A rollback can include the full `restored_revision` SHA. | Record confirmed deployment receipts from the authorized source. A release names the feature revision deployed. A rollback names the feature revision removed from service, and optionally the revision restored. Use `release` or `rollback`, and `"confirmed": true` only after production verification. |
| `plans` | `description` | Include relevant roadmap or accepted project plan items. |
| `pull_requests` | `state` and `description` | Read the last verified PR state. Use `draft`, `open`, `closed` or `merged`. Closed and merged records appear as history. |
| `rules` | `intent` and `"approved": true` | Link to the product's approved rules or decision records. |
| `usage` | `description` | Cite evidence of that product's use. Shared repository registration supplies technical access and scope. |
| `discrepancies` | Full SHA in `revision`, `description`, `recommendation` | Record where an observed behavior at the named revision conflicts with approved intent. Include enough evidence to reproduce the comparison. Surface current findings in the product that owns the decision. |

Production events use `"environment": "production"` and strictly increasing sequences within each product, repository and feature. Keep the complete history where available. Staging uses its own environment value. Local main implementation with no relevant production confirmation appears as **Awaiting release**. Unresolved production evidence can yield **Production status unknown**. A confirmed release can remain **Live** at its older production revision after local main moves forward. **Rolled back** preserves the deployed revision and shows the restored revision when the receipt confirms it. If the restored revision has verified behavior for the same feature, the wiki shows that as well. Missing or conflicting evidence retains a previously confirmed production checkpoint and raises a reconciliation finding. Reconcile the source records and refresh again. Repeated refreshes with the same evidence are byte-stable.

Periodically compare reviewed wiki evidence with registered local main, open work and trusted project sources. Bring migration candidates and discrepancies to the relevant product session with the revision and proposed next action. Migrations require separate approval.
