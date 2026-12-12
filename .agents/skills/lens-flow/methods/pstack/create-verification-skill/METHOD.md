# Create a verification guide

Use this method when the brief needs a repeatable way to exercise the real product. Follow the [local development rules](../poteto-mode/METHOD.md). Reuse a working project harness. If the project already has a guide, [maintain it](../maintain-verification-skill/METHOD.md) instead of creating a second one.

## Inspect the target

Read project instructions, launch commands, tests and public entry points. Identify which user path the example requires, how to start a disposable instance, what proves readiness, which inputs are safe, and how to observe the result independently. Establish the baseline yourself. Resolve startup failures within scope or report the precise missing prerequisite.

## Write the guide

Use the project's existing convention for a local verification guide or skill in the affected package. If there is no convention, use a local Markdown guide with a sibling feature map. Keep temporary instructions with the Lens notes when reusable project changes are outside scope. Make each step runnable from an identified directory and replace every placeholder with a verified value.

| Section | What another person needs to reproduce |
| --- | --- |
| Launch | Exact setup and launch commands, isolated data and configuration, seed requirements and an observable readiness condition. For short-lived processes, prepare once and start each drive independently. |
| Doctor | A read-only check of instance identity, revision, readiness, permissions and state ownership. |
| Drive | Exact inputs and stable handles for the user action through the real entry point. Show how to reset to a known baseline between cases. |
| Evidence | Where to capture the action, result, failure output and independent readback of side effects. Observe what a test mode actually skips. Keep external services isolated at an existing boundary. |
| Cleanup | How to stop only processes started for this run, release owned resources and remove disposable state while preserving evidence. Include failed attempts. |
| Helpers | For each helper supplied, document its invocation, inputs and expected output. Test it from the documented location. |

## Map the behavior

Adapt the [index](references/feature-map/index-template.md) and [feature template](references/feature-map/feature-template.md) to the target. Cover the brief's features first. List every known entry point for each, including prerequisites, and mark unexercised routes. Keep feature names and expected results in user terms. A missing fixture belongs in the run findings and setup notes. Preserve the original expectation.

## Prove the instructions

Start clean, launch, run the read-only check, drive a mapped feature, read back its effect, capture evidence and clean up. Confirm the evidence is still readable. Correct and repeat failed steps, including teardown. Record any difference between a substitute environment and the requested target. This run proves the guide's exercised steps. Return to [verification](../poteto-mode/METHOD.md#verify-the-result) for every acceptance example.
