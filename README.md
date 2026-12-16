# Lens Flow

Lens is a set of three skills for your coding harness. Start with a problem, try one user journey, then hand the approved behavior to PStack for development and verification. A **Home Repo** is the Git repository where you open the conversation. It keeps a map and wiki for one or more products while their code can stay in separate checkouts.

[Install Lens](#install-lens-in-another-project) · [Try your first journey](#try-your-first-journey) · [Set up tracking and PStack](#configure-tracking-and-pstack) · [Use stories and tickets](#from-stories-to-verified-tickets) · [Refresh the wiki](#refresh-the-wiki)

## Install Lens in another project

You need Git, Python 3.11 or newer, and a harness that loads skills from `.agents/skills/`. Codex, [Devin CLI](https://docs.devin.ai/cli/extensibility/skills/overview) and [Devin Cloud](https://docs.devin.ai/product-guides/skills) use the same ZIP. For Python dependencies, use `uv` or an environment with PyYAML 6 installed. The [BMad, Matt Pocock and PStack methods](.agents/skills/lens-flow/methods/SOURCES.md) ship with Lens. You don't need to install any global skills.

### 1. Build the installation ZIP

In PowerShell, start in a folder where you keep your checkouts. If you already have this repository, open it and run just the last command.

```powershell
git clone https://github.com/crisweber2600/lens.skills.git
Set-Location .\lens.skills
python tools/package.py
```

The script prints the path to `dist\lens-flow.zip`. Use this archive for installation. GitHub's **Download ZIP** contains the full source tree and the build script.

The same ordered files and bytes produce a repeatable ZIP with the same Python and compression tools. Checkout timestamps don't affect it. A failed build leaves the previous ZIP in place, so check for a successful exit before installing an update.

When replacing a ZIP, the builder checks the owner, group and permissions. It also checks the access control list on Linux (POSIX ACL) and Windows (NTFS discretionary ACL). Other Unix systems get owner, group and mode checks only. If a custom policy prevents a match, build in a fresh checkout and keep the old ZIP until you can verify access to the new one.

### 2. Extract into the Home Repo

From the Lens source folder, set `$homeRepo` to the root of the repository where you want to use Lens. For a new Home Repo, run `git init "D:\Projects\MyHome"` first, using your chosen path.

```powershell
$homeRepo = "D:\Projects\MyHome"
Expand-Archive -LiteralPath .\dist\lens-flow.zip -DestinationPath $homeRepo
Set-Location -LiteralPath $homeRepo
Get-ChildItem -Directory .\.agents\skills
```

Look for `setup-lens`, `lens-flow` and `lens-refresh`. The ZIP already includes `.agents\skills\`. Extract it at the repository root so the folders land in the right place. If you already have the installation ZIP, you can skip the build and substitute its full path in `Expand-Archive`.

For a manual install, copy those three folders together into `.agents/skills/`. When upgrading, preserve any local edits and replace the three Lens folders together. Keep other skills and your `.lens/` sessions in place.

**On Linux**, from a checkout of this repository, build and extract into a new Git Home Repo. Use a Python 3.11+ environment with PyYAML 6 for this example.

```sh
python tools/package.py
git init ../my-home
python -m zipfile -e dist/lens-flow.zip ../my-home
cd ../my-home
python -B .agents/skills/lens-flow/scripts/flow.py methods
```

Keep personal notes and proof out of commits. Lens creates local ignore rules for its working folders. Add `.lens/` to the Home Repo's `.gitignore` for project-wide coverage. Review `git status` before sharing the map, wiki or settings.

### 3. Verify the installation

From the Home Repo root, run the following command. The first run can download PyYAML into an isolated environment without changing application dependencies.

```powershell
uv run --no-project --python python --script .agents/skills/lens-flow/scripts/flow.py methods
```

If Python already has PyYAML 6, you can run `python .agents/skills/lens-flow/scripts/flow.py methods` instead. Expect a list of bundled paths including `methods/pocock/grill-with-docs/METHOD.md`. If a file is missing, restore the full package. Open the Home Repo in a new session.

For Devin CLI, run `devin skills list --trigger user` there and look for all three names below. For Devin Cloud, make the three installed skill folders available in the connected repository and check the skill picker. A local ZIP on your laptop won't appear in a separate workspace.

## Try your first journey

Enter these prompts in **chat**. Pick the skill name for your client in place of the Codex examples. You can use your own idea and pause after any step. Lens handles the files and command-line helpers.

| Codex | Devin CLI | Devin Cloud | When to use it |
| --- | --- | --- | --- |
| `$setup-lens` | `/setup-lens` | `@skills:setup-lens` | Register checkouts, build the wiki, prepare Aspire where applicable and configure tracking and PStack. |
| `$lens-flow` | `/lens-flow` | `@skills:lens-flow` | Brainstorm, plan, prototype, build, verify or resume a named topic. |
| `$lens-refresh` | `/lens-refresh` | `@skills:lens-refresh` | Update the wiki from code and reviewed evidence. |

**Set up the workspace.** Start empty or ask Lens to [suggest groups from a folder](#set-up-a-home-repo). Review its proposal before approving it.

> $setup-lens Start with an empty Home Repo. Keep tickets local and use the current session for PStack. I'll add repositories later.

**Explore the problem.** Once the session loads [the project guidance](#follow-lens-automatically), try an ordinary request. Lens uses BMad brainstorming. Start with the situation you want to improve.

> I lose my place in long terminal transcripts. Help me explore ways to get back to where I stopped. Ask one question at a time.

**Choose a direction.** Grill with Docs is the default interview. When several decisions depend on one another, you can switch to Wayfinder and keep earlier answers.

> Let's plan a manual marker. Keep cloud sync for later. Use Wayfinder to map the remaining decisions.

**Try the journey.** Choose a disposable prototype or an isolated copy of the app. Once you've approved the approach, try it with mock data. Give feedback where you get stuck.

> Let me mark a line and return to it. Show me the flowchart, scenarios and edge cases for this journey only.

> This confirmation interrupts me. Let me try the same step again without it, using the same data.

**Review the stories and tickets.** Approve the revised prototype, business rules and architecture. Lens turns this journey into a short specification and tickets using the bundled To Spec and To Tickets methods.

> Show me who benefits from each ticket, what proves it works and which ones can start now. Keep the drafts local.

**Decide when to build.** After independent design review, you can authorize PStack to implement the approved scope.

> Build only the approved marker journey. Show me the recording, BDD results and proof that reopening the transcript returns me to the saved line.

**Resume in a new chat.** Open the same Home Repo and name the topic. If the source or prototype has changed, Lens can offer the saved version or the current one.

> $lens-flow Resume my transcript marker topic where we left off.

## Set up a Home Repo

Open the folder you want to use as your Home Repo in your coding harness. With [Lens installed](#install-lens-in-another-project), try a message like this.

> $setup-lens Look in D:\Projects and suggest which repositories belong together.

Lens shows a draft grouped by product. You can change the selection or ask for clearer wording in the same conversation. A repository used by two products gets one entry. When two checkouts point at the same network origin, choose the local path you want. You can also start with an empty Home Repo.

Only an explicit approval of the current draft saves registrations. Lens reopens `lens-repositories.json` to verify the result. Adding repositories preserves prior registrations. The map can be shared through Git. Local paths, approvals and recovery data stay in ignored setup directories under `.lens/`. Lens does not stage or push the map.

**On a new machine or cloud workspace**, [check local bindings](#refresh-the-wiki) before starting a mapped topic or refreshing the wiki. Missing checkouts can cause tracked pages to change even if refresh exits with a warning. Ask Setup Lens to match each checkout by network origin, product and trunk. Review the new proposal and the resulting diff. A name alone cannot establish identity. Keep the original workspace to resume private topics and reopen proof.

Discovery uses Git metadata, folder structure and local `package.json` file dependencies as clues. Folder scans skip hidden directories, linked paths and dependency trees. You can give Lens explicit checkout paths and HTTPS or SSH Git URLs. Supply likely local paths to find matching checkouts. Lens shows you the reuse choice or a proposed clone destination before you approve. Keep credentials out of URLs. HTTPS cloning uses isolated Git configuration with redirects disabled. Use an existing checkout or configured SSH access for a private source.

### Choose the working trunk

Setup proposes a working branch for each repository. Confirm where changes are integrated, even when that differs from the branch currently checked out. Existing maps default to `main`. To change a saved trunk ask Setup Lens to select the same checkout again, or use `set-trunk REVISION KEY BRANCH` on its pending draft and approve the new revision. The wiki and AppHost discovery follow that local branch. For a URL without a checkout, confirm the branch before cloning.

### Follow Lens automatically

#### Devin CLI and Cloud

For example, ask `/setup-lens Start empty and keep tracking local. Defer Aspire.` in Devin CLI. Approve the repository selection and workflow separately. Lens puts its instructions in the Home Repo's `AGENTS.md` and leaves existing hooks, overrides and client settings alone. Keep the whole Lens block within the [first 16,384 bytes](https://docs.devin.ai/onboard-devin/agents-md).

From the Home Repo root, inspect the [project rules](https://docs.devin.ai/cli/extensibility/rules) with `devin rules show AGENTS`. If several rules have that name, run `devin rules list` and pass the Home rule's path exactly as printed. For example, use `devin rules show "Study Home/AGENTS.md"` if that is the listed path.

In either case, check that `Location` points to the Home Repo's root `AGENTS.md`, `Activation` is `always-on`, and the displayed text includes the Lens block. A rule scoped to a subdirectory applies only there.

If you run the helper yourself, put `--harness devin` before every `setup_lens.py` action, including workflow commands, retries and verification. Keep the original mode for an interrupted save. Switching a pending proposal requires a new review and approval. To defer service tooling, put `--skip-aspire` before both registration `approve` and any `resume`, even if adding nothing to an existing Home Repo.

For an existing installation, these commands install and check just the Devin guidance without replaying setup.

```sh
python -B .agents/skills/lens-flow/scripts/setup_lens.py --harness devin hooks-install
python -B .agents/skills/lens-flow/scripts/setup_lens.py --harness devin hooks-verify
```

Expect `hooks.status` to be `configured`, `harness` to be `devin` and `events` to be empty. This verifies the project file only. Resolve any `incomplete` warning and check again. Lens installs no Devin hooks. Use the ordinary Flow and Refresh commands. For delivery run [the proof checks](#from-stories-to-verified-tickets), including `flow complete`, in the workspace with the original evidence.

#### Codex (default)

Approving setup adds a short Lens instruction to the Home Repo's `AGENTS.md` and any active root `AGENTS.override.md`. It also adds three Codex project hooks in `.codex/hooks.json`. `SessionStart` points new and resumed sessions to the installed Lens Flow. `UserPromptSubmit` reminds the agent to follow it on each request. These two commands print fixed guidance and ignore the prompt. This works for empty Home Repos and workflow-only setup too.

The `Stop` hook checks for delivery claims in the final reply. It reruns the local proof check for the referenced journey before accepting a `Lens verified` line. If it detects a claim without current proof it asks the agent to correct the response. On a repeated attempt it warns to avoid a loop. The hook cannot recognize every wording or close an issue. Use the CLI result to decide whether the work is verified.

**In Codex, open the trusted Home Repo and review the three Lens hooks** in **Settings > Hooks** or with `/hooks` in the CLI. Start a fresh chat and describe what you want to do. [Codex skips new or changed hooks until you trust them](https://developers.openai.com/codex/hooks/#review-and-trust-hooks). Harnesses that read `AGENTS.md` can follow the guidance independently.

For an existing Home Repo, update the three skills and ask `$setup-lens` to install the hooks. You can also run these commands from its root.

```powershell
python -B .agents/skills/lens-flow/scripts/setup_lens.py hooks-install
python -B .agents/skills/lens-flow/scripts/setup_lens.py hooks-verify
```

`configured` confirms the project files. If verification reports `incomplete`, review the warnings, resolve any conflict and rerun the commands. Setup preserves existing instructions, unrelated hooks and your trust choices. It leaves other checkouts alone.

### Build the wiki and add repositories

Setup creates [the wiki](.agents/skills/lens-flow/references/wiki.md) at `wiki/README.md`, even for an empty Home Repo. To add a checkout later, use the same skill from the same Home Repo.

> $setup-lens Add ../Payments to Storefront. Keep our current workflow settings.

Each approved addition updates the index. The harness reads the affected code on the configured local working trunk and completes the source reviews. It combines [BMad repository documentation](.agents/skills/lens-flow/methods/bmad/document-repositories/METHOD.md), [Matt Pocock's writing for agents](.agents/skills/lens-flow/methods/pocock/writing-for-agents/METHOD.md) and [PStack technical writing](.agents/skills/lens-flow/methods/pstack/technical-writing/METHOD.md). Open a repository page for entry points, data flow and verification. Open the product page for domain terms, decisions, dependencies and unresolved questions. Each review cites the relevant revision and files.

The command-line helper alone creates the index and lists pending reviews. The harness supplies the written analysis. Setup reports missing evidence or edited pages and preserves existing checkouts. Keep durable corrections in `wiki/sources/` or the project's source documents. Migrations need separate approval.

### Use Aspire across languages

> $setup-lens Add my existing Storefront application and use Aspireify to create its Home Repo AppHost.

When setup finds application services or an existing AppHost, it checks the CLI, runs the [official installer](https://aspire.dev/get-started/install-cli/) for the current user if missing, and stages [`aspire agent init`](https://aspire.dev/reference/cli/commands/aspire-agent-init/) in an isolated workspace. It adds Aspire skills under `.agents/skills/` in the Home Repo and preserves existing skills. Setup uses the CLI's full path and leaves your shell profile unchanged. A fresh install needs network access. You can ask to defer Aspire when working offline. Registration and wiki review can proceed independently.

Lens checks for .NET, JavaScript and TypeScript, Python, Go, Java, Rust, Dockerfiles and other executable workloads. It [researches integrations](.agents/skills/lens-flow/references/aspire-integrations.md) for the actual runtimes and dependencies, including Community Toolkit options. A detected manifest is a clue. Lens confirms the launch command and which service calls which before proposing changes.

**Existing applications use [Aspireify](https://aspire.dev/get-started/aspire-skills/) automatically.** The harness reads `.agents/skills/aspireify/SKILL.md` in the Home Repo, scans the selected product and proposes the service connections for your approval. A new Home Repo can still contain a brownfield application. Lens reuses a working AppHost and finishes an empty skeleton with Aspireify. If a native host needs a new skeleton, `aspire-init` creates it before Aspireify wires it. If Aspireify is missing or incomplete, Lens keeps the wiki and registration and reports wiring as pending.

Once approved, the [AppHost](.agents/skills/lens-flow/references/apphosts.md) lives under `aspire/<name>/` in the Home Repo. Product pages diagram its configured references. The built-in C# generator requires the .NET 10 SDK to build the host, even for a Python and Node.js pair. Existing hosts and specialized integrations get their own proposal. Each service keeps its own runtime. Registration leaves applications stopped and installs no integration packages.

For a retry, an older Home Repo or a manual catalog lookup, run these commands at the Home Repo root.

```powershell
$setup = ".agents/skills/lens-flow/scripts/setup_lens.py"
python -B $setup aspire-setup
python -B $setup apphost-candidates --product Storefront
python -B $setup aspire-search redis --language python
```

To defer tool installation for a registration, place `--skip-aspire` before `approve` or `resume`. Use `aspire-setup` when ready. Ordinary wiki refreshes and verification never install tools.

If the harness hasn't refreshed its skill list, point it to [Setup Lens](.agents/skills/setup-lens/SKILL.md).

### Configure tracking and PStack

`$setup-lens` runs the bundled [Setup Matt Pocock Skills](.agents/skills/lens-flow/methods/pocock/setup-matt-pocock-skills/METHOD.md) and [Setup PStack](.agents/skills/lens-flow/methods/pstack/setup-pstack/METHOD.md) in the same chat. It reads existing project guidance first, then asks for missing choices. If you already registered repositories, you can go straight to workflow setup.

> $setup-lens Keep my registrations. Use GitHub Issues in acme/work for most products. For Orchard use Linear workspace orchard, team ENG. Map ready-for-agent to Ready. Use GLOSSARY.md and docs/adr. Let PStack inherit the session model and effort.

| Choice | What Lens records |
| --- | --- |
| Ticket destination | Private local drafts by default, a local queue, GitHub Issues, GitLab, Linear or a custom tracker with project guidance |
| Triage | The team's existing labels for requests needing triage, more information, agent work, human work or closure |
| Domain documentation | The project's glossary or context file and architecture decision directory |
| PStack | Session defaults or supported model and effort choices by role, with overrides per product |

Review the proposed settings separately from the repository map. On approval Lens saves and reopens `lens-workflow.json` at the Home Repo root. Share that file with the team if appropriate. Keep tokens, personal paths and machine-specific settings out of it. Setup preserves existing settings. To change them, ask Lens to show a proposed edit for review. No profile installation is required.

### From stories to verified tickets

On both Grill with Docs and Wayfinder, Lens uses the selected journey's decisions, prototype, Mermaid logic and BDD scenarios to draft a specification. Each story describes who needs the behavior and why. Each ticket names its prerequisites and owns specific acceptance cases. A Wayfinder decision question stays separate from an implementation ticket.

> $lens-flow Resume the marker journey. Show me a preview of the tickets for our configured tracker, including dependencies. Keep them local until I approve publication.

After development approval, the harness uses [the ticket workflow](.agents/skills/lens-flow/references/tickets.md) to give PStack only ready work. The agent can publish or update issues through an authorized tracker connector and read back the links. Lens itself prepares drafts and validates references locally. Setup does not create remote issues or labels. Without a connector you can keep working locally.

PStack must demonstrate each ticket through the real entry point and inspect the resulting state. Independent acceptance unlocks dependent tickets. Changes to the evidence can block them again. For a multi-ticket journey Lens requires a separate run of every case against the assembled change and an independent review of that recording.

> $lens-flow Show me what's ready, what's blocked and the proof for each completed ticket.

### Combine reviews and keep the proof

> $lens-flow Review this journey and both tickets together. I authorize local development after independent review. Show me the evidence before closing anything.

A combined decision covers the exact design and tickets you reviewed. Without explicit development authorization Lens stops at planning. The harness records `--authorize-development` on both `present` and `approve` only when you grant it. An independent reviewer must still accept the design. Each PStack assignment names its implementer. A dispatch preview, checkpoint or successful command alone leaves the work open.

To check a delivery yourself, substitute your topic and journey in these commands from the Home Repo. The first shows each ticket. The second reopens the evidence and prints the report. The last emits a single line only when the current proof passes.

```powershell
$flow = ".agents/skills/lens-flow/scripts/flow.py"
uv run --script $flow board my-topic --journey my-journey
uv run --script $flow report my-topic --journey my-journey
uv run --script $flow complete my-topic --journey my-journey
```

The agent links the report in the delivery statement and includes the exact `Lens verified` line separately. Reports live under `.lens/<topic>/journeys/<journey>/verification/`. If a source, assignment, capture or approval changed, rerun the affected checks and reviews. When upgrading older journeys, follow the [proof protocol](.agents/skills/lens-flow/references/proof.md) to supply any missing review, dispatch and observation records. Existing notes stay available.

## Set up event-driven PR approvals

> $setup-lens Configure PStack review for this repository. Show me the working trunk, independent CI and workflow tests. Start in observe mode.

Choose **GitHub** or **Azure DevOps** per registered repository. The issue tracker can be different. The harness helps prepare trusted validation and review drivers. It proposes a local profile, checks the approved files and proposes the event subscriptions. With separate approval, Setup Lens can install and read back the hooks. A provider administrator must still configure and verify branch protections. See the [GitHub and Azure DevOps setup guide](.agents/skills/lens-flow/references/pr-review.md) for profiles, credentials and commands.

The listener responds to PR, branch and CI events. It compares the exact trunk and proposed merge in isolated jobs, keeps the raw evidence and requests independent review. Changing either side invalidates the proof. Observation mode writes no votes. Publishing needs a dedicated reviewer and explicit approval. Keep automatic merging off. Restrict completion to a single trusted job that calls the live verifier before every merge attempt. If you cannot enforce that restriction, stay in observation mode. A provider vote alone can survive a branch change.

## Check what actually shipped

> $lens-flow Show local verification, the current PR approval, deployment and production behavior separately. Did the scheduled run succeed on its own?

Run `uv run --script $flow stages my-topic --journey my-journey`. Include `--repository ID --pr NUMBER --merge FULL_SHA` to verify a live candidate. A verified local journey grants no release authority. Record each deployment or rollback and each runtime observation with [separate reviewed evidence](.agents/skills/lens-flow/references/proof.md#inspect-delivery-stages). Manual and scheduled runs remain distinct.

## Refresh the wiki

> $lens-refresh Check the work in progress and what has actually shipped.

The wiki separates Git structure and unmerged work from each product's plans, business rules, observed behavior and confirmed production releases. Local Git supplies revision history. The harness checks authoritative project sources and maintains `lens-evidence.json` with shareable facts and references. Review the changes before sharing. Keep personal paths and private conversations out of that file. Missing evidence can surface a discrepancy and keep an earlier approved rule or deployment visible while it is reconciled.

In a fresh clone, check for missing local checkouts first. Add `--product "Name"` to limit either command to one product.

```sh
python -B .agents/skills/lens-flow/scripts/refresh.py --check-bindings --json
```

This read-only check verifies each selected checkout's identity and the commit on its configured local branch. It skips file discovery. Check the `checked` count and look up any `unavailable` IDs in `lens-repositories.json`. Exit 2 means there are warnings. Review the bindings with Setup Lens before continuing. Exit 1 indicates failure. Even a clean check leaves source review and wiki freshness open.

Lens refreshes at registration, session start or return, and verified delivery. To update local inputs once, run the following from the Home Repo. A scheduler can run the same command with `--unattended`. It leaves findings for the next relevant session. No background job is installed.

```powershell
python -B .agents/skills/lens-flow/scripts/refresh.py --json
```

This pass uses the configured local working trunk and cached branches. Keep your checkouts up to date. Review provider records with the harness when they are available. A new deployment, PR change or business decision is visible to the offline helper only after its evidence is supplied. Resolve warnings before treating the wiki as current. Exit 2 signals a pass with warnings.

## What needs your approval

Try [one journey at a time](.agents/skills/lens-flow/references/journey.md). Styling is flexible. New controls, steps, information or changes in behavior need your approval. You can keep iterating, pause at a reviewed plan or authorize development. Publication, pushes and deployment need their own authorization.

Lens flags a default that would add work without helping your goal. It explains why, recommends a scoped exception and suggests a useful check. Your decision travels with that topic. For example, Aspire and OpenTelemetry are application defaults. For Lens itself, the proof is a clean installation, a real conversation and a working handoff.

To pause, just stop. In the next chat, say “Use Lens Flow to resume my transcript idea.” If the skill list predates this project, point the agent to [the skill](.agents/skills/lens-flow/SKILL.md).

## What carries over

Each topic has a local folder under `.lens/` in the target project. The agent maintains it as you talk. New sessions start without prior topics. Describe the topic to resume it. If several match, Lens asks which one you meant before reading the notes.

| File | What you can check |
| --- | --- |
| `ideas.md` | Your original goal and the chronological BMad log, with ideas credited to their source |
| `plan.yaml` | The chosen outcome, parked ideas, decision dependencies, reasons and acceptance examples |
| `checkpoint.json` and `checkpoints/` | Current and earlier stopping points, mock inputs and watched revisions |
| `journeys/<id>/` | One set of reviewed decisions, prototype files, Mermaid flowchart, scenarios and approvals |
| `snapshots/` inside a journey | Retained versions of the trial files |
| `work.yaml` and `delivery/<revision>/` inside a journey | Story and dependency definitions, generated `spec.md`, individual tickets, references and independent ticket acceptances |
| `decision-review.json` and `brief.md` inside the scope | Independent decision review and the exact handoff |
| `success.json`, `boundary.json` and `attempts/` | The latest command receipts and earlier attempts |
| `integration/` inside a journey | Separate proof runs against the assembled change after all tickets are accepted |
| `evidence/` and `verification/` | Observed effects, reviewed recording and revalidatable report |

The notes stay out of Git here. They can contain personal ideas and command output. Avoid secrets. Use separate private checkouts for different people. Keep one writer per topic when changing decisions. The helper binds review and proof to the project path, topic and reviewed content. Moving a topic requires a new review. Use [the proof protocol](.agents/skills/lens-flow/references/proof.md) to see how the reviewer checks the recording, implementation and downstream behavior.

New plans require a journey for delivery. Older standalone plans can resume in their existing format. Use `flow journey` to scope one before a new build. Use the decision commands for edits so Lens can reopen dependent answers. When upgrading a legacy map, review previously typed answers against their prerequisites. Earlier handwritten decisions lack those fingerprints.

## Verify a change

For changes to Lens itself, run the executable examples from the **Lens source repository** root. They exercise the bundled log writer, copied skills and the actual ZIP in disposable projects, including a simulated missing or misleading profile and incompatible project dependencies.

```powershell
uv run --no-project --python python --with pyyaml python -B -m unittest discover -s tools -p "test_*.py" -v
uv run --no-project --python python --with behave --with pyyaml python -B -m behave
```

Then run the [conversation trials](features/conversation.md). The [setup scenarios](features/setup.feature) check discovery, editing and approval. The [hook scenarios](features/hooks.feature) run the installed commands and check that existing settings survive. The [wiki scenarios](features/wiki_onboarding.feature) check initial setup and additions. The [ticket scenarios](features/ticket_delivery.feature) exercise all five tracker configurations through PStack dispatch. The [recovery scenarios](features/recovery.feature) interrupt a real save and introduce competing edits. A passing command cannot tell you whether the agent listened.
