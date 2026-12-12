# Methods included with Lens

Lens uses local copies and adaptations of selected upstream methods. Its entry point is [Lens Flow](../SKILL.md). The method documents are internal references so they stay together when the skill folder is copied. Only Lens registers as a skill.

| Source | What ships |
| --- | --- |
| [BMad Core Tools 7.2.1](https://github.com/bmad-code-org/BMAD-METHOD/tree/5b9138e610fb5f9d16e302b4be3f5f031f440864/skills/core-tools) · [license](bmad/LICENSE) · [trademarks](bmad/TRADEMARK.md) | The brainstorming scripts and catalog, chat coaching frames and the adversarial review lens. Lens handles session selection, logging, wrap-up and handoff. Review reports evidence without a quota. |
| [Matt Pocock's skills](https://github.com/mattpocock/skills/tree/26fa27ad68141638ee4bc87a99b37dbca79a13da/skills) · [license](pocock/LICENSE) | Grill with Docs invokes the local Grilling and Domain Modeling methods. Wayfinder uses the session plan as its decision tracker. Research and prototype instructions stay local. Lens also adapts Setup Matt Pocock's Skills, To Spec and To Tickets for project discovery, a reviewed local PRD, and local implementation tickets for PStack. |
| [PStack 0.9.185](pstack/PROVENANCE.md) | Development playbooks, design, TDD, verification, maintenance, templates and original notices. Lens supplies project scope and local handoffs. |

These references are available offline. Running the helper requires Python and PyYAML. The host supplies chat and agent capabilities. Upstream links document provenance only.

| Lens adaptation | Upstream file at the pinned revision |
| --- | --- |
| [Set up Matt Pocock's methods](pocock/setup-matt-pocock-skills/METHOD.md) | [`setup-matt-pocock-skills/SKILL.md`](https://github.com/mattpocock/skills/blob/26fa27ad68141638ee4bc87a99b37dbca79a13da/skills/engineering/setup-matt-pocock-skills/SKILL.md) |
| [Turn reviewed decisions into a spec](pocock/to-spec/METHOD.md) | [`to-spec/SKILL.md`](https://github.com/mattpocock/skills/blob/26fa27ad68141638ee4bc87a99b37dbca79a13da/skills/engineering/to-spec/SKILL.md) |
| [Turn a reviewed spec into tickets](pocock/to-tickets/METHOD.md) | [`to-tickets/SKILL.md`](https://github.com/mattpocock/skills/blob/26fa27ad68141638ee4bc87a99b37dbca79a13da/skills/engineering/to-tickets/SKILL.md) |
