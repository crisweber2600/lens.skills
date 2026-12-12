# Refactoring

1. Capture the current contract through a characterization test, snapshot or replay of real inputs and outputs. Cover errors and observable state changes. Run the baseline before moving code and confirm that the comparison detects a deliberately different result.
2. Name what will become simpler to follow. Identify the missing structure, state owner or boundary. Apply [Architect](../../architect/METHOD.md) before moving behavior across functions or modules. Keep newly discovered product changes separate for Lens to scope.
3. Remove obsolete branches or wrappers within scope first. Move in small steps, checking the baseline after each. When reshaping an internal interface, migrate its callers together. Inspect references in data, strings, tests and documentation before retiring the old interface. Preserve promised public compatibility.
4. [Verify the integrated result](../METHOD.md#verify-the-result) by replaying the same inputs through the real artifact and comparing observable outputs and effects against the baseline. Investigate every difference. Drop speculative edits that add complexity without making a specific path easier to follow.
5. [Obtain independent review](../METHOD.md#challenge-the-implementation). Report the changed structure, the behavior held constant, the equivalence evidence and what a maintainer now has less to trace.
