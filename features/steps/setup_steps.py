import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from behave import given, then, when


SKILLS = Path(__file__).resolve().parents[2] / ".agents" / "skills"
SCRIPT = ".agents/skills/lens-flow/scripts/setup_lens.py"
MAP = "lens-repositories.json"
SHARED = {"shared/ui-kit": ["Orchard", "Harbor"]}
EDITED = {"Orchard/web": ["Orchard"], **SHARED}
PROPOSED = {
    "Orchard/api": ["Orchard"],
    "Harbor/web": ["Harbor"],
    **EDITED,
}
EXPERIMENT = "scratch/experiment"


def run(command, cwd, env, rejection=None, input_text=None):
    result = subprocess.run(command, cwd=cwd, env=env, capture_output=True,
                            encoding="utf-8", input=input_text, timeout=30)
    if rejection:
        assert result.returncode != 0 and rejection in result.stderr.lower(), result
        return None
    assert result.returncode == 0, result
    return result.stdout


def setup(ctx, *args, scope=None, rejection=None, input_text=None):
    home, user, topic = scope or ctx.setup_scope
    env = dict(ctx.setup_env, HOME=str(user), USERPROFILE=str(user),
               CODEX_HOME=str(user / ".codex"))
    result = run([sys.executable, "-B", SCRIPT, "--topic", topic, *args],
                 home, env, rejection, input_text)
    return json.loads(result) if result is not None else None


def git(ctx, path, *args):
    return run(["git", *args], path, ctx.setup_env)


def init_checkout(ctx, path, text):
    path.mkdir(parents=True, exist_ok=True)
    git(ctx, path, "init", "--quiet")
    (path / "README.md").write_text(text, encoding="utf-8")
    git(ctx, path, "add", ".")
    git(ctx, path, "-c", "user.name=Setup Fixture", "-c", "user.email=fixture@example.invalid",
        "commit", "--quiet", "-m", "Initial checkout")


def install(ctx, destination):
    destination.mkdir()
    git(ctx, destination, "init", "--quiet")
    for name in ("lens-flow", "setup-lens"):
        shutil.copytree(SKILLS / name, destination / ".agents" / "skills" / name,
                        ignore=shutil.ignore_patterns("__pycache__"))


def source_state(ctx):
    return {
        path.relative_to(ctx.setup_root).as_posix(): (
            hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else None
        )
        for root in ctx.setup_source_roots
        for path in root.rglob("*")
    }


def map_bytes(scope):
    path = scope[0] / MAP
    return path.read_bytes() if path.exists() else None


def assert_selection(actual, expected):
    assert actual.keys() == expected.keys(), actual
    for path, products in expected.items():
        assert sorted(actual[path]) == sorted(products), actual


@given("a clean Lens installation and isolated local Git checkouts")
def install_setup(ctx):
    temp = TemporaryDirectory(prefix="lens setup ")
    ctx.add_cleanup(temp.cleanup)
    ctx.setup_root = root = Path(temp.name)
    ctx.setup_parent = root / "supplied parent"
    ctx.setup_source_roots = [ctx.setup_parent]
    home, user = root / "home one", root / "isolated user one"
    user.mkdir()
    ctx.setup_env = dict(os.environ, GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull)
    install(ctx, home)
    ctx.setup_scope = (home, user, "setup-local")
    for relative in (*PROPOSED, EXPERIMENT):
        checkout = ctx.setup_parent / relative
        if relative in {"Orchard/web", "Harbor/web"}:
            checkout.mkdir(parents=True)
            (checkout / "package.json").write_text(json.dumps({
                "dependencies": {"ui-kit": "file:../../shared/ui-kit"},
            }), encoding="utf-8")
        init_checkout(ctx, checkout, relative)
    ctx.setup_original_sources = source_state(ctx)
    ctx.setup_original_map = map_bytes(ctx.setup_scope)


@when("I scan the supplied parent for repositories")
def scan(ctx):
    ctx.setup_draft = setup(ctx, "scan", str(ctx.setup_parent))


@then("the proposal groups the nested checkouts and excludes the experiment")
def proposed(ctx):
    draft = ctx.setup_draft
    assert draft["status"] == "pending", draft
    assert_selection(draft["selection"], PROPOSED)
    assert draft["excluded"] == [EXPERIMENT], draft
    message = draft["message"].replace("\\", "/")
    for path in (*PROPOSED, EXPERIMENT):
        assert path in message and (ctx.setup_parent / path).as_posix() not in message, draft
    assert map_bytes(ctx.setup_scope) == ctx.setup_original_map


def select(ctx, selection, scope=None, draft=None, rejection=None):
    revision = (draft or ctx.setup_draft)["revision"]
    return setup(ctx, "select", revision, "-", scope=scope, rejection=rejection,
                 input_text=json.dumps(selection))


@when("I select only the shared checkout for both products")
def select_shared(ctx):
    ctx.setup_draft = select(ctx, SHARED)
    assert_selection(ctx.setup_draft["selection"], SHARED)


@when("I select no repositories")
def select_none(ctx):
    ctx.setup_draft = select(ctx, {})
    assert ctx.setup_draft["selection"] == {}, ctx.setup_draft
    assert set(ctx.setup_draft["excluded"]) == PROPOSED.keys() | {EXPERIMENT}


@when("I select the Orchard web checkout and the shared checkout")
def select_edited(ctx):
    ctx.setup_draft = select(ctx, EDITED)


@when("I ask for clarification of the edited proposal")
def clarify(ctx):
    ctx.setup_earlier_revision = ctx.setup_draft["revision"]
    clarified = setup(ctx, "clarify", ctx.setup_earlier_revision)
    assert clarified["message"], clarified
    assert clarified["revision"] != ctx.setup_earlier_revision, clarified
    assert_selection(clarified["selection"], ctx.setup_draft["selection"])
    assert clarified["excluded"] == ctx.setup_draft["excluded"], clarified
    ctx.setup_draft = clarified


@then("the edited proposal is pending and the map is unchanged")
def pending_edited(ctx):
    draft = setup(ctx, "show")
    assert draft["revision"] == ctx.setup_draft["revision"], draft
    assert draft["status"] == "pending", draft
    assert_selection(draft["selection"], EDITED)
    assert set(draft["excluded"]) == (PROPOSED.keys() - EDITED.keys()) | {EXPERIMENT}
    assert map_bytes(ctx.setup_scope) == ctx.setup_original_map


@when("I approve the current setup proposal")
def approve(ctx):
    assert ctx.setup_draft["status"] == "pending", ctx.setup_draft
    assert map_bytes(ctx.setup_scope) == ctx.setup_original_map
    ctx.setup_saved = setup(ctx, "approve", ctx.setup_draft["revision"])


@then("the verified map has exactly the approved repository and product links")
def verify(ctx):
    expected = ctx.setup_draft["selection"]
    for result in (ctx.setup_saved, setup(ctx, "verify")):
        assert result["status"] == "saved" and result["message"], result
        assert_selection(result["selection"], expected)
        assert set(result["excluded"]) == set(ctx.setup_draft["excluded"]), result
    raw = run([sys.executable, "-B", "-c",
               "from pathlib import Path; print(Path('lens-repositories.json').read_text('utf-8'))"],
              ctx.setup_scope[0], ctx.setup_env)
    saved = ctx.setup_map = json.loads(raw)
    assert saved["version"] == 1 and saved["revision"], saved
    assert sorted(saved["products"].values()) == sorted({
        product for products in expected.values() for product in products
    }), saved
    repositories = saved["repositories"]
    assert len(repositories) == len({row["id"] for row in repositories}) == len(expected), saved
    actual_links = sorted(
        (row["name"], sorted(saved["products"][product] for product in row["products"]))
        for row in repositories
    )
    expected_links = sorted((Path(path).name, sorted(products)) for path, products in expected.items())
    assert actual_links == expected_links, saved


@then("setup confirms the empty selection without asking for a repository")
def verify_empty_confirmation(ctx):
    assert not ctx.setup_map["repositories"] and not ctx.setup_map["products"], ctx.setup_map
    assert "?" not in ctx.setup_saved["message"], ctx.setup_saved


@then("the source checkouts are unchanged")
def unchanged_sources(ctx):
    assert source_state(ctx) == ctx.setup_original_sources
    home = ctx.setup_scope[0]
    assert set(home.rglob(".git")) == {home / ".git"}


@given("a pending local proposal and a {context} proposal with {selection} selections")
def two_proposals(ctx, context, selection):
    home, user, topic = ctx.setup_scope
    if context == "different Home":
        home = ctx.setup_root / "home two"
        install(ctx, home)
    elif context == "different user":
        user = ctx.setup_root / "isolated user two"
        user.mkdir()
    else:
        assert context == "different topic", context
        topic = "another-setup"
    other = ctx.setup_other_scope = (home, user, topic)
    scan(ctx)
    select_edited(ctx)
    other_draft = setup(ctx, "scan", str(ctx.setup_parent), scope=other)
    other_selection = EDITED if selection == "identical" else SHARED
    other_draft = select(ctx, other_selection, scope=other, draft=other_draft)
    assert_selection(other_draft["selection"], other_selection)
    ctx.setup_both = [
        (ctx.setup_scope, ctx.setup_draft, map_bytes(ctx.setup_scope)),
        (other, other_draft, map_bytes(other)),
    ]


@when("I submit the local proposal's approval in the other context")
def foreign_approval(ctx):
    setup(ctx, "approve", ctx.setup_draft["revision"], scope=ctx.setup_other_scope, rejection="stale")


@then("both setup proposals and maps are unchanged")
def unchanged_proposals(ctx):
    for scope, original, original_map in ctx.setup_both:
        draft = setup(ctx, "show", scope=scope)
        assert draft["status"] == "pending", draft
        assert draft["revision"] == original["revision"], draft
        assert_selection(draft["selection"], original["selection"])
        assert map_bytes(scope) == original_map


@then("the shared map contains no private setup data")
def map_privacy(ctx):
    saved = ctx.setup_map
    assert saved.keys() == {"version", "revision", "products", "repositories"}, saved
    approved = ctx.setup_draft["trunks"]
    for row in saved["repositories"]:
        assert row.keys() in ({"id", "name", "products"}, {"id", "name", "products", "trunk"}), saved
        assert row.get("trunk", "main") in {
            data["branch"] for key, data in approved.items() if Path(key).name == row["name"]
        }, saved
    raw = json.dumps(saved)
    for private in (*PROPOSED, EXPERIMENT, ctx.setup_scope[2], ctx.setup_draft["revision"],
                    ctx.setup_root.name, ctx.setup_parent.name, ctx.setup_scope[1].name):
        assert private not in raw, raw


@given("an edited setup proposal and its earlier revision")
def two_revisions(ctx):
    scan(ctx)
    ctx.setup_earlier_revision = ctx.setup_draft["revision"]
    select_edited(ctx)
    assert ctx.setup_draft["revision"] != ctx.setup_earlier_revision


@when("I submit an edit containing an unknown repository")
def invalid_edit(ctx):
    select(ctx, {"Orchard/api": ["Orchard"], "Orchard/unknown": ["Orchard"]},
           rejection="unknown")


@when("I approve the earlier setup revision")
def stale_approval(ctx):
    setup(ctx, "approve", ctx.setup_earlier_revision, rejection="stale")


@then("the current edited proposal and map are unchanged")
def unchanged_edited(ctx):
    pending_edited(ctx)


@when("a replaced checkout changes the inputs to that approval")
def replace_checkout(ctx):
    checkout = ctx.setup_parent / "Orchard/web"
    preserved = ctx.setup_root / "preserved Orchard web"
    before = git(ctx, checkout, "rev-parse", "HEAD")
    checkout.rename(preserved)
    init_checkout(ctx, checkout, "Independent replacement checkout")
    assert git(ctx, checkout, "rev-parse", "HEAD") != before
    ctx.setup_source_roots.append(preserved)
    ctx.setup_original_sources = source_state(ctx)
    ctx.setup_rejection = "checkout"


@when("a newer map revision changes the inputs to that approval")
def advance_map(ctx):
    home, user, _ = ctx.setup_scope
    other = (home, user, "advance-map")
    draft = setup(ctx, "scan", str(ctx.setup_parent), scope=other)
    draft = select(ctx, {"Orchard/api": ["Orchard"]}, scope=other, draft=draft)
    assert setup(ctx, "approve", draft["revision"], scope=other)["status"] == "saved"
    advanced_map = map_bytes(ctx.setup_scope)
    assert advanced_map and advanced_map != ctx.setup_original_map
    ctx.setup_original_map = advanced_map
    ctx.setup_rejection = "stale"


@when("I attempt to approve the current setup revision")
def attempt_approval(ctx):
    setup(ctx, "approve", ctx.setup_draft["revision"], rejection=ctx.setup_rejection)

@when("I select the develop trunk on a checkout whose default is main")
def select_trunk(ctx):
    repo = ctx.setup_parent / "Orchard/web"
    git(ctx, repo, "branch", "-M", "main")
    git(ctx, repo, "branch", "develop")
    ctx.setup_original_sources = source_state(ctx)
    draft = setup(ctx, "scan", str(repo))
    key, = draft["selection"]
    ctx.setup_draft = setup(ctx, "set-trunk", draft["revision"], key, "develop")
    assert ctx.setup_draft["revision"] != draft["revision"]


@then("the reopened PR options offer GitHub and Azure DevOps on develop")
def pr_options(ctx):
    options = setup(ctx, "pr-options")["repositories"]
    assert options == ctx.setup_saved["prReview"]
    ctx.pr_option, = options
    assert ctx.pr_option["providers"] == ["github", "ado"]
    assert ctx.pr_option["trunk"] == "develop"


@then("PR review still requires its own approval")
def inactive_profile(ctx):
    setup(ctx, "pr-verify", ctx.pr_option["id"], rejection="pr profile")
