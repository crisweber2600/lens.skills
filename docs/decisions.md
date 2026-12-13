# Lens decisions for review

## Confirmed in the design conversation

- Lens lives in a Home Repo. Its skills run in the coding harness and carry their own BMad, Grill with Docs, Wayfinder and PStack methods. The Python helper owns durable state.
- Verified behavior on main counts as implemented. Work on a branch stays separate. Production status requires evidence for that product and feature. **Awaiting release** and **Rolled back** are different, even when main and production point at the same pair of commits.
- Keep technical facts shared and business decisions product-specific. Preserve both sides of a discrepancy. Code establishes actual behavior and the approved rule establishes intent.
- Review one journey at a time. Ask before adding controls, steps or displayed information. Accept feedback at the current step. Get separate approval for a prototype approach, the journey and its business rules, architecture, and starting development.
- Repair failures within authorized scope, repeat verification and preserve evidence. Bring the user in only for an actual blocker or decision.
- Aspire and OpenTelemetry remain application defaults. The skills package has no services to host or trace. Its evidence is a clean installation, real conversations, executable scenarios and observed downstream state.

## Implementation choices made under delegated authority

| Choice | Reason and trade-off |
| --- | --- |
| Keep three chat entry points for setup, flow and one-pass refresh | A user can start from a Home Repo or invoke maintenance directly. A scheduler can call the same operation without adding a background service. |
| Bundle Matt Pocock's engineering setup and PStack model setup in the same conversation | One reviewed `lens-workflow.json` can hold Home Repo defaults and product exceptions. The harness applies supported settings locally and preserves existing project guidance. |
| Keep local ticket drafts available without a provider account | The default is private Markdown. A configured tracker gets a preview with stable keys. An authorized harness handles external writes and rereads the results. A local reference check alone cannot confirm an issue exists. |
| Separate story review, issue publication and development | A reviewed plan can be tracked before a user decides to build. A published issue grants no implementation authority. A changed ticket breakdown reopens design review. |
| Unlock dependent tickets with current reviewed evidence | Rerunning prerequisite checks may invalidate downstream work. This costs extra runs when shared code changes and protects the final integrated claim. |
| Use local Git history and structured, cited product evidence | No provider account is required. An agent or authorized integration has to obtain current PR, deployment and business evidence. A branch name or green build alone cannot establish deployment. |
| Keep the shared map and wiki reviewable in Git | Separate checkouts need synchronization. A local result makes no claim about someone else's checkout. |
| Make Lens the default in each approved Home Repo | A short project instruction and two Codex hooks cover new sessions and ordinary prompts. Keep user settings and separate checkouts untouched. Each person reviews new or changed hooks. Trust, topic selection and delivery approvals remain separate. |
| Build the wiki on first setup and on each addition | Index local Git first. The harness then applies the three bundled documentation methods to current evidence. Keep shared implementation notes separate from each product's domain rules. A changed main revision reopens its reviews. |
| Prepare Aspire in application Home Repos | Use the installed CLI or its official user installer. Stage agent initialization separately to avoid global agent configuration. Keep existing skills and flag incomplete installations. Offline teams can defer this step. |
| Use the Home Repo's Aspireify skill for brownfield applications | The harness examines real launch and configuration conventions before proposing a graph. Scope the handoff to the selected product. Reuse a wired host and use Aspireify for the first wiring of an existing application. The approved graph feeds the Lens writer or the native Aspire workflow. |
| Choose integrations by workload and dependency | Look up the current catalog, check compatibility and preserve native launches. The managed C# host adds a .NET SDK prerequisite for orchestration. It can connect polyglot services without rewriting them. Changes to an existing host or service bindings need a reviewed proposal. |
| Scope delivery by journey and its prerequisite decisions | An approved slice can proceed while unrelated work stays open. Changing a prerequisite requires reviewing the affected scope again. |
| Split proof between repeatable checks and independent observation | Hashes detect stale artifacts. A reviewer still needs to judge the recording, actual outcome and test assertions. |
| Preserve the original setup and prototype evidence in private notes | Releases contain reusable skills and licenses. They exclude project conversations, fixtures, personal paths and generated evidence. |
| Make named journeys the default on all new plans | A clean conversation showed how easily an agent can omit a flag. The helper now requires approval even if the agent omits it. Old standalone plans retain their original format. |
| Require one product for an ambiguous Home Repo | A shared checkout does not tell Lens which business rules apply. Pick the product once and keep that binding with the topic. |
| Put a narrow objective and applicable constraints on each journey | A parent outcome can include unrelated work. The reviewer must compare the scoped copy with the parent decisions and catch omissions before development. |
| Keep approval tied to the exact version shown | Changing the draft blocks a stale handoff. Editing a prerequisite through Lens reopens dependent decisions. Legacy answers need a first review because they have no saved prerequisite fingerprint. |
| Save mock inputs, steps, source hashes and prototype files | Lens can identify changed work and offer the earlier version. The harness or app supplies the adapter that restores an actual screen or database. |
| Preserve the last confirmed deployment and approved rules on loss of evidence | A missing provider feed must not look like a rollback or policy change. Complete rule sets are authoritative. An explicit empty rule list clears the selected product's prior rules. |
| Separate receipts from independent review | A successful process can still fail to save data. Compare the actual stdout, independent readback and recording. The newest started check owns the current result even if an older command completes later. |
| Recheck evidence at delivery | Combining review decisions preserves the ticket assignments, independent reviews and assembled verification. Completion reopens current evidence so a changed capture invalidates earlier acceptance. A trusted Stop hook can request a correction when it spots an unsupported claim. |
| Use private workspaces for local state | Local ignore rules keep records out of normal Git adds. Filesystem access and authentication remain with the host. Coordinate changes to a single topic and use separate checkouts for different users. |
| Confirm the working trunk per repository | Discover the branch during setup. Use it consistently for source documentation, AppHost discovery and pull requests. Older maps retain `main`. |
| Separate observation, subscription and vote permission | Use event delivery, trusted CI, a tested merge against its baseline and independent review. Active approval requires an exclusive merger that verifies the exact pair live. No worker can merge. |
| Keep production outcomes separate | The journey report proves the approved local scope. Inspect PR approval, deployment and each runtime trigger independently. A rollback clears current runtime confirmation. |
| Keep deployment evidence provider-neutral | No hosted service or background process is installed. A scheduled offline run refreshes existing evidence. Provider queries need a configured harness with appropriate access. |

The delegation to make these decisions applies to developing Lens in this workspace. It grants no authority to approve future users' journeys or to publish, deploy, migrate or register their repositories.
