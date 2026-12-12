# Architect

Use the approved scope and the [local development rules](../poteto-mode/METHOD.md). Trace what calls the affected code, where data enters, which component owns each change and who observes the result. Include failure and retry paths.

1. Sketch two plausible designs before editing. Show the types or data shapes, signatures, module boundaries and caller changes. Include the simplest change to the existing design. Identify invalid states each option prevents and the contract each caller must learn.
2. Compare both against the same examples, ownership rules and failure cases. Prefer one owner per state, one clear way to perform each action and the smallest public interface. Parse untrusted inputs at boundaries. Keep simple local logic when another layer would add indirection.
3. For a contested design, write the same task and concrete evaluation criteria for each candidate. Use isolated independent sketches or small disposable probes. Have a separate reader compare the alternatives when available. Test the assumption that would change the choice. Carry across only improvements that fit the chosen design. Record which options were rejected and why.
4. Keep a short sketch and rationale with the Lens notes. At each handoff compare the actual interfaces with the sketch. Record accepted changes and who accepted them. Keep unresolved deviations visible. Return changes to product decisions to Lens before continuing.
