import json
import subprocess
import sys

from behave import given, then, when

from setup_steps import MAP, SCRIPT, map_bytes, select, setup


REMOVAL = r"""
from pathlib import Path
from uuid import uuid4
import json

def remove_link():
    path = Path("lens-repositories.json")
    data = json.loads(path.read_bytes())
    product = next(key for key, name in data["products"].items() if name == "Orchard")
    shared = next(entry for entry in data["repositories"] if entry["name"] == "ui-kit")
    shared["products"].remove(product)
    data["revision"] = uuid4().hex
    raw = (json.dumps(data, indent=2) + "\n").encode("utf-8")
    temporary = path.with_suffix(".user-edit")
    temporary.write_bytes(raw)
    temporary.replace(path)
    return raw
"""


DRIVER = r"""
import json
import os
import runpy
import sys
from pathlib import Path

script, mode, topic, *args = sys.argv[1:]
sys.path.insert(0, str(Path(script).parent))
import registration

original_stage = registration.stage_map

def interrupted_stage(path, target):
    shared, = target["repositories"]
    assert shared["name"] == "ui-kit" and len(shared["products"]) == 2
    lines = registration.encode(target).splitlines(keepends=True)
    repository_start = lines.index(b'  "repositories": [\n')
    first_link = ('        ' + json.dumps(shared["products"][0]) + ',\n').encode("utf-8")
    last_staged_line = lines.index(first_link, repository_start)
    with path.open("xb") as stream:
        stream.writelines(lines[:last_staged_line + 1])
        stream.flush()
        os.fsync(stream.fileno())
    os._exit(77)

def stage_with_user_edit(path, target):
    original_stage(path, target)
    edit = remove_link()
    Path("user-edit-evidence").write_bytes(edit)

registration.stage_map = interrupted_stage if mode == "interrupt" else stage_with_user_edit
sys.argv = [script, "--topic", topic, *args]
runpy.run_path(script, run_name="__main__")
"""


def process(ctx, *args):
    home, user, _ = ctx.setup_scope
    env = dict(ctx.setup_env, HOME=str(user), USERPROFILE=str(user),
               CODEX_HOME=str(user / ".codex"))
    return subprocess.run([sys.executable, "-B", *args], cwd=home, env=env,
                          capture_output=True, encoding="utf-8", timeout=30)


@given("the shared checkout is already registered for Orchard")
def seed_shared_map(ctx):
    draft = setup(ctx, "scan", str(ctx.setup_parent))
    draft = select(ctx, {"shared/ui-kit": ["Orchard"]}, draft=draft)
    assert setup(ctx, "approve", draft["revision"])["status"] == "saved"
    assert setup(ctx, "verify")["status"] == "saved"


@when("the process dies after staging the shared repository and its first link")
def interrupt_approval(ctx):
    home, _, topic = ctx.setup_scope
    ctx.recovery_base = map_bytes(ctx.setup_scope)
    result = process(ctx, "-c", DRIVER, SCRIPT, "interrupt", topic,
                     "approve", ctx.setup_draft["revision"])
    assert result.returncode == 77 and not result.stdout, result
    staged, = (home / ".lens" / topic).rglob("*.part")
    # Close the JSON at the interruption point to independently read what landed.
    partial = json.loads(staged.read_bytes().removesuffix(b",\n") + b"\n]}]}")
    shared, = partial["repositories"]
    assert shared["name"] == "ui-kit" and shared["id"], partial
    assert [partial["products"][link] for link in shared["products"]] == ["Orchard"], partial
    ctx.recovery_staged_id = shared["id"]


@then("no unverified save has been confirmed or published")
def no_early_success(ctx):
    assert map_bytes(ctx.setup_scope) == ctx.recovery_base
    status = setup(ctx, "show")
    assert status["status"] == "saving", status
    setup(ctx, "verify", rejection="no completed approval")


@when("I resume the interrupted setup twice")
def resume_twice(ctx):
    ctx.setup_saved = setup(ctx, "resume")
    assert ctx.setup_saved["status"] == "saved", ctx.setup_saved
    ctx.recovery_published = map_bytes(ctx.setup_scope)
    assert ctx.recovery_published and ctx.recovery_published != ctx.recovery_base
    assert setup(ctx, "resume") == ctx.setup_saved


@then("the second resume leaves the published map byte-for-byte intact")
def unchanged_after_resume(ctx):
    assert map_bytes(ctx.setup_scope) == ctx.recovery_published
    shared, = ctx.setup_map["repositories"]
    assert shared["id"] == ctx.recovery_staged_id, shared


@when("another user removes the Orchard link from the published map")
def edit_published_map(ctx):
    ctx.recovery_base = map_bytes(ctx.setup_scope)
    result = process(ctx, "-c", REMOVAL + "\nremove_link()")
    assert result.returncode == 0, result
    ctx.recovery_user_edit = map_bytes(ctx.setup_scope)


@when("another user removes the Orchard link after recovery finishes staging")
def edit_during_recovery(ctx):
    home, _, topic = ctx.setup_scope
    result = process(ctx, "-c", REMOVAL + DRIVER, SCRIPT, "edit", topic, "resume")
    assert result.returncode != 0 and not result.stdout, result
    assert "preserve the newer edit" in result.stderr.lower(), result
    ctx.recovery_user_edit = (home / "user-edit-evidence").read_bytes()


@when("I try to confirm or resume the original approval")
def reject_original_save(ctx):
    _, _, topic = ctx.setup_scope
    for action in ("show", "verify", "resume"):
        result = process(ctx, SCRIPT, "--topic", topic, action)
        if action == "show" and result.returncode == 0:
            assert json.loads(result.stdout)["status"] == "saving", result
        else:
            assert result.returncode != 0 and not result.stdout, result
            assert any(message in result.stderr.lower() for message in (
                "preserve the newer edit", "differs from the approved result", "no completed approval",
            )), result
        assert map_bytes(ctx.setup_scope) == ctx.recovery_user_edit


@then("the newer revision and the removed link are preserved")
def verify_newer_map(ctx):
    result = process(ctx, "-c",
                     "import sys; from pathlib import Path; print(Path(sys.argv[1]).read_bytes().hex())", MAP)
    assert result.returncode == 0, result
    assert bytes.fromhex(result.stdout) == ctx.recovery_user_edit
    edited = json.loads(ctx.recovery_user_edit)
    expected = json.loads(ctx.recovery_base)
    assert edited["revision"] != expected["revision"]
    expected["revision"] = edited["revision"]
    product = next(key for key, name in expected["products"].items() if name == "Orchard")
    shared, = expected["repositories"]
    shared["products"].remove(product)
    assert edited == expected


@then("independent setup work can still be saved in the Home Repo")
def independent_setup(ctx):
    home, _, _ = ctx.setup_scope
    user = ctx.setup_root / "independent user"
    user.mkdir()
    scope = (home, user, "independent-setup")
    draft = setup(ctx, "scan", str(ctx.setup_parent), scope=scope)
    draft = select(ctx, {"Orchard/api": ["Orchard"]}, scope=scope, draft=draft)
    assert setup(ctx, "approve", draft["revision"], scope=scope)["status"] == "saved"
    assert setup(ctx, "verify", scope=scope)["status"] == "saved"
    previous = json.loads(ctx.recovery_user_edit)
    saved = json.loads(map_bytes(scope))
    assert saved["revision"] != previous["revision"]
    assert saved["products"] == previous["products"]
    new_entry, = [entry for entry in saved["repositories"] if entry not in previous["repositories"]]
    assert new_entry["name"] == "api" and [saved["products"][key] for key in new_entry["products"]] == [
        "Orchard",
    ]
    assert len(saved["repositories"]) == 2 and previous["repositories"][0] in saved["repositories"]
