# Lens local release

The three installed skills cover setup, a design and delivery conversation, and wiki maintenance. Start with [Setup Lens](../README.md#set-up-a-home-repo) in a private checkout. Run the coding harness from that Home Repo. Your first trial can use a disposable repository.

## What changed

A new plan needs a named journey before development. Lens retains earlier answers when you choose Wayfinder, keeps other product knowledge separate and saves the current step for retries. The brief contains the approved journey and its prerequisites. A developer gets the reviewed version of the prototype, business rules and scenarios.

```mermaid
flowchart TD
    Setup[Choose project trackers, docs and PStack roles] --> Start[Read current code, wiki and planned work]
    Start --> Interview[Brainstorm and use Grill with Docs]
    Interview --> Map{Useful dependencies?}
    Map -->|Offer Wayfinder and retain answers| Choice[Agree on a prototype approach]
    Map -->|Keep the interview simple| Choice
    Choice --> Try[Try one journey]
    Try -->|Feedback| Revise[Save inputs and revise the affected step]
    Revise --> Try
    Try -->|Journey, logic and examples approved| Architecture[Review the implementation proposal]
    Architecture -->|Approved| Stories[Agree on stories and ticket dependencies]
    Stories --> Review[Independent design review]
    Review -->|User authorizes the build| Build[PStack implements a ready ticket]
    Build --> Evidence{Observed result matches?}
    Evidence -->|Repair within scope| Build
    Evidence -->|Decision needed| Try
    Evidence -->|Ticket accepted| More{More tickets?}
    More -->|Yes| Build
    More -->|No| Integrated[Review the full journey and recording]
    Integrated -->|Verified| Refresh[Refresh local knowledge and keep proof]
```

## Release checks

The Windows trials used Python 3.12, Git, PyYAML 6 and a coding harness without profile methods. The packager checks the [allowlist](../.agents/skills/lens-flow/methods/files.txt) and the two companion skills. Run the [verification commands](../README.md#verify-a-change) to check a fresh build. The original eight journey cases and subsequent tracker trials used separate disposable workspaces.

| What the trial challenged | Observed behavior |
| --- | --- |
| A shared repository and an edited selection | The approved map kept one checkout and both product links. An independent read detected a deliberately faulty implementation. |
| A fresh chat with no skill name | The Home Repo instruction led the agent to bundled brainstorming and a single topic across two turns. Codex CLI discovered both [project hooks](../README.md#follow-lens-automatically) from a nested directory. The CLI left them pending review. The scenarios ran both commands separately. |
| Source review and registration | The installed skill built a cited wiki and flagged a README claim that conflicted with code. Adding a checkout preserved prior source reviews. |
| Aspire setup and service discovery | On Windows, the installed CLI and a fresh isolated install initialized local agent skills. The generated AppHost connected a Node.js caller to Python and a .NET caller to .NET. Both consumers returned HTTP 200 using injected endpoints. |
| Project settings through dispatch | A clean installation retained the selected team, label vocabulary, domain docs and PStack defaults. Provider references were simulated. |
| A blocked ticket and a changed capture | The dependent ticket stayed blocked until independent acceptance. A changed capture blocked it again and prevented an earlier integrated report from passing. |
| Returning after a source or prototype change | The previous step and mock inputs remained available. An unrelated answer stayed settled when a prerequisite changed. |
| An unauthorized interaction | A revised prototype or contradictory boundary scenario blocked the old handoff. |
| False success and competing checks | The readback caught a false save. A later failure stayed current when an older successful check finished. |
| Release, rollback and evidence loss | A newer main revision left production pinned. A confirmed rollback restored the earlier revision. Missing evidence raised a discrepancy. |
| Mismatched proof | The reviewer rejected both deliberately swapped clips. The correctly matched command recordings, run markers and reopened state passed review. |

## Rollout boundaries

- The Git trials ran against disposable local repositories on Windows. Release records were simulated and clone transport was isolated. Test the first authenticated checkout and deployment feed in a controlled project before relying on them.
- Tracker trials covered local Markdown, GitHub, GitLab, Linear and custom routing. They used local previews and fixture links. No remote issues or labels were created. Validate access and read back the intended destination when connecting a real tracker.
- A stock offline installation needs Git, Python 3.11+ and PyYAML 6 available in advance. The host provides the agent, image generation, recording and independent review capabilities.
- Defer Aspire when offline. New CLI downloads, marketplace skills and live catalog lookups require network access. Dockerfile, Go, Java and Rust coverage used source fixtures. Verify the chosen runtime and packages in the target environment before relying on service discovery.
- Keep private sessions on a trusted filesystem with normal file locking, atomic replacement and hard link support. Give each person a private checkout. Git carries shared maps and wiki changes. Coordinate simultaneous edits to one topic.
- Treat the wiki as current only to the inspected revisions and reviewed inputs. The one-shot helper uses local `main` and does not poll an external provider. No publication or schedule is part of installation.
- Lens checks approval revisions, assertions, evidence hashes and run bindings. A reviewer judges semantic correctness, playback and the quality of coverage. Saving prototype inputs cannot reproduce external state without a project-specific restore path.

See [decisions and trade-offs](decisions.md), [the verification protocol](../.agents/skills/lens-flow/references/proof.md) and [repeatable trial instructions](../features/conversation.md).
