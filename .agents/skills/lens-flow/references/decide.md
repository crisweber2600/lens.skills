# Turn the chosen outcome into decisions

Default to [Grill with Docs](../methods/pocock/grill-with-docs/METHOD.md). Read both [Grilling](../methods/pocock/grilling/METHOD.md) and [Domain Modeling](../methods/pocock/domain-modeling/METHOD.md) with it. These are bundled files. Use the same combination inside [Wayfinder](../methods/pocock/wayfinder/METHOD.md). Suggest a map for a large decision tree, and start a new map only when the user chooses it. Preserve a saved map on resume.

Run once for a new plan, using real values from this session. Omit the route for Grill with Docs or insert `wayfinder` after the slug for a map. Repeat `--question`, `--constraint` and `--park` as needed. Omit unused optional arguments.

```text
flow plan <slug> --outcome "…" --why "…" --question "…" --constraint "…" --park "…"
```

This records the user's selection, closes the BMad log and starts `plan.yaml`. Carry the selected rationale and constraints from that session into the plan. Keep illustrations out of the plan unless the user explicitly makes them part of this product. Quote scalar answers such as "yes" in YAML. Separate parked ideas from work in scope. Use `flow status <slug>` between rounds.

## Grill with Docs

Check the selected project's code, docs and glossary to answer factual questions. Surface discrepancies. Ask the currently independent product questions together in a numbered round. Recommend an answer with its trade-off for each. Wait for the user. Record each settled `answer` and `reason` with source links when available. Follow up with a concrete edge case and recompute which questions are ready. Confirm shared understanding with the user.

Keep tentative terms and choices in this topic. When shared documentation is in scope, capture agreed project vocabulary in that product's glossary and durable, consequential trade-offs in decision records. In a Home Repo keep separate products' vocabularies distinct, including when they share code.

## Wayfinder

Name the destination with the user first. Chart the work breadth-first. In this local adaptation `plan.yaml` is the map and its `decisions` entries are the tickets. Give each a stable key, a named question, `kind` (grilling, research, prototype or task), and `needs` listing prerequisite keys such as `[d1]`. Put in-scope uncertainty that cannot yet be phrased in `unknowns`. Charting ends before resolving user decisions.

On pickup, take a named ready question or the first available one. Claim it with `owner`, then resolve one per session, except for parallel research. Use the focused interview above for grilling. Collect real user feedback on prototypes. Record the answer, reasoning and links on the ticket and release the claim. Revisit unknowns after every resolution. Turn newly clear questions into tickets. An unanswered question, unresolved dependency or in-scope unknown keeps planning open. Keep build tasks out of the decision map.

Resume your own interrupted claim first. If a different owner appears, confirm the work has stopped before releasing the claim. When reopening a decision, move its dependent answers into history and clear their `answer` and `reason` until reconfirmed.

## Check the fit of defaults

Check what the project actually contains and what the user is changing. For each mismatch, briefly explain what the requirement normally protects, why it adds little here and any trade-off. Recommend a scoped skip and a more useful way to prove the outcome. Group related defaults in one question.

Record the proposal as a decision with blank `answer` and `reason` until the user decides. An existing explicit direction counts. Capture the choice, scope and reason on that decision and reflect the alternative check in the examples. If the user keeps the requirement, plan for it. Revisit an exception if the scope changes. A difficult or failing check alone is no reason to skip it.

Aspire and OpenTelemetry are application defaults. A collection of agent skills may have no application to orchestrate or service calls to trace. Recommend a clean installation, a real conversation and an observed handoff in that case. Reassess the application defaults separately if a service enters scope.

## Define proof before development

For applications, carry the approved platform, growth and business constraints into the plan. Apply the defaults and any scoped decisions above. Explain the architecture options and trade-offs for the user's approval. When tracing applies, specify which operation a trace must follow and how to observe its downstream result. For UI work, review one journey at a time with the user, including the relevant Mermaid logic, BDD scenarios, edge cases and accepted prototype. Record the agreed version and planned video proof before handoff.

Write a `success` example and a `boundary` example for the chosen outcome that would catch a plausible false success. Add others for separate observable behaviors. For each, record starting conditions in `given`, the real user action in `when`, the expected result in `then` and the specific check of the resulting state in `observe`.

After a completed interview, including a Wayfinder grilling ticket, dispatch a fresh reviewer with the [local adversarial lens](../methods/bmad/review/lens-adversarial.md), the user's answers, relevant project evidence and assumptions. Record per-ticket findings with the decision. Review the settled plan and its examples before handoff. Resolve material findings, ask the user about changed choices, and have the reviewer recheck. Never substitute a self-review.

Only after the reviewer clears the current plan, run `flow review <slug> --by "reviewer" --result "scope, findings and dispositions"` with their actual findings. This records the result in `decision-review.json` for that exact log and plan. It does not perform the review. Proceed to [PStack](build.md) when the user has authorized development.
