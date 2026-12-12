# Try a business rule

Name the question in the user's language. Check current behavior in the selected project. Flag differences between the code and the user's intent. Show a compact Mermaid flowchart of the relevant branch in chat and check your understanding.

Model only the states and transitions needed to resolve this question. Use a small local function or state machine and synthetic inputs in the [agreed trial location](METHOD.md). Drive the rule through the [current journey](UI.md) when possible. Keep diagnostic output and controls outside that journey.

Try the expected action and a plausible boundary or rejected action. Show concise Given, When and Then scenarios alongside the observed outcomes. Ask what should happen in the unresolved case. Revise the rule and diagram together. Save the agreed scope and the checks that can distinguish success from a false positive on the current decision. Review the rule with the user before handoff.
