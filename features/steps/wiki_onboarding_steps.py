import json
import subprocess
import sys

from behave import then, when


SCRIPT = ".agents/skills/lens-flow/scripts/setup_lens.py"
FIXTURE = {
    "README.md": "# Dispatch\n\nPrint a delivery manifest from a shipment record.\n",
    "src/manifest.py": "def manifest(shipment):\n    return shipment['reference']\n",
    "tests/test_manifest.py": "from src.manifest import manifest\n\n"
    "def test_manifest():\n    assert manifest({'reference': 'BOX-7'}) == 'BOX-7'\n",
    "GLOSSARY.md": "# Glossary\n\nShipment reference means the depot tracking identifier.\n",
    "docs/adr/001-tracking.md": "# Keep depot tracking identifiers\n\nUse the depot reference on manifests.\n",
}
TECHNICAL_REVIEW = {
    "purpose": {"text": "The manifest presents the shipment reference.", "paths": ["README.md"]},
    "architecture": {"text": "The manifest entry point reads the reference from the shipment.",
                     "paths": ["src/manifest.py"]},
    "verification": {"text": "A regression test checks that the manifest returns the reference.",
                     "paths": ["tests/test_manifest.py"]},
}
PRODUCT_REVIEW = {
    "usage": {"text": "Dispatch prints a manifest for each shipment.", "paths": ["README.md"]},
    "domain": {"text": "A shipment reference is a depot tracking identifier.", "paths": ["GLOSSARY.md"]},
    "decisions": {"text": "The manifest uses the depot tracking identifier.",
                  "paths": ["docs/adr/001-tracking.md"]},
}


def command(ctx, cwd, args, *, data=None):
    _, user, _ = ctx.setup_scope
    env = dict(ctx.setup_env, HOME=str(user), USERPROFILE=str(user), CODEX_HOME=str(user / ".codex"))
    return subprocess.run(args, cwd=cwd, env=env, capture_output=True, encoding="utf-8",
                          input=None if data is None else json.dumps(data), timeout=30)


def setup(ctx, *args, data=None, rejection=None):
    home, _, topic = ctx.setup_scope
    result = command(ctx, home, [sys.executable, "-B", SCRIPT, "--topic", topic, *args], data=data)
    if rejection:
        assert result.returncode != 0 and rejection in result.stderr, result
        return
    assert result.returncode == 0, result
    return json.loads(result.stdout)


def git(ctx, repo, *args):
    result = command(ctx, repo, ["git", *args])
    assert result.returncode == 0, result
    return result.stdout.strip()


def commit(ctx, repo, message):
    git(ctx, repo, "add", ".")
    git(ctx, repo, "-c", "user.name=Wiki Fixture", "-c", "user.email=fixture@example.invalid",
        "commit", "--quiet", "-m", message)
    return git(ctx, repo, "rev-parse", "refs/heads/main")


def register(ctx, product):
    home, _, _ = ctx.setup_scope
    repo = ctx.setup_root / product / f"{product.lower()}-application"
    repo.mkdir(parents=True)
    git(ctx, repo, "init", "--quiet", "--initial-branch=main")
    for relative, text in FIXTURE.items():
        path = repo / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text.replace("Dispatch", product), encoding="utf-8")
    previous = commit(ctx, repo, "Add application and documentation")
    with (repo / "README.md").open("a", encoding="utf-8") as stream:
        stream.write("\nDesigned for depot coordinators.\n")
    revision = commit(ctx, repo, "Record the intended audience")
    (repo / "uncommitted.md").write_text("Working tree only.", encoding="utf-8")
    draft = setup(ctx, "sources", "-", data={"paths": [str(repo)]})
    assert len(draft["selection"]) == 1, draft
    candidate = next(iter(draft["selection"]))
    selected = setup(ctx, "select", draft["revision"], "-", data={candidate: [product]})
    ctx.wiki_approval = setup(ctx, "approve", selected["revision"])
    assert ctx.wiki_approval["status"] == "saved", ctx.wiki_approval
    mapping = json.loads((home / "lens-repositories.json").read_bytes())
    product_id = next(key for key, name in mapping["products"].items() if name == product)
    repository_id = next(row["id"] for row in mapping["repositories"] if row["name"] == repo.name)
    return repository_id, product_id, revision, previous


def wiki(ctx):
    return ctx.setup_scope[0] / "wiki"


def verify_pending(ctx, expected, *, approval=False):
    results = (ctx.wiki_approval, setup(ctx, "verify")) if approval else (setup(ctx, "verify"),)
    for result in results:
        pending = result["wiki"]["pending"]
        assert sorted(pending, key=lambda item: (item["repository"], item["product"] or "")) == expected, pending


def pending_for(checkout):
    repository, product, revision, _ = checkout
    return [dict(repository=repository, revision=revision, product=key) for key in (None, product)]


def submit(ctx, sections, *, revision=None, product=False, rejection=None):
    repository, product_id, current, _ = ctx.wiki_first
    review = {"repository": repository, "revision": revision or current, "sections": sections}
    if product:
        review["product"] = product_id
    setup(ctx, "document", "-", data=review, rejection=rejection)


@when("I approve an empty Home Repo from the installed setup command")
def empty_home(ctx):
    draft = setup(ctx, "empty")
    ctx.wiki_approval = setup(ctx, "approve", draft["revision"])


@then("setup verifies the wiki landing page with no reviews pending")
def empty_wiki(ctx):
    assert (wiki(ctx) / "README.md").read_text("utf-8").strip()
    verify_pending(ctx, [], approval=True)


@when('I register a documented checkout for product "{product}"')
def first_registration(ctx, product):
    ctx.wiki_first = register(ctx, product)
    repository, product, _, _ = ctx.wiki_first
    ctx.wiki_repo_page = wiki(ctx) / "repositories" / f"{repository}.md"
    ctx.wiki_product_page = wiki(ctx) / "products" / f"{product}.md"


@then("setup writes the repository and product pages with reviews pending")
def pages_pending(ctx):
    verify_pending(ctx, pending_for(ctx.wiki_first), approval=True)
    ctx.wiki_initial_pages = {path: path.read_bytes()
                              for path in (ctx.wiki_repo_page, ctx.wiki_product_page)}
    repository_page = ctx.wiki_initial_pages[ctx.wiki_repo_page].decode("utf-8")
    for evidence in (ctx.wiki_first[2], "GLOSSARY.md", "docs/adr/001-tracking.md", "tests/test_manifest.py"):
        assert evidence in repository_page, repository_page
    for section in (*TECHNICAL_REVIEW.values(), *PRODUCT_REVIEW.values()):
        assert all(section["text"].encode("utf-8") not in page for page in ctx.wiki_initial_pages.values())


@when("I submit a review for an earlier main revision")
def stale_review(ctx):
    submit(ctx, TECHNICAL_REVIEW, revision=ctx.wiki_first[3], rejection="documentation revision changed")


@when("I submit a current review citing a file only in the working tree")
def untracked_citation(ctx):
    sections = {**TECHNICAL_REVIEW, "verification": {"text": "Untracked claims.", "paths": ["uncommitted.md"]}}
    submit(ctx, sections, rejection="Cite regular tracked paths")


@then("the wiki pages and review queue are unchanged")
def same_pages_and_queue(ctx):
    for path, original in ctx.wiki_initial_pages.items():
        assert path.read_bytes() == original, path
    verify_pending(ctx, pending_for(ctx.wiki_first))


@when("I submit the current technical and product reviews with tracked citations")
def document(ctx):
    submit(ctx, TECHNICAL_REVIEW)
    verify_pending(ctx, pending_for(ctx.wiki_first)[1:])
    submit(ctx, PRODUCT_REVIEW, product=True)


def reviewed_content(ctx):
    for path, sections in ((ctx.wiki_repo_page, TECHNICAL_REVIEW), (ctx.wiki_product_page, PRODUCT_REVIEW)):
        page = path.read_text("utf-8")
        for section in sections.values():
            assert section["text"] in page, page
            for citation in section["paths"]:
                assert citation in page, page


@then("the verified wiki contains the reviewed technical and product documentation")
def verified_content(ctx):
    verify_pending(ctx, [])
    reviewed_content(ctx)


@when('I add a second documented checkout for product "{product}"')
def second_registration(ctx, product):
    ctx.wiki_second = register(ctx, product)


@then("setup queues only the added checkout and its product for review")
def second_pending(ctx):
    verify_pending(ctx, pending_for(ctx.wiki_second), approval=True)
    repository, product, revision, _ = ctx.wiki_second
    new_repo = (wiki(ctx) / "repositories" / f"{repository}.md").read_text("utf-8")
    new_product = (wiki(ctx) / "products" / f"{product}.md").read_text("utf-8")
    assert revision in new_repo
    for section in (*TECHNICAL_REVIEW.values(), *PRODUCT_REVIEW.values()):
        assert all(section["text"] not in page for page in (new_repo, new_product))


@then("the reviewed documentation remains in its original pages")
def retained_content(ctx):
    reviewed_content(ctx)


@when("I register a Node caller and Python API with Aspire installation deferred")
def register_services(ctx):
    home, _, _ = ctx.setup_scope
    repo = ctx.service_checkout = (ctx.setup_root / "local-services").resolve()
    repo.mkdir()
    git(ctx, repo, "init", "--quiet", "--initial-branch=main")
    (repo / "package.json").write_text('{"scripts":{"start":"node index.js"}}', "utf-8")
    (repo / "index.js").write_text(
        "require('http').createServer(async (_,res) => res.end(await "
        "(await fetch(process.env.services__api__http__0)).text())).listen(Number(process.env.PORT))", "utf-8")
    (repo / "main.py").write_text(
        "import os, http.server as http\n"
        "http.HTTPServer(('127.0.0.1', int(os.environ['PORT'])), http.BaseHTTPRequestHandler).serve_forever()",
        "utf-8")
    commit(ctx, repo, "Add Node and Python entry points")
    draft = setup(ctx, "sources", "-", data={"paths": [str(repo)]})
    candidate, = draft["selection"]
    selected = setup(ctx, "select", draft["revision"], "-", data={candidate: ["Dispatch"]})
    ctx.wiki_approval = setup(ctx, "--skip-aspire", "approve", selected["revision"])
    mapping = json.loads((home / "lens-repositories.json").read_bytes())
    ctx.service_product, = mapping["products"]
    ctx.host_dir = home / "aspire" / "dev"
    ctx.service_page = wiki(ctx) / "products" / f"{ctx.service_product}.md"


@then("setup lists both workloads and public extension queries without installing agent skills")
def check_discovery(ctx):
    assert ctx.wiki_approval["aspire"]["status"] == "deferred"
    data = ctx.wiki_approval["wiki"]["apphosts"]
    assert data["applicable"] and data == setup(ctx, "apphost-candidates")
    assert {q for row in data["lookups"] for q in row["queries"]} == {"javascript", "python"}
    ctx.services = {row["kind"]: row for row in data["services"]}
    assert ctx.services.keys() == {"node", "python"}
    assert not list((ctx.setup_scope[0] / ".agents/skills").glob("aspire*"))
    workflow = setup(ctx, "apphost-candidates", "--product", "Dispatch")["workflow"]
    assert workflow["action"] == "wire" and workflow["skill"] == "aspireify"
    assert workflow["available"] is False and workflow["product"] == ctx.service_product


@when("I make the Aspireify skill available in the Home Repo")
def local_aspireify(ctx):
    # A local fixture exercises dispatch offline. The conversation trial runs the real skill.
    skill = ctx.setup_scope[0] / ".agents/skills/aspireify/SKILL.md"
    guides = skill.parent / "references"
    guides.mkdir(parents=True)
    steps = {"scan-and-propose": "Inspect the service endpoints.", "apphost-wiring": "Apply the agreed graph.",
             "validation": "Confirm service discovery."}
    links = []
    for name, content in steps.items():
        (guides / f"{name}.md").write_text(content, "utf-8")
        links.append(f"[{name}](references/{name}.md)")
    skill.write_text("---\nname: aspireify\n---\n# Aspireify\nFollow " + ", ".join(links), "utf-8")


@then("setup routes the existing application to the local Aspireify skill")
def check_aspireify(ctx):
    workflow = setup(ctx, "apphost-candidates", "--product", ctx.service_product)["workflow"]
    assert workflow["available"] and workflow["action"] == "wire"
    assert workflow["skill"] == "aspireify" and workflow["path"] == ".agents/skills/aspireify/SKILL.md"
    assert not ctx.host_dir.exists()


@when("I propose one Home Repo AppHost with the caller referencing the API")
def propose_host(ctx):
    services = {"api": dict(ctx.services["python"], launch=dict(executable="python", args=["main.py"], portEnv="PORT")),
                "web": dict(ctx.services["node"], launch=dict(executable="node", args=["index.js"], portEnv="PORT"))}
    ctx.host_draft = setup(ctx, "apphost-propose", "-", data=dict(
        name="dev", product=ctx.service_product, services=services, references={"web": ["api"]}))


@then("no AppHost or service reference is published before approval")
def before_host_approval(ctx):
    assert not ctx.host_dir.exists()
    assert "mermaid" not in ctx.service_page.read_text("utf-8")


@when("I approve the exact AppHost proposal")
def approve_host(ctx):
    setup(ctx, "apphost-approve", ctx.host_draft["revision"])


@then("the saved AppHost and product wiki agree on the caller and dependency")
def check_service_graph(ctx):
    setup(ctx, "verify")
    manifest = (ctx.host_dir / "lens-apphost.json").read_text("utf-8")
    assert json.loads(manifest) == ctx.host_draft["proposal"]
    assert json.loads(manifest)["references"] == {"web": ["api"]}
    assert json.dumps(str(ctx.service_checkout))[1:-1] not in manifest
    page = ctx.service_page.read_text("utf-8")
    assert "../../aspire/dev/AppHost.csproj" in page and '["web"] --> s0["api"]' in page
    workflow = setup(ctx, "apphost-candidates", "--product", "Dispatch")["workflow"]
    assert workflow["action"] == "extend" and workflow["managed"] == ["dev"]


@then("the service paths resolve privately without changing the source checkout")
def check_service_bindings(ctx):
    bindings = setup(ctx, "apphost-env", "dev")
    for service in ctx.host_draft["proposal"]["services"].values():
        assert bindings[service["environment"]] == str(ctx.service_checkout)
    assert not git(ctx, ctx.service_checkout, "status", "--porcelain")
