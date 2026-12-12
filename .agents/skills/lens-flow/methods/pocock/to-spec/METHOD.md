# Turn reviewed decisions into a spec

Synthesize the selected scope from the Lens decision record, agreed domain language, applicable ADRs, and current project evidence. Use the decisions and examples already agreed in Grill with Docs. If a material decision is missing, reopen it in Lens planning before drafting the affected content.

Write the PRD in the selected topic or journey. Include enough information for a reader to understand the agreed behavior and how to prove it from the normal entry point.

- **Problem and outcome**. Describe what the affected users face and what result they need.
- **User stories**. Use stable numbered identifiers. For each agreed behavior, name who needs it, what they need to do or experience, and why it matters. Cover the approved boundaries and exceptions.
- **Implementation decisions**. Summarize agreed interfaces, contracts, interactions, and tradeoffs using project vocabulary. Reference reviewed decisions and relevant prototype details where they clarify behavior.
- **Testing decisions**. Connect the agreed examples to real entry points and downstream observations. Prefer existing seams that exercise externally observable behavior. Review any proposed new seam with the user if it changes the agreed proof.
- **Out of scope**. Capture the exclusions and deferred decisions that shape delivery.

Review the PRD against the accepted decisions and proof plan before treating it as the basis for tickets. Keep it local unless the user authorizes publication. Revisit dependent stories and tickets when reviewed scope or behavior changes.
