# Regression test

Make the defect executable before changing production code. Use the closest existing test that can exercise the affected contract with realistic input. When a new test needs extensive unrelated setup, use a focused script or repeatable manual reproduction and record its limits.

1. Derive the expected result from the promised behavior. Assert public output, the error a caller receives or state available to a second reader. Keep the check independent of private helpers and internal call order.
2. Run against the broken version. Save the actual mismatch. If it passes or fails for a different reason, correct the setup or assertion before touching the implementation. An unavailable prerequisite leaves the failing baseline unproven.
3. Apply the focused correction. Rerun the same check without weakening its expectation, then exercise neighboring behavior. Keep a deterministic regression test when practical.
4. Inspect the assertion with two questions. Would a wrong value, omitted effect or duplicate effect fail it? Would changing only the internal structure keep it green? Refine the check when either answer is no. Return to the [bug fix](../poteto-mode/playbooks/bug-fix.md) for the original reproduction and review.
