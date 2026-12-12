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
| Use local Git history and structured, cited product evidence | No provider account is required. An agent or authorized integration has to obtain current PR, deployment and business evidence. A branch name or green build alone cannot establish deployment. |
| Keep the shared map and wiki reviewable in Git | Separate checkouts need synchronization. A local result makes no claim about someone else's checkout. |
| Scope delivery by journey and its prerequisite decisions | An approved slice can proceed while unrelated work stays open. Changing a prerequisite requires reviewing the affected scope again. |
| Split proof between repeatable checks and independent observation | Hashes detect stale artifacts. A reviewer still needs to judge the recording, actual outcome and test assertions. |
| Preserve the original setup and prototype evidence in private notes | Releases contain reusable skills and licenses. They exclude project conversations, fixtures, personal paths and generated evidence. |

The delegation to make these decisions applies to developing Lens in this workspace. It grants no authority to approve future users' journeys or to publish, deploy, migrate or register their repositories.
