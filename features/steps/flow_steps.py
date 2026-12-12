import json
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

import yaml
from behave import given, then, when

FLOW = Path(__file__).resolve().parents[2] / ".agents/skills/lens-flow/scripts/flow.py"
EXPORT = (sys.executable, "-m", "json.tool", "draft.json", "export.json")
REVIEW = ("--by", "Reviewer", "--result", "Checked against decisions")
GOAL = "Read my draft offline"
OUTCOME = "Export a readable copy"


def flow(ctx, action, *args, fails=False):
    result = subprocess.run(
        [sys.executable, FLOW, action, "draft", *args], cwd=ctx.project,
        capture_output=True, encoding="utf-8", timeout=30,
    )
    output = result.stdout + result.stderr
    assert (result.returncode != 0) == fails, output
    ctx.exit_code = result.returncode
    return output


def save(ctx):
    ctx.plan_path.write_text(yaml.safe_dump(ctx.plan, sort_keys=False), "utf-8")


@given("I paused a BMad brainstorm about exporting a draft")
def brainstorm(ctx):
    tmp = TemporaryDirectory(prefix="lens flow ")
    ctx.add_cleanup(tmp.cleanup)
    ctx.project = Path(tmp.name)
    ctx.folder = ctx.project / ".lens/draft"
    ctx.plan_path = ctx.folder / "plan.yaml"
    flow(ctx, "start", "--topic", "Draft exports", "--goal", GOAL, "--mode", "partner")
    flow(ctx, "note", "user", "idea", "Save a local file")
    flow(ctx, "note", "coach", "idea", "Offer cloud sync")


@when("I resume in another process")
def resume(ctx):
    ctx.status = flow(ctx, "status")


@then("the original goal and attributed ideas are still in order")
def ideas(ctx):
    log = (ctx.folder / "ideas.md").read_text("utf-8")
    assert GOAL in log and log.strip() in ctx.status
    assert log.index("(idea by user) Save a local file") < log.index("(idea by coach) Offer cloud sync")
    assert "status: complete" not in log and not ctx.plan_path.exists()


@given("I choose {route}")
@when("I choose {route}")
def choose(ctx, route):
    flow(ctx, "plan", route, "--outcome", OUTCOME, "--why", GOAL, "--constraint", "Work offline",
         "--park", "Cloud sync", "--question", "Which format?", "--question", "Which file name?")
    ctx.plan = yaml.safe_load(ctx.plan_path.read_text("utf-8"))
    assert ctx.plan.pop("guided") is True
    # These scenarios exercise plans saved before journeys were introduced.
    save(ctx)
    assert ctx.plan["route"] == route
    assert "interview_review" not in ctx.plan


@then("the completed brainstorm leads to the focused questions")
def focused(ctx):
    log = (ctx.folder / "ideas.md").read_text("utf-8")
    assert "status: complete" in log and f"(decision by user) {OUTCOME}" in log
    assert "grill-with-docs ready: d1, d2" in flow(ctx, "status")


@given("the file name depends on the export format")
def dependency(ctx):
    ctx.plan["decisions"]["d2"]["needs"] = ["d1"]
    save(ctx)


@then("only the {subject} question is ready")
def ready(ctx, subject):
    key = {"format": "d1", "file name": "d2"}[subject]
    assert f"wayfinder ready: {key}" in flow(ctx, "status").splitlines()


@when("I settle the format")
def settle(ctx):
    ctx.plan["decisions"]["d1"].update(answer="JSON", reason="Keep nested data")
    save(ctx)


@when("I settle the file name, add a question depending on it and reopen the format")
def reopen(ctx):
    decisions = ctx.plan["decisions"]
    decisions["d2"].update(answer="export.json", reason="Keep the draft intact")
    decisions["d3"] = dict(question="Overwrite an existing export?", needs=["d2"], answer="", reason="")
    decisions["d1"]["answer"] = ""
    save(ctx)


def complete(ctx):
    settle(ctx)
    ctx.plan["decisions"]["d2"].update(answer="export.json", reason="Keep the draft intact")
    ctx.plan["examples"] = {
        "success": dict(given="A draft", when="Export it", then="Readable JSON", observe="Parse export.json"),
        "boundary": dict(given="No draft", when="Export it", then="Error", observe="Check nonzero exit and no output file"),
    }


@given("I complete the plan except for {gap}")
def incomplete(ctx, gap):
    complete(ctx)
    if gap == "an in-scope unknown":
        ctx.plan["unknowns"].append("Conflicts with an existing export")
    elif gap == "an answered cycle":
        ctx.plan["decisions"]["d1"]["needs"] = ["d2"]
        ctx.plan["decisions"]["d2"]["needs"] = ["d1"]
    elif gap == "a null answer":
        ctx.plan["decisions"]["d1"]["answer"] = None
    elif gap == "the boundary proof":
        ctx.plan["examples"]["boundary"]["observe"] = ""
    else:
        assert gap == "independent review"
    save(ctx)
    if gap != "independent review":
        flow(ctx, "review", *REVIEW, fails=True)
    assert not (ctx.folder / "decision-review.json").exists()


@then('handoff is blocked by "{reason}"')
def blocked(ctx, reason):
    output = flow(ctx, "handoff", fails=True)
    assert reason in output.lower(), output
    assert not (ctx.folder / "brief.md").exists()


@given("I hand off the reviewed plan")
@when("I hand off the reviewed plan")
def handoff(ctx):
    complete(ctx)
    save(ctx)
    flow(ctx, "review", *REVIEW)
    assert (ctx.folder / "decision-review.json").is_file()
    flow(ctx, "handoff")


@then("the PStack brief preserves the goal, scope, decisions and examples")
def brief(ctx):
    text = (ctx.folder / "brief.md").read_text("utf-8")
    assert GOAL in text and "ideas.md" in text
    method = "methods/pstack/poteto-mode/METHOD.md"
    assert method in text and (FLOW.parents[1] / method).is_file()
    assert yaml.safe_load(text.split("```yaml")[1].split("```")[0]) == ctx.plan
    assert ctx.plan["outcome"] == OUTCOME and ctx.plan["why"] == GOAL
    assert ctx.plan["constraints"] == ["Work offline"] and ctx.plan["parked"] == ["Cloud sync"]


@given("Lens suggests skipping a hosted preview for this offline export")
def proposed_exception(ctx):
    complete(ctx)
    ctx.plan["decisions"]["preview"] = dict(
        question="Skip the standard hosted preview for this export?", needs=["d1"],
        recommendation="Check the exported file locally.", answer="", reason="",
    )
    save(ctx)
    flow(ctx, "review", *REVIEW, fails=True)


@when("I accept the exception and hand off the reviewed plan")
def accepted_exception(ctx):
    ctx.plan["decisions"]["preview"].update(
        answer="Skip the hosted preview for this export only.",
        reason="The file must be usable without a network connection.",
    )
    ctx.plan["examples"]["success"]["observe"] = "Parse export.json offline and compare it with the draft."
    save(ctx)
    flow(ctx, "review", *REVIEW)
    flow(ctx, "handoff")


@then("PStack receives the scoped exception and replacement check")
def check_exception(ctx):
    text = (ctx.folder / "brief.md").read_text("utf-8")
    payload = yaml.safe_load(text.split("```yaml")[1].split("```")[0])
    assert payload["decisions"]["preview"] == ctx.plan["decisions"]["preview"]
    assert payload["examples"]["success"]["observe"] == ctx.plan["examples"]["success"]["observe"]


@then("reopening that choice invalidates the handoff")
def reopen_exception(ctx):
    ctx.plan["decisions"]["preview"].update(answer="", reason="")
    save(ctx)
    assert "preview" in flow(ctx, "check", "success", "--", *EXPORT, fails=True)
    assert not (ctx.folder / "success.json").exists()


def export(ctx, fails=False):
    flow(ctx, "check", "success", "--", *EXPORT, fails=fails)
    receipt = json.loads((ctx.folder / "success.json").read_text("utf-8"))
    assert receipt["command"] == list(EXPORT) and receipt["exit"] == ctx.exit_code
    return receipt


@when("I check export before creating the draft")
def red(ctx):
    ctx.failure = export(ctx, fails=True)


@then("the failed command and its error are recorded")
def failed(ctx):
    assert "draft.json" in ctx.failure["output"]
    assert "success: failed" in flow(ctx, "status")


@when("I create the draft and repeat the check")
def green(ctx):
    ctx.data = {"message": "Hello", "tags": ["offline"]}
    (ctx.project / "draft.json").write_text(json.dumps(ctx.data), "utf-8")
    export(ctx)


@then("the exported data matches the draft and the boundary is still unchecked")
def observed(ctx):
    assert json.loads((ctx.project / "export.json").read_text("utf-8")) == ctx.data
    status = flow(ctx, "status")
    assert "success: command exited 0" in status and "boundary: missing" in status


@when("I change the agreed file name")
def edit(ctx):
    ctx.plan["decisions"]["d2"]["answer"] = "archive.json"
    ctx.plan["examples"]["success"]["observe"] = "Parse archive.json"
    save(ctx)


@then("the old brief cannot run another check")
def stale(ctx):
    (ctx.project / "export.json").unlink()
    output = flow(ctx, "check", "success", "--", *EXPORT, fails=True)
    assert "stale" in output and not (ctx.project / "export.json").exists()


@then("handoff requires a new review and cannot reuse the old check")
def refreshed(ctx):
    assert "review" in flow(ctx, "handoff", fails=True).lower()
    flow(ctx, "review", *REVIEW)
    flow(ctx, "handoff")
    stale_receipt(ctx)


@when("I check a script that prints success without creating an export")
def output_only(ctx):
    ctx.script = ctx.project / "file.py"
    ctx.script.write_text("print('success')", "utf-8")
    flow(ctx, "check", "--source", "file.py", "success", "--", sys.executable, "file.py")


@then("status reports a zero exit without claiming verification")
def unproven(ctx):
    assert not (ctx.project / "export.json").exists()
    status = flow(ctx, "status")
    assert "success: command exited 0" in status
    assert "success: passed" not in status and "success: verified" not in status


@when("I change the script")
def change(ctx):
    ctx.script.write_text("raise SystemExit(1)", "utf-8")


@then("its saved result is stale")
def stale_receipt(ctx):
    assert "success: missing or stale" in flow(ctx, "status")


@when("I check that an absent draft is rejected without exporting anything")
def boundary(ctx):
    script = ctx.project / "check_missing.py"
    script.write_text("""import subprocess, sys
from pathlib import Path
result = subprocess.run(sys.argv[1:], capture_output=True)
assert result.returncode != 0 and b'draft.json' in result.stderr, result
assert not Path('export.json').exists()
print('Missing draft rejected. No export created.')
""", "utf-8")
    flow(ctx, "check", "--source", script.name, "boundary", "--", sys.executable, script.name, *EXPORT)


@then("the boundary receipt shows the rejection and absence of output")
def boundary_result(ctx):
    receipt = json.loads((ctx.folder / "boundary.json").read_text("utf-8"))
    assert receipt["exit"] == 0 and "Missing draft rejected. No export created." in receipt["output"]
    assert not (ctx.project / "export.json").exists()

@when("I finish a new interview with both examples")
def new_plan(ctx):
    flow(ctx, "plan", "--outcome", OUTCOME, "--question", "Which format?", "--question", "What name?")
    ctx.plan = yaml.safe_load(ctx.plan_path.read_text("utf-8"))
    assert ctx.plan["guided"]
    complete(ctx)
    save(ctx)


@then("a general handoff is refused before any development brief exists")
def guided_gate(ctx):
    assert "--journey" in flow(ctx, "handoff", fails=True)
    assert not (ctx.folder / "brief.md").exists()


def prepare_approach(ctx):
    flow(ctx, "journey", "export", "--outcome", OUTCOME, "--decision", "d1", "--decision", "d2")
    ctx.scope = ctx.folder / "journeys/export"
    ctx.approach = ctx.scope / "approach.md"
    ctx.approach.write_text("Disposable terminal export with mock files", "utf-8")
    ctx.revision = flow(ctx, "present", "export", "approach").strip()


def accept_approach(ctx, fails=False):
    return flow(ctx, "approve", "export", "approach", ctx.revision, "--by", "Owner",
                "--reason", "Try the isolated command", fails=fails)


@when("I present an approach then change the proposed trial")
def change_approach(ctx):
    prepare_approach(ctx)
    ctx.approach.write_text("Modify the application directly", "utf-8")


@then("approving the earlier approach leaves the trial unapproved")
def reject_stale_approach(ctx):
    assert "stale" in accept_approach(ctx, fails=True)
    assert not (ctx.scope / "approvals/approach.json").exists()


@when("I approve an approach and write a contradictory boundary scenario")
def contradict(ctx):
    prepare_approach(ctx)
    accept_approach(ctx)
    (ctx.scope / "prototype.md").write_text("Export the draft", "utf-8")
    (ctx.scope / "logic.mmd").write_text("flowchart TD\nDraft --> Export", "utf-8")
    (ctx.scope / "scenarios.feature").write_text(
        "Feature: Export\nScenario: success\nGiven A draft\nWhen Export it\nThen Readable JSON\n"
        "Scenario: boundary\nGiven No draft\nWhen Export it\nThen Export an empty document\n", "utf-8")


@then("Lens refuses to present the inconsistent journey")
def reject_wrong_bdd(ctx):
    assert "Scenario: boundary" in flow(ctx, "present", "export", "journey", fails=True)
    assert not (ctx.scope / "approvals/pending.json").exists()
