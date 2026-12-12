# One journey at a time

Run the commands yourself inside the harness. Use the target Home Repo as the working directory, with the local `flow` command from [Lens Flow](../SKILL.md). Everything below stays inside this topic. Never repurpose a user's feedback, example, or prior approval for another product.

## Decide what to try

Start with [discovery and the interview](decide.md). Identify the person, starting state and observable outcome. Check the actual source for an existing implementation or a competing change. Resolve business decisions in conversation. Read the [prototype method](../methods/pocock/prototype/METHOD.md). Offer the user a small choice with trade-offs.

- Extend an existing app in an isolated worktree with a mock data boundary when reusing its real controls, navigation or accessibility matters. Identify changes that could be kept.
- Create a disposable prototype in the same interaction surface for a faster or safer experiment. For an agent skill, run it in the harness. A web preview is appropriate only when it represents the real journey.

Identify costs, data risks, irreversible prerequisites and anything that needs separate permission. Record the agreed objective and applicable constraints for **just this journey**. Explicitly carry in relevant organization, platform, privacy, growth and evidence requirements. Verify this selection against the parent plan with the user. Include every relevant decision and scoped exception. `--decision` pulls in prerequisites. Global unknowns still block delivery. Each journey needs distinct success and boundary examples. Add named examples to the topic plan for separate journeys and map them to local names, for example `--case success=save-line --case boundary=empty-line`.

```text
flow journey <topic> <id> --outcome "…" --why "…" --constraint "…" --decision d1 --decision d3 --case recovery
```

The folder is `.lens/<topic>/journeys/<id>/`. Keep approvals there. Video is the default. Only for an explicitly approved nonvisual CLI or library exception supply `--recording transcript --exception "reason and substitute evidence"`. Never choose that exception for UI or harness work.

## Present the current revision

Prepare only the current stage. Run `flow present <topic> <id> <stage>` and retain its returned revision privately **before** showing the material. Ask for one decision in ordinary conversation. Offer approval, a local revision or a pause. After the user explicitly approves the displayed version, run the following with its exact revision.

```text
flow approve <topic> <id> <stage> <revision> --by "…" --reason "what they chose and why"
```

Do not substitute the latest token, infer authorization from a compliment or turn design approval into development approval. If a revision, scope or decision changed, present the changed part again. Use `flow status <topic> --journey <id>` before resuming or continuing a handoff. Revise the local draft in place. A material change in purpose warrants its own scope. Prior approvals and snapshots are retained. Follow these stages in order.

| Stage | What to show and retain |
| --- | --- |
| `approach` | Record the prototype choice, trade-offs, constraints and risks in `approach.md`. Get approval before building it. |
| `journey` | Let the user try the whole prototype. Collect and resolve feedback, then approve the version, business logic, BDD cases and edge behavior together. |
| `architecture` | Put viable implementation options in `architecture.md` with the recommendation, cost, risks, scaling path and trade-offs. Explain the effect of defaults and exceptions. Get a decision on the implementation proposal. |
| `development` | After independent review, offer to hand off only this journey, keep iterating or stop at the approved plan. An explicit request to build the current reviewed scope is required. |

## Combine reviews when authorized

One conversation can cover several decisions. Keep the same approach, prototype, Mermaid flow, BDD cases, architecture and ticket files. An approved CLI transcript can document a nonvisual journey. Record that choice in the scope. It still needs the actual observed run and downstream readback.

Use `flow present <topic> <id> combined` to prepare the exact design and ticket revision. Review the materials and generated delivery packet with the user. Run `flow approve <topic> <id> combined <revision> --by "…" --reason "…"` only for the scope they authorized. When the instruction explicitly covers local implementation too, include `--authorize-development` on **both** commands and record the basis. Never infer that authority from combining meetings. Honor prior explicit authority for the same scope without inventing new decisions.

Obtain independent review of the current design and tickets. Run `flow review <topic> --journey <id> --accepted --by "…" --result "…"` only after clearance. Without combined development authority, present and approve development separately. Resume at handoff and dispatch. Combined acceptance never replaces PStack checks, individual ticket acceptance, integrated reruns, independent review of the result or final proof. Changed design inputs or ticket assignments require a new presentation.

## Run a short feedback loop

Use ImageGen for UI layout alternatives early. Choose a layout with the user, then build the interactive version using mock data where useful. A picture cannot replace the working journey. Have the user try it without instructions, labels explaining the test or narration of implementation steps. Keep information and controls minimal.

When the user points, describes a confusing element or shares a screenshot, identify the affected state. Save their place before changing the draft. Resolve ambiguity with a short choice if necessary. Make the smallest change and restore their inputs and location. Styling and layout are discretionary when the interaction stays the same. Before adding any control, step or visible information, explain the need and ask. Before changing approved behavior, ask even if the change removes a step. Revisit only affected approvals.

Save the runnable prototype and its relevant files under `prototype/`. Describe the interaction contract, exact entry point, mock data, reset and resume procedure in `prototype.md`. For harness conversations capture the actual transcript. For in-app work also freeze the exact base revision and reviewed patch or worktree snapshot. Keep credentials, personal data, large dependency trees and unrelated files out. A saved snapshot preserves the files you place here. It cannot restore an external app or database by itself.

Save a checkpoint after meaningful turns and before yielding, including during unfinished prototypes. The app or harness driver should restore the identified step and safe mock inputs directly. Add `--blocker "…"` or repeat `--watch` for an important source or binding. Checkpoint even when feedback leaves the decision open.

```text
flow checkpoint <topic> --journey <id> --step "…" --version "…" --inputs '{"line":7}' --next "…" --watch repo:<repo-id>:src/file
flow restore <topic> --journey <id>
```

Outside a journey omit `--journey <id>`. Add `--revision <hash>` to retrieve an earlier checkpoint. With no relevant change, pick up directly. If changed, describe the specific difference and let the user choose between the saved version in an isolated preview or the current draft with their previous inputs. Keep the original. Never silently reset, replay a side effect or treat a saved preview as approval.

## Review business behavior as it emerges

Show just the relevant Mermaid flow, one or two Given/When/Then examples and an edge decision as the person tries each point. Embed the actual flowchart in chat. Keep the source in `logic.mmd` beginning with `flowchart TD` or another supported flow direction. Include decision outcomes and failure paths. Record each case's `observe` in the plan. Use the same words for the three steps in `scenarios.feature` with one plain Scenario for each local case key.

```gherkin
Feature: Save a marker
  Scenario: success
    Given A selected line
    When I mark it
    Then Returning opens that line

  Scenario: boundary
    Given No selected line
    When I mark it
    Then My previous marker stays unchanged
```

Replace that illustration with the actual agreed behavior. Confirm shared understanding of each rule. Verify the Mermaid renders and the cases express the business logic. Matching text alone cannot decide either. Include a case for any material risk of a false success.

After the architecture decision, [turn the decisions into a spec, stories and tickets](tickets.md). Give the user a short review of the outcomes and dependencies for this journey. Send that breakdown, scoped decisions, reviewed material, constraints and evidence for [independent review](decide.md). Check for missing requirements from the parent plan and unrelated scope. Resolve findings, then run `flow review <topic> --journey <id> --accepted --by "…" --result "…"`. Present the development decision. After its approval run `flow handoff <topic> --journey <id>`. Use the [build guide](build.md) and [proof protocol](proof.md) with the same journey throughout.
