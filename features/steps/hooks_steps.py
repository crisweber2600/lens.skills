import json
import os
import shlex

from behave import given, then, when

from archive_steps import build_and_extract, package_sources
from setup_steps import git, init_checkout, run, setup


SKILL = ".agents/skills/lens-flow/SKILL.md"
GUIDANCE = b"# Project conventions\r\nRun the release checks.\r\n"
SESSION = {"matcher": "startup", "hooks": [{"type": "command", "command": "echo existing"}]}
PREFERENCES = b'model_reasoning_effort = "high"\n'
MALFORMED = b'{"hooks":{"SessionStart":['


@given("the Lens ZIP is installed in an isolated Home Repo")
def isolated_home(ctx):
    package_sources(ctx)
    build_and_extract(ctx)
    user = ctx.source.parent / "isolated user"
    user.mkdir()
    ctx.setup_env = dict(os.environ, HOME=str(user), USERPROFILE=str(user), CODEX_HOME=str(user / ".codex"),
                         GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull)
    ctx.setup_scope = (ctx.project, user, "setup")
    ctx.setup_original_map = None
    git(ctx, ctx.project, "init", "--quiet")
    ctx.guidance = ctx.project / "AGENTS.md"
    ctx.hooks = ctx.project / ".codex/hooks.json"


@when("I propose an empty Home Repo")
def propose_empty(ctx):
    ctx.setup_draft = setup(ctx, "empty")


@then("no Lens guidance or Codex hooks have been installed")
def no_hooks(ctx):
    assert not ctx.guidance.exists() and not ctx.hooks.exists()


@then("both Codex events direct the agent to the installed Lens skill")
def configured(ctx):
    for result in (ctx.setup_saved, setup(ctx, "hooks-verify")):
        assert result["hooks"]["status"] == "configured", result
        assert result["hooks"]["trust"], result
    text = ctx.guidance.read_text("utf-8")
    assert text.count("<!-- lens-flow:start -->") == text.count("<!-- lens-flow:end -->") == 1, text
    assert SKILL in text and (ctx.project / SKILL).is_file()
    hooks = json.loads(ctx.hooks.read_bytes())["hooks"]
    nested = ctx.project / "nested folder"
    nested.mkdir(exist_ok=True)
    for event in ("SessionStart", "UserPromptSubmit"):
        group, = [entry for entry in hooks[event] if entry != SESSION]
        assert "matcher" not in group, group
        hook, = group["hooks"]
        assert hook["type"] == "command", hook
        command = hook["commandWindows"] if os.name == "nt" else shlex.split(hook["command"])
        data = {"hook_event_name": event, "cwd": str(nested), "prompt": "PRIVATE_PROMPT"}
        output = run(command, nested, ctx.setup_env, input_text=json.dumps(data))
        assert SKILL in output and data["prompt"] not in output, output
    assert not (ctx.setup_scope[1] / ".codex").exists()


@when("I remove the prompt hook")
def remove_prompt(ctx):
    data = json.loads(ctx.hooks.read_bytes())
    del data["hooks"]["UserPromptSubmit"]
    ctx.hooks.write_text(json.dumps(data), "utf-8")


def installed_bytes(ctx):
    return ctx.guidance.read_bytes(), ctx.hooks.read_bytes()


@then("setup verification reports incomplete hooks without repairing them")
def verify_only(ctx):
    previous = installed_bytes(ctx)
    for command in ("verify", "hooks-verify"):
        result = setup(ctx, command)
        assert result["hooks"]["status"] == "incomplete", result
        assert installed_bytes(ctx) == previous


def install_twice(ctx, action):
    first = setup(ctx, action)
    assert first["hooks"]["status"] == "configured", first
    previous = installed_bytes(ctx)
    ctx.setup_saved = setup(ctx, action)
    assert installed_bytes(ctx) == previous


@when("I resume setup twice")
def resume_twice(ctx):
    install_twice(ctx, "resume")


@when("I install the Lens hooks twice without a setup draft")
def standalone_install(ctx):
    install_twice(ctx, "hooks-install")


@given("the Home Repo already has guidance, a session hook and Codex preferences")
def existing_settings(ctx):
    ctx.guidance.write_bytes(GUIDANCE)
    ctx.hooks.parent.mkdir()
    ctx.hooks.write_text(json.dumps({"hooks": {"SessionStart": [SESSION]}}), "utf-8")
    (ctx.hooks.parent / "config.toml").write_bytes(PREFERENCES)


@then("the original guidance, hook and preferences are preserved")
def preserved_settings(ctx):
    assert GUIDANCE in ctx.guidance.read_bytes()
    assert json.loads(ctx.hooks.read_bytes())["hooks"]["SessionStart"].count(SESSION) == 1
    assert (ctx.hooks.parent / "config.toml").read_bytes() == PREFERENCES


@given("the Home Repo has malformed Codex hooks and a proposed checkout")
def malformed_settings(ctx):
    ctx.hooks.parent.mkdir()
    ctx.hooks.write_bytes(MALFORMED)
    root = ctx.source.parent / "checkouts"
    init_checkout(ctx, root / "Orchard", "Orchard")
    ctx.setup_draft = setup(ctx, "scan", str(root))
    assert ctx.setup_draft["selection"] == {"Orchard": ["Orchard"]}


@then("setup reports incomplete hooks and preserves the malformed file")
def malformed_preserved(ctx):
    for result in (ctx.setup_saved, setup(ctx, "verify")):
        assert result["hooks"]["status"] == "incomplete", result
        assert ctx.hooks.read_bytes() == MALFORMED


@given("a Lens journey has a delivery brief")
def delivery_brief(ctx):
    journey = ctx.project / ".lens/guard-demo/journeys/first-run"
    journey.mkdir(parents=True)
    (journey / "brief.md").write_text("# Reviewed delivery brief\n", "utf-8")


def stop(ctx, message, active=False):
    group, = json.loads(ctx.hooks.read_bytes())["hooks"]["Stop"]
    hook, = group["hooks"]
    nested = ctx.project / "nested folder"
    nested.mkdir(exist_ok=True)
    command = hook["commandWindows"] if os.name == "nt" else shlex.split(hook["command"])
    data = {"hook_event_name": "Stop", "cwd": str(nested), "last_assistant_message": message,
            "stop_hook_active": active}
    return json.loads(run(command, nested, ctx.setup_env, input_text=json.dumps(data)))


@then("the Stop hook challenges completion claims without current proof")
def missing_proof(ctx):
    for message in ("Implementation complete.", "Completed AB#123.", "Work verified.", "### Completed",
                    "Implemented AB#123 and verified the behavior.", "All requested work is complete.",
                    "The work is now complete.", "I finished the implementation and everything passed.",
                    "All done.", "Closeout complete.",
                    "Implementation complete for `.lens/unknown/journeys/made-up`.",
                    "Implementation complete.\n\n```\n.lens/unknown/journeys/made-up\n```"):
        assert stop(ctx, message)["decision"] == "block", message
    forged = f"Lens verified guard-demo first-run verified-{'0' * 64}.md"
    assert stop(ctx, forged)["decision"] == "block"
    retry = stop(ctx, "Implementation complete.", active=True)
    assert retry.get("decision") != "block" and retry["systemMessage"]


@then("the Stop hook allows genuine design questions and open status")
def open_delivery(ctx):
    for message in ("Implementation is not complete. The proof is blocked.",
                    "Verified the implementation is still incomplete.",
                    "The implementation is complete once the tests pass.",
                    "Should we consider implementation complete after the first check?",
                    "Implementation complete is the next milestone.", "The journey remains open for review."):
        assert stop(ctx, message) == {}, message
