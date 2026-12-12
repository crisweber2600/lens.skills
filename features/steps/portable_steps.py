import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

import yaml
from behave import given, then, when

SKILL = Path(__file__).resolve().parents[2] / ".agents/skills/lens-flow"
METHODS = (
    "methods/bmad/brainstorming/scripts/ideas.py",
    "methods/pocock/grill-with-docs/METHOD.md",
    "methods/pstack/poteto-mode/METHOD.md",
)
REVIEW_ARGS = ("--by", "Reviewer", "--result", "Checked the decision and examples")


@given("only the Lens skill is installed in a temporary directory")
def install(ctx):
    tmp = TemporaryDirectory(prefix="portable lens ")
    ctx.add_cleanup(tmp.cleanup)
    ctx.root = Path(tmp.name)
    ctx.skill = shutil.copytree(SKILL, ctx.root / "copied skill")
    ctx.first, ctx.second = ctx.root / "first", ctx.root / "second"
    ctx.first.mkdir()
    ctx.second.mkdir()
    ctx.profile = ctx.root / "fake profile"
    ctx.env = dict(os.environ, CODEX_HOME=str(ctx.profile),
                   BMAD_BRAINSTORMING_DIR=str(ctx.profile / "bmad-brainstorming"))


def invoke(ctx, project, *args, fails=False):
    result = subprocess.run(
        [sys.executable, ctx.skill / "scripts/flow.py", *args], cwd=project, env=ctx.env,
        capture_output=True, encoding="utf-8", timeout=30,
    )
    output = result.stdout + result.stderr
    assert (result.returncode != 0) == fails, output
    return output


@then("the method inventory lists the bundled files relative to the skill")
def inventory(ctx):
    output = invoke(ctx, ctx.first, "methods").replace("\\", "/")
    assert f"{ctx.skill.name}/" not in output, output
    for path in METHODS:
        assert (ctx.skill / path).is_file() and path in output, output


@when("I move the bundled {file} to a simulated profile")
def partial_install(ctx, file):
    ctx.missing = file
    target = (ctx.profile / "bmad-brainstorming/scripts/ideas.py" if file == METHODS[0]
              else ctx.profile / "skills" / Path(file).parent.name / "SKILL.md")
    target.parent.mkdir(parents=True)
    (ctx.skill / file).rename(target)


@when("I remove only the grilling entry from the bundled file list")
def omit_grilling(ctx):
    ctx.missing = "methods/pocock/grilling/METHOD.md"
    manifest = ctx.skill / "methods/files.txt"
    entries = manifest.read_text("utf-8").splitlines()
    entries.remove(ctx.missing)
    manifest.write_text("\n".join(entries) + "\n", "utf-8")
    assert (ctx.skill / ctx.missing).is_file()


@then("the method inventory fails and names the missing file")
def missing(ctx):
    output = invoke(ctx, ctx.first, "methods", fails=True).replace("\\", "/")
    assert ctx.missing in output, output


def begin(ctx, project, slug, idea):
    invoke(ctx, project, "start", slug, "--topic", "Markers", "--goal", "Keep my place")
    invoke(ctx, project, "note", slug, "user", "idea", idea)


def plan_session(ctx, project, slug, idea):
    invoke(ctx, project, "plan", slug, "--outcome", idea, "--question", "Which marker?")
    path = project / ".lens" / slug / "plan.yaml"
    plan = yaml.safe_load(path.read_text("utf-8"))
    # Load the older standalone format to test pre-journey handoffs across copies.
    assert plan.pop("guided") is True
    assert plan["route"] == "grill-with-docs"
    plan["decisions"]["d1"].update(answer=idea, reason="Distinctive marker")
    plan["examples"] = {
        "success": dict(given="A line", when="Mark it", then="Marker saved", observe="Reopen the line"),
        "boundary": dict(given="No line", when="Mark it", then="Rejected", observe="Check no marker saved"),
    }
    path.write_text(yaml.safe_dump(plan, sort_keys=False), "utf-8")


@when("I start conversations with distinct ideas")
def interleave(ctx):
    ctx.sessions = [(ctx.root / row["project"], row["slug"], row["idea"]) for row in ctx.table]
    for project, slug, idea in ctx.sessions:
        begin(ctx, project, slug, idea)


@then("each resume, default plan and handoff contains only its own idea")
def isolated(ctx):
    for project, slug, idea in ctx.sessions:
        resume = invoke(ctx, project, "status", slug)
        plan_session(ctx, project, slug, idea)
        plan = invoke(ctx, project, "status", slug)
        invoke(ctx, project, "review", slug, *REVIEW_ARGS)
        invoke(ctx, project, "handoff", slug)
        folder = project / ".lens" / slug
        log = (folder / "ideas.md").read_text("utf-8")
        brief = (folder / "brief.md").read_text("utf-8")
        for text in (resume, plan, log, brief):
            assert [fact for _, _, fact in ctx.sessions if fact in text] == [idea], text
    assert not (ctx.skill / ".lens").exists()


@given("I copy a completed plan and log to {destination}")
def clone_plan(ctx, destination):
    begin(ctx, ctx.first, "alpha", "Amber sentinel")
    plan_session(ctx, ctx.first, "alpha", "Amber sentinel")
    ctx.project, ctx.slug = {
        "another slug in the same project": (ctx.first, "beta"),
        "the same slug in another project": (ctx.second, "alpha"),
    }[destination]
    ctx.original = ctx.first / ".lens/alpha"
    ctx.copy = shutil.copytree(ctx.original, ctx.project / ".lens" / ctx.slug)


@when("I copy the original review to the new session")
def transfer_review(ctx):
    invoke(ctx, ctx.first, "review", "alpha", *REVIEW_ARGS)
    shutil.copyfile(ctx.original / "decision-review.json", ctx.copy / "decision-review.json")


@then("handoff requires a review in the new session")
def reject_review(ctx):
    output = invoke(ctx, ctx.project, "handoff", ctx.slug, fails=True)
    assert "review" in output.lower() and not (ctx.copy / "brief.md").exists(), output


@then("after its own review and handoff the new session rejects the original receipt")
def reject_receipt(ctx):
    invoke(ctx, ctx.first, "handoff", "alpha")
    invoke(ctx, ctx.first, "check", "alpha", "success", "--", sys.executable, "-c", "print('saved')")
    assert "success: command exited 0" in invoke(ctx, ctx.first, "status", "alpha")
    invoke(ctx, ctx.project, "review", ctx.slug, *REVIEW_ARGS)
    invoke(ctx, ctx.project, "handoff", ctx.slug)
    shutil.copyfile(ctx.original / "success.json", ctx.copy / "success.json")
    output = invoke(ctx, ctx.project, "status", ctx.slug)
    assert "success: missing or stale" in output, output


@given("alpha has a successful check and another topic has its own log")
def checked_alpha(ctx):
    begin(ctx, ctx.first, "alpha", "Amber sentinel")
    begin(ctx, ctx.first, "other", "Indigo sentinel")
    ctx.other_log = ".lens/other/ideas.md"
    plan_session(ctx, ctx.first, "alpha", "Amber sentinel")
    invoke(ctx, ctx.first, "review", "alpha", *REVIEW_ARGS)
    invoke(ctx, ctx.first, "handoff", "alpha")
    (ctx.first / "marker.py").write_text("from pathlib import Path\nPath('ran').touch()\n", "utf-8")
    invoke(ctx, ctx.first, "check", "alpha", "--source", "marker.py", "success",
           "--", sys.executable, "marker.py")
    assert "success: command exited 0" in invoke(ctx, ctx.first, "status", "alpha")
    (ctx.first / "ran").unlink()


@then("a check watching the other topic's log is rejected before the command runs")
def blocked_source(ctx):
    invoke(ctx, ctx.first, "check", "alpha", "--source", ctx.other_log, "boundary",
           "--", sys.executable, "marker.py", fails=True)
    assert not (ctx.first / "ran").exists()


@when("I replace the successful receipt's source with the other log and its correct hash")
def alter_source(ctx):
    path = ctx.first / ".lens/alpha/success.json"
    record = json.loads(path.read_text("utf-8"))
    record["sources"] = {ctx.other_log: hashlib.sha256((ctx.first / ctx.other_log).read_bytes()).hexdigest()}
    path.write_text(json.dumps(record), "utf-8")


@then("alpha reports that receipt as missing or stale")
def reject_other_log(ctx):
    output = invoke(ctx, ctx.first, "status", "alpha")
    assert "success: missing or stale" in output, output
