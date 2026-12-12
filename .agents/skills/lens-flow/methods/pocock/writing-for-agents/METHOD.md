# Make the wiki navigable

Use this method when turning repository findings into Home Repo wiki pages and links.

- Give each fact one authoritative home. Point to the owning source for commands and configuration. Explain a non-obvious prerequisite or exception where a reader first needs it. Keep the index short and use meaningful links that say what to open and when.
- Start with the reader's task or the problem the repository solves. Introduce each concept before a flow, guide, or example depends on it. Keep lookup material near the symbol, interface, or configuration it describes.
- Use the published names in code and the owning glossary for domain concepts. Use [Domain Modeling](../domain-modeling/METHOD.md) to locate the right context and distinguish its terminology from terms with different meanings elsewhere. Link existing ADRs where the reasoning matters. Record an unresolved definition or proposed decision as a finding for the owner.
- Keep evidence gathering and page shaping distinct. Use the inspected material to support the opening and each following section. When a needed example or conclusion lacks support, verify it against the source or leave the gap visible.
- Check each link and referenced heading. Compare commands and examples with the owning source and [verify runnable instructions](../../pstack/technical-writing/METHOD.md#check-the-page). Keep any observed issue attached to the relevant entry.
