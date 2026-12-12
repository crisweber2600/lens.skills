# Feature

1. Trace every entry point and downstream consumer affected by the reviewed outcome. Apply [Architect](../../architect/METHOD.md) to choose the state representation, interfaces and boundaries.
2. [Divide the work](../METHOD.md#divide-the-work). Settle shared data and ordering constraints before dependent work begins. Assign coupled changes to one owner. Include the chosen structure and the evidence required for each unit in the assignment.
3. Run a check that distinguishes the new capability from the previous behavior. Capture the mismatch. Include the adjacent case where the action should be rejected or have a different effect.
4. Build the smallest end-to-end change that satisfies the first example. Verify it before adding the next behavior. When changing a shared component, inspect and exercise all affected callers. For retried operations, test the effect of repeating or resuming the action.
5. [Verify the integrated result](../METHOD.md#verify-the-result) and [obtain independent review](../METHOD.md#challenge-the-implementation). Report what the user can do, why this design was chosen, what each check established and which decisions remain open.
