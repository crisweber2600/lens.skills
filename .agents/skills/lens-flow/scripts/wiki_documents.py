"""Keep the harness's cited reading separate from automatic discovery and release claims."""

import re

from registration import require
from wiki_git import filename_suffix


TECHNICAL = {
    "purpose": "What this repository does",
    "architecture": "Entry points and data flow",
    "verification": "How to check the result",
}
PRODUCT = {
    "usage": "Role in this product",
    "domain": "Domain language and boundaries",
    "decisions": "Decisions and open questions",
}


def catalog(paths):
    """Classify validated Git paths without copying source text or claiming it was tested."""
    groups = {
        "Glossaries and decisions": [],
        "API and data contracts": [],
        "Tests, scenarios and continuous integration": [],
        "Other documentation": [],
    }
    for path in paths:
        components = path.casefold().split("/")
        name = components[-1]
        parts = set(components[:-1])
        suffix = filename_suffix(name)
        if (name in {"glossary.md", "glossary-map.md", "context.md", "context-map.md"}
                or parts & {"adr", "adrs", "decisions"} or name.startswith("adr-")):
            group = "Glossaries and decisions"
        elif (suffix in {".proto", ".graphql", ".gql", ".sql", ".prisma"} or
              name.startswith(("swagger.", "openapi.", "asyncapi.")) or parts & {"migrations", "contracts"}):
            group = "API and data contracts"
        elif (parts & {"test", "tests", "spec", "specs", "__tests__", "e2e"} or
              name.endswith((".feature", "tests.cs", "test.java", "_test.go", "_test.py")) or
              name.startswith("test_") or ".spec." in name or ".test." in name or
              path.startswith(".github/workflows/") or name == ".gitlab-ci.yml"):
            group = "Tests, scenarios and continuous integration"
        elif ("docs" in parts and suffix in {".md", ".mdx", ".rst", ".adoc"}
              and not name.startswith(("readme.", "architecture."))):
            group = "Other documentation"
        else:
            continue
        groups[group].append(path)
    return groups


def source_file(repository, product, revision):
    prefix = f"product-{product}" if product else "technical"
    return f"wiki/sources/{repository}/{prefix}-{revision}.json"


def validate(record, repositories, checkouts):
    require(isinstance(record, dict) and record.keys() - {"product"} == {"repository", "revision", "sections"},
            "Provide a repository, optional product, revision and cited sections.")
    repo, product = record["repository"], record.get("product")
    require(isinstance(repo, str) and repo in repositories and repo in checkouts,
            "Choose a registered repository with a readable local working trunk.")
    require(product is None or product in repositories[repo]["products"],
            "The product must own this repository.")
    checkout = checkouts[repo]
    require(record["revision"] == checkout.revision, "The documentation revision changed. Inspect the current working trunk.")
    sections = record["sections"]
    headings = PRODUCT if product else TECHNICAL
    require(isinstance(sections, dict) and sections.keys() == headings.keys(),
            "Supply the documentation sections " + ", ".join(headings))
    for section in sections.values():
        require(isinstance(section, dict) and section.keys() == {"text", "paths"},
                "Each section needs reviewed text and source paths.")
        text, paths = section["text"], section["paths"]
        require(isinstance(text, str) and text.isprintable() and text.strip() and len(text) <= 4096
                and not re.search(r"(?i)(?:\b[a-z]:[\\/]|\\\\|(?:^|\s)/(?:home|users|var|tmp)/|\.lens[/\\]|"
                                  r"://[^/\s]+@|-----BEGIN .*PRIVATE KEY)", text),
                "Use a single shareable paragraph without private paths, session references or credentials.")
        require(isinstance(paths, list) and 1 <= len(paths) <= 30
                and all(isinstance(path, str) and path in checkout.paths for path in paths)
                and len(set(paths)) == len(paths), "Cite regular tracked paths at the reviewed revision.")
    return source_file(repo, product, checkout.revision)


def collect(home, repositories, checkouts, selected, read, parse, warn):
    records, pending = {}, []
    for repo, item in sorted(repositories.items()):
        checkout = checkouts.get(repo)
        revision = checkout.revision if checkout else None
        for product in [None, *sorted(set(item["products"]) & set(selected))]:
            if revision:
                relative = source_file(repo, product, revision)
                try:
                    raw = read(home / relative)
                    if raw is not None:
                        record = parse(raw)
                        require(validate(record, repositories, checkouts) == relative,
                                "Documentation belongs to another context.")
                        records[repo, product] = record
                        continue
                except (OSError, ValueError, TypeError, KeyError, RuntimeError):
                    warn(f"Preserved invalid {relative}. Review its scope, citations and content.")
            pending.append(dict(repository=repo, product=product, revision=revision))
    return records, pending


def render(lines, record, product, plain, code):
    if not record:
        lines.extend(("", "Source review pending for this revision."))
        return
    level = "###" if product else "##"
    if product:
        lines.extend(("", f"Source review at {code(record['revision'])}."))
    for name, heading in (PRODUCT if product else TECHNICAL).items():
        section = record["sections"][name]
        sources = ", ".join(code(path) for path in section["paths"])
        lines.extend(("", f"{level} {heading}", "", plain(section["text"]), "", f"Sources · {sources}"))
