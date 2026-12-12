# PStack sources for Lens

Lens adapts [PStack for Claude Code and Codex, v0.9.185](https://github.com/michael-denyer/pstack-claude/tree/9f54600a9446925935fd23ce4454272769a2b9d2/plugins/pstack/skills) by Lauren Tan and Michael Denyer. The source revision is `9f54600a9446925935fd23ce4454272769a2b9d2`. All paths below are relative to the upstream `plugins/pstack/skills` tree.

| Local material | Upstream sources |
| --- | --- |
| [Setup PStack](setup-pstack/METHOD.md) | [`setup-pstack/SKILL.md`](https://github.com/michael-denyer/pstack-claude/blob/9f54600a9446925935fd23ce4454272769a2b9d2/plugins/pstack/skills/setup-pstack/SKILL.md) |
| [Development](poteto-mode/METHOD.md) | `poteto-mode`, `interrogate`, `principle-prove-it-works`, `principle-separate-before-serializing-shared-state`, `principle-sequence-verifiable-units` |
| [Feature](poteto-mode/playbooks/feature.md), [bug fix](poteto-mode/playbooks/bug-fix.md), [refactoring](poteto-mode/playbooks/refactoring.md) | Corresponding files in `poteto-mode/playbooks`, plus `principle-fix-root-causes` and `principle-attack-the-premise` |
| [Design](architect/METHOD.md) and [regression testing](tdd/METHOD.md) | `architect`, `arena`, `principle-model-the-domain`, `tdd` and `principle-test-behavior-not-implementation` |
| [Verification](create-verification-skill/METHOD.md), [maintenance](maintain-verification-skill/METHOD.md) and templates | `create-verification-skill`, its `references/feature-map-example` directory and `maintain-verification-skill` |
| [Technical writing](technical-writing/METHOD.md) | [`technical-writing/SKILL.md`](https://github.com/michael-denyer/pstack-claude/blob/9f54600a9446925935fd23ce4454272769a2b9d2/plugins/pstack/skills/technical-writing/SKILL.md), `unslop`, `how`, `why`, `teach`, and the local architecture and verification adaptations above |

Lens uses local Markdown methods, the host's delegation tools, project settings and the reviewed Lens brief. The adaptation limits work to local implementation and proof, folds supporting procedures into these methods and replaces the sample application with reusable templates. No upstream installer is required.

Setup PStack adapts upstream's existing-choice discovery, available-model checks, per-role models, panels and effort to the reviewed Home Repo workflow settings. Project settings apply through the bundled Lens methods. Runtime-wide sheets, hook configuration and installer steps are outside this adaptation. The pinned [repository license](https://github.com/michael-denyer/pstack-claude/blob/9f54600a9446925935fd23ce4454272769a2b9d2/LICENSE) is MIT, copyright 2026 Lauren Tan and Michael Denyer.

The [MIT license](poteto-mode/references/licenses/LICENSE), [upstream notice](poteto-mode/references/licenses/NOTICE.md), [Cursor team kit license](poteto-mode/references/licenses/LICENSE-cursor-team-kit) and [Thermos license](poteto-mode/references/licenses/LICENSE-thermos) are verbatim copies from `poteto-mode/references/licenses`. The upstream notice describes the broader distribution.
