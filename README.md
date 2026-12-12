# Lens Flow

## Set up a Home Repo

Open the folder you want to use as your Home Repo in your coding harness. With [Lens installed](#install-lens-in-another-project), try a message like this.

> $setup-lens Look in D:\Projects and suggest which repositories belong together.

Lens shows a draft grouped by product. You can change the selection or ask for clearer wording in the same conversation. A repository used by two products gets one entry. When two checkouts point at the same network origin, choose the local path you want. You can also start with an empty Home Repo.

Only an explicit approval of the current draft saves registrations. Lens reopens `lens-repositories.json` to verify the result. Adding repositories preserves prior registrations. The map can be shared through Git. Local paths, approvals and recovery data stay in ignored setup directories under `.lens/`. Lens does not stage or push the map.

Discovery uses Git metadata, folder structure and local `package.json` file dependencies as clues. Folder scans skip hidden directories, linked paths and dependency trees. You can give Lens explicit checkout paths and HTTPS or SSH Git URLs. Supply likely local paths to find matching checkouts. Lens shows you the reuse choice or a proposed clone destination before you approve. Keep credentials out of URLs. HTTPS cloning uses isolated Git configuration with redirects disabled. Use an existing checkout or configured SSH access for a private source.

Setup refreshes the [Home Repo wiki](.agents/skills/lens-flow/references/wiki.md). Existing instructions, skills and documentation stay in place. Lens proposes a migration separately and asks before copying material.

If the harness hasn't refreshed its skill list, point it to [Setup Lens](.agents/skills/setup-lens/SKILL.md).

## Refresh the wiki

> $lens-refresh Check the work in progress and what has actually shipped.

The wiki separates Git structure and unmerged work from each product's plans, business rules, observed behavior and confirmed production releases. Local Git supplies revision history. The harness checks authoritative project sources and maintains `lens-evidence.json` with shareable facts and references. Review the changes before sharing. Keep personal paths and private conversations out of that file. Missing evidence can surface a discrepancy and keep an earlier approved rule or deployment visible while it is reconciled.

Lens refreshes at registration, session start or return, and verified delivery. To refresh local inputs once, run the following from the Home Repo. Add `--product "Name"` for one product. A scheduler can run the same command with `--unattended`. It leaves findings for the next relevant session. No background job is installed.

```powershell
python -B .agents/skills/lens-flow/scripts/refresh.py --json
```

This pass uses local `main` and cached branches. Keep your checkouts up to date. Review provider records with the harness when they are available. A new deployment, PR change or business decision is visible to the offline helper only after its evidence is supplied. Resolve warnings before treating the wiki as current. Exit 2 signals a pass with warnings.

## Explore an idea

Start in a Codex chat opened in this folder. Try this prompt with your own idea.

> Use $lens-flow. I lose my place when I put a long transcript down. Help me explore how to pick it up again.

Talk through possibilities for as long as you want. When one stands out, say which one to pursue. **Grill with Docs** is the default. For a larger set of dependent questions, ask for a **Wayfinder** map. Each interview on that map still uses Grill with Docs.

Try [one journey at a time](.agents/skills/lens-flow/references/journey.md). Choose whether to try a disposable prototype or extend an isolated copy of the app. Point out a confusing step in chat and retry from the same place. Review the relevant business flow, scenarios and edge cases as you go. Styling is flexible. New controls, steps, information or changes in behavior need your approval.

Approve the implementation approach after trying the journey. A separate development decision sends only the selected scope, approved prototype, decision prerequisites and examples to **PStack**. An independent reviewer checks the actual outcome, downstream state and video against those decisions. Lens keeps earlier attempts and checks the saved evidence again on request.

Lens flags a default that would add work without helping your goal. It explains why, recommends a scoped exception and suggests a useful check. Your decision travels with that topic. For example, Aspire and OpenTelemetry are application defaults. For Lens itself, the proof is a clean installation, a real conversation and a working handoff.

To pause, just stop. In the next chat, say “Use $lens-flow to resume my transcript idea.” If the skill list predates this project, point Codex to [the skill](.agents/skills/lens-flow/SKILL.md).

## What carries over

Each topic has a local folder under `.lens/` in the target project. The agent maintains it as you talk. New sessions start without prior topics. Describe the topic to resume it. If several match, Lens asks which one you meant before reading the notes.

| File | What you can check |
| --- | --- |
| `ideas.md` | Your original goal and the chronological BMad log, with ideas credited to their source |
| `plan.yaml` | The chosen outcome, parked ideas, decision dependencies, reasons and acceptance examples |
| `checkpoint.json` and `checkpoints/` | Current and earlier stopping points, mock inputs and watched revisions |
| `journeys/<id>/` | One set of reviewed decisions, prototype files, Mermaid flowchart, scenarios and approvals |
| `snapshots/` inside a journey | Retained versions of the trial files |
| `decision-review.json` and `brief.md` inside the scope | Independent decision review and the exact handoff |
| `success.json`, `boundary.json` and `attempts/` | The latest command receipts and earlier attempts |
| `evidence/` and `verification/` | Observed effects, reviewed recording and revalidatable report |

The notes stay out of Git here. They can contain personal ideas and command output. Avoid secrets. Use separate private checkouts for different people. Keep one writer per topic when changing decisions. The helper binds review and proof to the project path, topic and reviewed content. Moving a topic requires a new review. Use [the proof protocol](.agents/skills/lens-flow/references/proof.md) to see how the reviewer checks the recording, implementation and downstream behavior.

New plans require a journey for delivery. Older standalone plans can resume in their existing format. Use `flow journey` to scope one before a new build. Use the decision commands for edits so Lens can reopen dependent answers. When upgrading a legacy map, review previously typed answers against their prerequisites. Earlier handwritten decisions lack those fingerprints.

## Install Lens in another project

Run `python tools/package.py` here and extract `dist/lens-flow.zip` at the destination root. For a manual install, copy `lens-flow`, `setup-lens` and `lens-refresh` together under `.agents/skills/`. The archive includes their local helpers, methods and licenses. Preserve any local customizations when upgrading. Keep project settings and sessions in their own projects.

Lens ships the [BMad, Matt Pocock and PStack methods it uses](.agents/skills/lens-flow/methods/SOURCES.md). It needs no globally installed skills, plugins or profile configuration. Setup uses Git and Python 3.11+. Lens Flow also uses PyYAML 6. With `uv` available, verify the local methods from the project root.

```powershell
uv run --no-project --python python --script .agents/skills/lens-flow/scripts/flow.py methods
```

The first run can download PyYAML into an isolated environment. The target project's dependencies stay untouched. For offline use with PyYAML already available, run `python .agents/skills/lens-flow/scripts/flow.py methods`. A missing method means the folder needs to be restored as a unit. This check never repairs the installation from a user profile.

## Verify a change

Run the executable examples from the project root. They exercise the bundled log writer, copied skills and the actual ZIP in disposable projects, including a simulated missing or misleading profile and incompatible project dependencies.

```powershell
uv run --no-project --python python --with pyyaml python -B -m unittest discover -s tools -p "test_*.py" -v
uv run --no-project --python python --with behave --with pyyaml python -B -m behave
```

Then run the [conversation trials](features/conversation.md). The [setup scenarios](features/setup.feature) check discovery, editing and approval. The [recovery scenarios](features/recovery.feature) interrupt a real save and introduce competing edits. A passing command cannot tell you whether the agent listened.
