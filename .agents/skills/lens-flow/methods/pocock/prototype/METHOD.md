# Prototype a decision

Identify the question this trial must answer. Use [logic](LOGIC.md) for business rules or [UI](UI.md) for the experience of completing a journey. Combine them when the user needs to try a rule in context.

Offer the smallest useful options. Explain when a standalone prototype would give fast feedback and when an isolated copy of the existing app would better expose real constraints. Recommend one and agree on it with the user. Prototype approval covers the trial only.

- Default to the active project's `.lens/<slug>/prototype/`. Save screenshots, synthetic fixtures, feedback and links with this topic. Keep personal data and examples from other sessions out.
- For an approved in-app trial, work in a dedicated disposable copy or worktree scoped to this session. Preserve the user's working tree and avoid release routes, live services and shared state. Mock data and writes. Keep setup reversible.
- Launch the trial for the user. Preserve a local checkpoint of the current step and inputs so a revision can be tried immediately.
- Record what they tested, what changed, the approved version and any unresolved questions on this decision. Return to the interview before making a product change. A prototype grants no authority to ship or begin development.
