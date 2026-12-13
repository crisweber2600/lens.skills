"""Validate the same local file inventory at packaging time and at run time."""

from pathlib import Path

SKILL = Path(__file__).resolve().parents[1]
MANIFEST = "methods/files.txt"
PSTACK = "methods/pstack/poteto-mode/METHOD.md"
SETUP_SKILL = SKILL.with_name("setup-lens")
SETUP_FILES = ("SKILL.md", "agents/openai.yaml")
REFRESH_SKILL = SKILL.with_name("lens-refresh")
REFRESH_FILES = ("SKILL.md", "agents/openai.yaml")
SETUP_HELPERS = ("scripts/inventory.py", "scripts/setup_lens.py", "scripts/registration.py")
REQUIRED = (
    "scripts/pr_setup.py", "scripts/pr_providers.py", "scripts/pr_review.py",
    "scripts/pr_subscriptions.py", "scripts/pr_worker.py", "scripts/release_evidence.py",
    "SKILL.md", "scripts/bundle.py", "scripts/flow.py", "scripts/lens_hooks.py", "scripts/lens_stop.py",
    "scripts/journey.py", "scripts/continuity.py", "scripts/workflow_settings.py",
    "scripts/tickets.py", "references/tickets.md",
    "scripts/proof.py", "scripts/refresh.py", "scripts/remotes.py", "scripts/wiki.py",
    "scripts/wiki_git.py", "scripts/wiki_evidence.py", "scripts/wiki_documents.py", "scripts/apphosts.py",
    "scripts/polyglot.py", "scripts/aspire_catalog.py", "scripts/aspire_setup.py",
    "references/aspire-integrations.md",
    "references/pr-review.md", "references/proof.md", "references/wiki.md", "references/apphosts.md",
    "references/brainstorm.md", "references/decide.md", "references/build.md", "references/journey.md",
    "methods/bmad/brainstorming/METHOD.md", "methods/bmad/brainstorming/scripts/ideas.py",
    "methods/bmad/brainstorming/scripts/brain.py", "methods/bmad/brainstorming/scripts/frontmatter.py",
    "methods/bmad/brainstorming/assets/brain-methods.csv", "methods/bmad/review/lens-adversarial.md",
    "methods/bmad/document-repositories/METHOD.md", "methods/pocock/writing-for-agents/METHOD.md",
    "methods/pstack/technical-writing/METHOD.md",
    *(f"methods/pocock/{name}/METHOD.md" for name in
      ("grill-with-docs", "grilling", "domain-modeling", "wayfinder", "prototype", "research",
       "setup-matt-pocock-skills", "to-spec", "to-tickets")),
    PSTACK,
    *(f"methods/pstack/{name}/METHOD.md" for name in
      ("architect", "tdd", "create-verification-skill", "maintain-verification-skill", "setup-pstack")),
)


def check_file(skill, name):
    path = skill / name
    if not path.is_file() or path.resolve() != path:
        raise ValueError(f"Missing or linked Lens file: {skill.name}/{name}. Restore the complete {skill.name} folder.")
    return path


def check_install():
    manifest = check_file(SKILL, MANIFEST)
    paths = [MANIFEST, *manifest.read_text("utf-8").splitlines()]
    for name in REQUIRED:
        if name not in paths:
            raise ValueError(f"Missing Lens inventory entry: {name}. Restore the complete lens-flow folder.")
    seen = set()
    for name in paths:
        entry = Path(name)
        if (not entry.parts or entry.anchor or name != entry.as_posix()
                or any(char in name for char in "\\:\x00") or name.casefold() in seen
                or any(part.startswith(".") for part in entry.parts)
                or (entry.name.casefold() == "skill.md" and name != "SKILL.md")):
            raise ValueError(f"Invalid Lens inventory entry: {name}")
        seen.add(name.casefold())
        check_file(SKILL, name)
    return paths


def check_setup_install():
    flow_files = check_install()
    for name in SETUP_HELPERS:
        if name not in flow_files:
            raise ValueError(f"Missing Lens inventory entry: {name}. Restore the complete lens-flow folder.")
    for name in SETUP_FILES:
        check_file(SETUP_SKILL, name)
    return flow_files, SETUP_FILES


def check_package():
    flow, setup = check_setup_install()
    for name in REFRESH_FILES:
        check_file(REFRESH_SKILL, name)
    return {SKILL.name: flow, SETUP_SKILL.name: setup, REFRESH_SKILL.name: REFRESH_FILES}
