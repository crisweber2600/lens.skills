# Lens Flow

## Set up a Home Repo

Open the folder you want to use as your Home Repo in your coding harness. With [both skills installed](#install-lens-in-another-project), try a message like this.

> $setup-lens Look in D:\Projects and suggest which repositories belong together.

Lens shows a draft grouped by product. You can change the selection or ask for clearer wording in the same conversation. A repository used by two products gets one entry. When two checkouts point at the same network origin, choose the local path you want. You can also start with an empty Home Repo.

Only an explicit approval of the current draft saves registrations. Lens reopens `lens-repositories.json` to verify the result. Adding repositories preserves prior registrations. The map can be shared through Git. Local paths, approvals and recovery data stay in ignored setup directories under `.lens/`. Lens does not stage or push the map.

Discovery uses Git metadata, folder structure and local `package.json` file dependencies as clues. It skips hidden directories, linked paths and dependency trees. Supply a build directory directly to scan beneath it. Linked worktrees require their Git metadata inside the supplied folder. Setup works with local checkouts. It does not clone, migrate files or refresh a wiki.

If the harness hasn't refreshed its skill list, point it to [Setup Lens](.agents/skills/setup-lens/SKILL.md).

## Explore an idea

Start in a Codex chat opened in this folder. Try this prompt with your own idea.

> Use $lens-flow. I lose my place when I put a long transcript down. Help me explore how to pick it up again.

Talk through possibilities for as long as you want. When one stands out, say which one to pursue. **Grill with Docs** is the default. For a larger set of dependent questions, ask for a **Wayfinder** map. Each interview on that map still uses Grill with Docs.

Once the decisions make sense, ask Lens to build the agreed scope. **PStack** takes the goal, decisions, exclusions and examples into development. Each example describes what a person does and what to inspect afterward. A reviewer checks that the proof actually covers the outcome.

Lens flags a default that would add work without helping your goal. It explains why, recommends a scoped exception and suggests a useful check. Your decision travels with that topic. For example, Aspire and OpenTelemetry are application defaults. For Lens itself, the proof is a clean installation, a real conversation and a working handoff.

To pause, just stop. In the next chat, say “Use $lens-flow to resume my transcript idea.” If the skill list predates this project, point Codex to [the skill](.agents/skills/lens-flow/SKILL.md).

## What carries over

Each topic has a local folder under `.lens/` in the target project. The agent maintains it as you talk. New sessions start without prior topics. Describe the topic to resume it. If several match, Lens asks which one you meant before reading the notes.

| File | What you can check |
| --- | --- |
| `ideas.md` | Your original goal and the chronological BMad log, with ideas credited to their source |
| `plan.yaml` | The chosen outcome, parked ideas, decision dependencies, reasons and acceptance examples |
| `decision-review.json` | The independent review and a fingerprint of the log and plan it covers |
| `brief.md` | The reviewed scope passed to PStack |
| `success.json`, `boundary.json` | The latest command, output and exit status for each example |
| `review.md` | What changed, what was observed, remaining gaps and the independent review |

The notes stay out of Git here. They can contain personal ideas and command output. Avoid secrets. The helper binds review and proof to the project path, topic and reviewed content. Moving a project or topic requires a new review. The helper detects changes to the brief and named source files. The agent checks the implementation revision and actual behavior before calling the work verified.

## Install Lens in another project

Run `python tools/package.py` here and extract `dist/lens-flow.zip` at the destination root. For a manual install, copy both `.agents/skills/lens-flow` and `.agents/skills/setup-lens` to the same locations there. The package includes the two skills, local helpers, methods and licenses. Keep project settings and sessions in their own projects.

Lens ships the [BMad, Matt Pocock and PStack methods it uses](.agents/skills/lens-flow/methods/SOURCES.md). It needs no globally installed skills, plugins or profile configuration. Setup uses Git and Python 3.11+. Lens Flow also uses PyYAML 6. With `uv` available, verify the local methods from the project root.

```powershell
uv run --no-project --python python --script .agents/skills/lens-flow/scripts/flow.py methods
```

The first run can download PyYAML into an isolated environment. The target project's dependencies stay untouched. For offline use with PyYAML already available, run `python .agents/skills/lens-flow/scripts/flow.py methods`. A missing method means the folder needs to be restored as a unit. This check never repairs the installation from a user profile.

## Verify a change

Run the executable examples from the project root. They exercise the bundled log writer, copied skills and the actual ZIP in disposable projects, including a simulated missing or misleading profile and incompatible project dependencies.

```powershell
python -B -m unittest discover -s tools -p "test_*.py" -v
uv run --with behave --with pyyaml python -m behave
```

Then run the [conversation trials](features/conversation.md). The [setup scenarios](features/setup.feature) check discovery, editing and approval. The [recovery scenarios](features/recovery.feature) interrupt a real save and introduce competing edits. A passing command cannot tell you whether the agent listened.
