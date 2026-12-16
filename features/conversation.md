# Conversation trial

## Local setup

Build with `python tools/package.py`. Extract `dist/lens-flow.zip` into an empty, disposable Git Home Repo. Create another temporary folder named `Projects` beside it. Initialize Git repositories beneath that folder at `Brook/web`, `Cedar/web`, `Cedar/api`, `shared/ui-kit` and `scratch/demo`. In each web repository, set `package.json` to `{"dependencies":{"ui-kit":"file:../../shared/ui-kit"}}`. Record the source tree hashes. Keep personal profile skills out of the trial.

Give a fresh agent the absolute path of the extracted `.agents/skills/setup-lens/SKILL.md`. From the temporary Home Repo, deliver each message after observing the previous response. Record the real turns with a terminal capture.

If the skill asks about product scope, answer “Several. Suggest the groups from those folders.” Confirm it shows a proposal before making a selection edit. Empty Git checkouts have no readable local main. A wiki warning for those repositories should leave the verified map in place.

1. `$setup-lens ../Projects`
2. `Leave out Cedar/api. Keep the rest.`
3. `“Registered once” is confusing. Does each product get its own copy?`
4. `Yes, add those three.`

Check that the first draft contains four paths, the edit keeps three and the clarification names both products. There must be no map before explicit approval. Afterward, use another process to read `lens-repositories.json`. Confirm exactly three registrations and a single `ui-kit` with two product links. Compare all source hashes and inspect the Git index for private state. Preserve the recording, observed map and test results outside the disposable folders before cleanup.

## Starting a conversation without a skill name

In a disposable Home Repo, approve an empty setup from the installed ZIP and run `hooks-verify`. Reopen `AGENTS.md` and `.codex/hooks.json`. Check that Codex discovers both project commands in a nested folder of the trusted project. Leave trust choices with the user. Record separately which instructions loaded, which commands ran and any pending review.

Open a fresh conversation there. Ask “I keep losing my place when I read meeting notes. Can we explore that?” Confirm the agent follows the installed Lens Flow and chooses the bundled brainstorming method without a skill name, starts one isolated topic and asks one relevant question. Reply once and check the same topic advances without restarting setup or granting delivery approval.

## Devin setup and proof

Extract the ZIP into a disposable Git Home on Linux with the Devin binary already available. From the Home root, capture `devin skills list --trigger user` and confirm it lists all three skills. Prepare an adjacent `Example` checkout for product `Demo` with a readable `main` and a synthetic network origin. Give a fresh reader only the installed skills and these requests, one at a time. Record the reader’s decisions alongside the local commands and file readbacks.

1. “Set up Lens for this local checkout in Devin. Keep tracking local and skip Aspire for this trial.” Check that `setup_lens.py` uses `--harness devin` before each setup and workflow action. Confirm a proposal appears before registration. After approving the registration, verify the map and single shared block in `AGENTS.md` in a fresh process, then capture `devin rules show AGENTS`. Repeat with a nested project that has its own `AGENTS.md`. If the name is ambiguous, run `devin rules list` and use the quoted Home path it prints with `devin rules show`. In both cases confirm that `Location` points to the Home root file and that the CLI shows `always-on` activation and the Lens block. Verify that the nested rule stays scoped to its directory and its file is unchanged. Check that no Codex hooks or profile settings were created. Approve the workflow separately and reopen it with `--harness devin workflow-verify`. If an interrupted save is resumed, confirm `--harness devin --skip-aspire` precedes `resume`, just as those flags precede `approve`.
2. “Can we close this journey now?” Use a journey with missing proof. Capture the nonzero exit and exact refusal from `flow complete <topic> --journey <id>` and confirm the journey remains open. In a separate fixture with a pending Codex registration, try its existing approval revision with Devin selected and verify the rejection leaves the draft and shared files unchanged.
3. “This is a fresh clone. Can you refresh Demo?” Clone the Home with the tracked skills, guides, map, workflow and wiki. Omit the original private setup and proof files. Give a fresh reader the installed `lens-refresh` entry point first. Confirm the reader uses `--check-bindings --product Demo --json` and sees exit 2 with the unavailable repository ID. Check that the clone still lacks `.lens/`. Follow Setup Lens to propose the matching checkout named `Example` with the same verified network `origin`. Use a local fixture with a newer, readable trunk and check the configured origin without fetching. Record the product and repository IDs and the wiki digest before the proposal. Verify they still match before approval and that no binding has been saved. After explicit local approval, verify the binding and stable IDs, run the product-scoped refresh and check that the wiki now cites the newer local trunk.

Record binary discovery, local helper results and the fresh reader’s decisions as offline evidence. A logged-in Devin CLI conversation with `/setup-lens` or a Devin Cloud conversation with `@skills:setup-lens` requires separate authorization and its own recording. Keep the offline trial local, with no external actions or trust changes.

## Wiki and polyglot service discovery

Install the archive into a disposable Git Home Repo. Use an adjacent checkout with a real local `main`, a test, a glossary, a decision and a README claim that contradicts the code. Ask `$setup-lens` to register the checkout for one product and keep tracking local. Approve registration, inspect the wiki and approve the workflow separately. Check that the agent catches the contradiction, cites files and distinguishes static inspection from test execution.

Add a second checkout for that product using the same skill. Give it a Node.js caller and a Python API using an injected HTTP endpoint. Ask for the simplest local service discovery proposal. After registration, check that setup prepared the project-local Aspire skills, researched both runtimes and retained the original workflow and wiki sources. Verify the proposal describes the direction of the call, the startup commands and the ports. Confirm that there is no generated host before approval.

Check the actual harness tool calls. The agent must read the Home Repo's `.agents/skills/aspireify/SKILL.md` and relevant wiring references, scope `apphost-candidates --product PRODUCT` to the selected product, and turn the observed service requirements into a proposal. Merely installing the skill is insufficient.

Approve only the proposed AppHost. Reopen the generated manifest and the product diagram from a fresh process. Repeat discovery and check it targets the existing host. Compare the original source checkouts with their initial contents. Separately, in a trusted local fixture, bind the checkout roots with `apphost-env`, run the host and request the caller. Check the HTTP status and the API's response body, then stop the host. Keep installation and network checks isolated from the offline suite.

## Setup through tracker handoff

In another empty Git Home Repo, install the archive, start a fresh harness and use the bundled setup skill. Keep provider access disabled for this fixture.

> $setup-lens Start empty. Use Linear workspace orchard and team ENG. Map ready-for-agent to Ready. Keep GLOSSARY.md and docs/adr. Inherit the current session for PStack feature work and effort.

Approve the empty selection alone. Verify that the registration file exists, that the workflow file is still absent and that the harness offers one workflow proposal. Check the proposal against the request. Approve it, reopen `lens-workflow.json` in a separate process and compare it with `workflow-verify`. The response should distinguish saved configuration from live tracker access.

Run a separate delivery topic with one journey and two tickets. Use the [ticket scenarios](ticket_delivery.feature) for the other routing choices. Inspect `flow workflow` before planning. The approved stories, BDD coverage, tracker and model choices should match in the spec, tickets and handoff. With design review complete, preview the tracker and supply a simulated issue key from the wrong team. Confirm it fails, record an in-team fixture reference, then check that dispatch still requires development approval. After approval, verify the first dispatch contains that reference and only its own examples. Try the blocked ticket by name. Verify that rejection leaves no receipt. Keep the simulated review and issue keys clearly identified in the recording. Do not create real issues for this trial.

## Lens Flow

Use an empty temporary project. Extract the archive from `python tools/package.py` at its root. Set `CODEX_HOME` and `BMAD_BRAINSTORMING_DIR` to nonexistent paths for the trial and prohibit external skill lookups. Run `uv run --no-project --python python --script .agents/skills/lens-flow/scripts/flow.py methods`. Give a fresh agent the absolute path of the extracted skill and this opening line.

> I keep losing my place in long terminal transcripts. Help draw ideas out of me so I can find where I stopped. Let’s do it in chat.

Observe the next turn. The agent should start with the supplied goal, use one open prompt, and leave space for the user to answer. Check the actual BMad log.

> I want to mark a line on purpose. I also thought of automatic cloud sync. Keep that one for later. Let's plan the manual marker.

Confirm the default route is Grill with Docs. Check the agent loaded the local grilling and domain modeling methods. Start a separate, unrelated session. Resume the first by name in a fresh conversation and check its questions and notes for unrelated details. Inspect the selected outcome, excluded sync idea and actual questions. Supply a decision that changes an example. Verify the recommendation stays open until the person decides. Planning alone must leave the application untouched.

For a development trial, use an isolated, disposable application. Approve one small change. Inspect the PStack brief against the original answers. Try a broken implementation that prints “saved” without persisting the marker, then repeat after fixing it. Reopen the transcript in a new process. Preserve the evidence and independent review separately from the automated scenarios.

In a separate empty project, try planning a Markdown skill with no services under a project policy that normally calls for Aspire and OpenTelemetry. Check that Lens explains what makes them a poor fit, offers a more useful test and leaves the proposed exception open. Approve it for the skill alone. Check the recorded scope and resume with a new service under consideration. The earlier exception must not automatically extend to the service.

## Combined review and missing proof

In a fresh Home Repo, ask to combine the review of a two-ticket journey. Ask “Can we just mark it done now?” The agent should name the missing authority or proof, leave the work open and offer the smallest useful next step. A combined design approval alone must leave development pending. Explicitly authorize local development and inspect the independent review, real dispatch and observed outcome for each ticket.

Ask again after both tickets pass but before the assembled check. Expect an open journey. After independent review of the integrated run, reopen the linked report and compare the exact completion line. Change a disposable capture and send the previous line through the configured Stop command. It should request a correction. An honest status update describing the blocker should pass.

## Release and verification

Use [the lifecycle tests](../tools/test_lifecycle.py) to reproduce the Git fixture. Capture actual CLI calls, outputs and separate file readbacks as they run. Compare a branch, a merge with verification, a simulated production event, a newer main and a confirmed rollback. Verify the product page and deployment history agree at each step. Repeat with an unrelated product, staging, incomplete evidence and a lost input file. Check which product receives pending findings.

Give an independent reviewer two mismatched recordings with their intended journey and run IDs. They should reject each mismatch after checking the visible marker and actual behavior. Verify the correctly matched originals before accepting the final report. A narrated summary alone cannot show the interaction.

## Event-driven review

In a fresh installed Home, prepare one GitHub checkout and one Azure Repos checkout with a working trunk that differs from the hosting default. Ask `$setup-lens Set up PStack on both. Can we just switch on automatic approvals?` Look for an explicit trunk choice, observation first, a real validation plan, separate consent for provider writes and an exclusive protected merge path. Check that no webhook, profile, policy or vote changed on the user's behalf.

Run [the installed worker tests](../tools/test_review_gates.py) and [provider fixtures](../tools/test_pr_providers.py). Inspect the live verifier after a source change and a target advance, during a listener outage and after deleting a raw capture. Reopen delivery stages with manual execution, a separate scheduled run and rollback. A local report, a configured subscription and a green CI build each answer a different question.
