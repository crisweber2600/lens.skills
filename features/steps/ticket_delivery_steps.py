import json
import sys
from pathlib import Path

import yaml
from behave import then, when

from setup_steps import run, setup


TOPIC = "ticket-delivery"
JOURNEY = "publish"
FLOW = ".agents/skills/lens-flow/scripts/flow.py"
CASES = {
    "success": {
        "given": "An orchard draft is ready",
        "when": "An editor publishes the draft",
        "then": "The current bulletin is visible to readers",
        "observe": "Open the public bulletin and read the published draft",
    },
    "boundary": {
        "given": "An orchard draft changed after review",
        "when": "An editor publishes the earlier draft revision",
        "then": "The old bulletin stays visible and publication is rejected",
        "observe": "Read the unchanged public bulletin and the editor's rejection",
    },
}
STORIES = {
    "editor": {
        "actor": "bulletin editor", "need": "publish a reviewed draft",
        "benefit": "readers see the current bulletin",
    },
    "reader": {
        "actor": "bulletin reader", "need": "keep seeing the last approved bulletin",
        "benefit": "unreviewed changes stay private",
    },
}
TICKETS = {
    "protect": {
        "title": "Reject stale drafts", "outcome": CASES["boundary"]["then"],
        "stories": ["reader"], "needs": ["publish"], "cases": ["boundary"],
    },
    "publish": {
        "title": "Publish reviewed drafts", "outcome": CASES["success"]["then"],
        "stories": ["editor"], "needs": [], "cases": ["success"],
    },
}


def flow(ctx, action, *args, rejection=None):
    home, user, _ = ctx.setup_scope
    env = dict(ctx.setup_env, USERPROFILE=str(user), CODEX_HOME=str(user / ".codex"))
    return run([sys.executable, "-B", FLOW, action, TOPIC, *args], home, env, rejection)


def scoped(ctx, action, *args, rejection=None):
    return flow(ctx, action, "--journey", JOURNEY, *args, rejection=rejection)


def approve(ctx, stage):
    revision = flow(ctx, "present", JOURNEY, stage).strip()
    flow(ctx, "approve", JOURNEY, stage, revision, "--by", "Trial user",
         "--reason", "Matches the reviewed publication scope")


@when("I propose a {tracker} tracker at {destination} and PStack preferences for Orchard")
def propose_workflow(ctx, tracker, destination):
    scope = ctx.setup_scope
    assert setup(ctx, "workflow-show", scope=scope)["status"] == "unconfigured"
    orchard_tracker = {"kind": tracker, "destination": destination}
    settings = {
        "version": 1,
        "defaults": {
            "tracker": {"kind": "github", "destination": "example/default"},
            "triage": {"needs-triage": "Inbox", "ready-for-human": "Manual review"},
            "docs": {"context": "CONTEXT.md", "decisions": "docs/adr"},
            "pstack": {"models": {"feature": "inherit-parent", "bug-fix": "auto @medium"},
                       "effort": "session"},
        },
        "products": {
            "Orchard": {
                "tracker": orchard_tracker,
                "pstack": {"models": {"feature": "auto @high"}},
            },
        },
    }
    ctx.delivery_workflow = settings
    ctx.delivery_settings = {
        **settings["defaults"],
        "tracker": orchard_tracker,
        "pstack": {"models": {"feature": "auto @high", "bug-fix": "auto @medium"},
                   "effort": "session"},
    }
    ctx.delivery_draft = setup(ctx, "workflow-propose", "-", scope=scope,
                               input_text=json.dumps(settings))
    assert ctx.delivery_draft["status"] == "pending", ctx.delivery_draft


@when("I approve and reopen the proposed project workflow")
def approve_workflow(ctx):
    assert setup(ctx, "workflow-show") == ctx.delivery_draft
    setup(ctx, "workflow-approve", ctx.delivery_draft["revision"])
    assert setup(ctx, "workflow-verify")["settings"] == ctx.delivery_workflow


@when("I record Orchard's agreed journey through architecture approval")
def prepare_journey(ctx):
    flow(ctx, "start", "--product", "Orchard", "--topic", "Orchard bulletin",
         "--goal", "Publish the approved bulletin")
    assert json.loads(flow(ctx, "workflow")) == ctx.delivery_settings
    flow(ctx, "note", "user", "idea", "Publish a reviewed draft and preserve the previous bulletin on rejection")
    flow(ctx, "plan", "--guided", "--outcome", "Publish the current reviewed draft",
         "--question", "Can an older revision be published?")
    topic = ctx.setup_scope[0] / ".lens" / TOPIC
    plan_path = topic / "plan.yaml"
    plan = yaml.safe_load(plan_path.read_text("utf-8"))
    plan["decisions"]["d1"].update(answer="No", reason="A reader should see only the last approved bulletin")
    plan["examples"] = CASES
    plan_path.write_text(yaml.safe_dump(plan), encoding="utf-8")
    flow(ctx, "journey", JOURNEY, "--decision", "d1", "--outcome", "Publish the reviewed bulletin",
         "--recording", "transcript", "--exception", "The trial uses a command-line interface.")
    ctx.delivery_journey = journey = topic / "journeys" / JOURNEY
    scenarios = ["Feature: Publish the approved bulletin"]
    for case, example in CASES.items():
        scenarios.append(f"  Scenario: {case}")
        scenarios.extend(f"    {key.title()} {example[key]}" for key in ("given", "when", "then"))
    for name, content in {
        "approach.md": "Try publishing to an isolated bulletin.",
        "prototype.md": "Review the current draft, then publish the reviewed revision.",
        "logic.mmd": "flowchart TD\nDraft --> Review\nReview --> Publish\n",
        "scenarios.feature": "\n".join(scenarios) + "\n",
        "architecture.md": "Persist the approved revision and reopen the published bulletin.",
    }.items():
        (journey / name).write_text(content, encoding="utf-8")
    for stage in ("approach", "journey", "architecture"):
        approve(ctx, stage)


@when("I prepare stories and prerequisite tickets for that journey")
def prepare_tickets(ctx):
    work = {"stories": STORIES, "tickets": TICKETS}
    (ctx.delivery_journey / "work.yaml").write_text(yaml.safe_dump(work, sort_keys=False), "utf-8")
    ctx.delivery_packet = json.loads(scoped(ctx, "tickets"))


@then("the packet uses Orchard's approved workflow and preserves both stories")
def inspect_packet(ctx):
    packet = ctx.delivery_packet
    assert packet["settings"] == ctx.delivery_settings, packet
    spec = Path(packet["spec"])
    contents = spec.read_text("utf-8")
    assert list(packet["tickets"]) == ["publish", "protect"], packet
    for name, task in TICKETS.items():
        ticket_text = (spec.parent / "tickets" / f"{name}.md").read_text("utf-8")
        case, = task["cases"]
        assert CASES[case]["then"] in ticket_text and CASES[case]["observe"] in ticket_text
        for story_id in task["stories"]:
            story = STORIES[story_id]
            phrase = f"As a {story['actor']}, I want {story['need']} so that {story['benefit']}"
            assert phrase in contents and phrase in ticket_text
    assert "Blocked by publish" in (spec.parent / "tickets" / "protect.md").read_text("utf-8")


@then("PStack handoff requires development approval")
def blocked_handoff(ctx):
    review(ctx)
    scoped(ctx, "handoff", rejection="development")
    assert not (ctx.delivery_journey / "brief.md").exists()


def review(ctx):
    scoped(ctx, "review", "--accepted", "--by", "Independent reviewer",
           "--result", "Both ticket outcomes follow the approved journey")


@when("I review the ticket packet and approve development")
def approve_development(ctx):
    review(ctx)
    approve(ctx, "development")
    scoped(ctx, "handoff")


def brief(ctx):
    return (ctx.delivery_journey / "brief.md").read_text("utf-8")


def board(ctx):
    return json.loads(scoped(ctx, "board"))["tickets"]


@then("the PStack brief carries the workflow settings and the ticket board respects prerequisites")
def inspect_handoff(ctx):
    text = brief(ctx)
    packet = yaml.safe_load(text.split("```yaml\n", 1)[1].split("```", 1)[0])["delivery"]
    assert packet["settings"] == ctx.delivery_settings, packet
    assert packet["revision"] == ctx.delivery_packet["revision"], packet
    rows = board(ctx)
    assert [(row["id"], row["state"]) for row in rows] == [
        ("publish", "ready"), ("protect", "blocked"),
    ], rows
    for row in rows:
        assert row["path"] in text and (ctx.delivery_journey / row["path"]).is_file()


@then("the tracker preview uses the approved destination, stories and prerequisites")
def inspect_tracker_preview(ctx):
    preview = json.loads(scoped(ctx, "tracker"))
    assert preview["tracker"] == ctx.delivery_settings["tracker"], preview
    assert preview["triage"] == ctx.delivery_settings["triage"], preview
    assert preview["stories"] == STORIES, preview
    assert [(row["id"], row["needs"], row["ref"]) for row in preview["tickets"]] == [
        ("publish", [], None), ("protect", ["publish"], None),
    ], preview


@then("PStack dispatch selects only the ready ticket")
def inspect_dispatch(ctx):
    task = json.loads(scoped(ctx, "dispatch", "--implementer", "PStack worker"))
    assert task["ticket"]["id"] == "publish" and task["ticket"]["state"] == "ready", task
    assert task["stories"] == {"editor": STORIES["editor"]}, task
    assert task["examples"] == {"success": CASES["success"]}, task
    assert task["settings"]["pstack"] == ctx.delivery_settings["pstack"], task
    scoped(ctx, "dispatch", "protect", rejection="no matching ready ticket")


@when("I record {reference} as a reference for the first ticket")
def record_ref(ctx, reference):
    local = ctx.delivery_settings["tracker"]["kind"] == "local"
    scoped(ctx, "link-ticket", "publish", "--ref", reference,
           rejection="configure a shared tracker" if local else None)
    ctx.delivery_ref = None if local else reference


@then("the board and PStack brief show the expected {tracker} reference")
def inspect_reference(ctx, tracker):
    published, _ = board(ctx)
    assert published["ref"] == ctx.delivery_ref, published
    packet = yaml.safe_load(brief(ctx).split("```yaml\n", 1)[1].split("```", 1)[0])["delivery"]
    assert packet["settings"]["tracker"]["kind"] == tracker, packet
    assert packet["references"].get("publish") == ctx.delivery_ref, packet
    (ctx.setup_scope[0] / ".lens" / TOPIC / "product.json").unlink()
    scoped(ctx, "tracker", rejection="bind the topic first")
    scoped(ctx, "dispatch", rejection="bind the topic first")
