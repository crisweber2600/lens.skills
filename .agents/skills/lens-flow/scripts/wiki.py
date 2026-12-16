"""Refresh the Home Repo's shared wiki from registered checkouts and reviewed evidence."""

import json
import os
import re
import subprocess
import tempfile
from collections import Counter
from pathlib import Path

import apphosts
from inventory import DEFAULT_TRUNK, LocalGit, _folder
from polyglot import runtime
from registration import digest, encode, local, read_map, require, unique_fields
import wiki_documents as documentation
from wiki_evidence import KEY, evidence, resolve_release, string, valid_event
from wiki_git import Checkout, discover_checkout, source_groups


SEAL = re.compile(rb"<!-- lens-wiki-sha256: ([a-f0-9]{64}) -->\n\Z")


def _plain(value):
    text = " ".join(value.split())
    return re.sub(r"([\\`*_{}\[\]<>#|&!~])", r"\\\1", text)


def _code(value):
    ticks = "`" * (max((len(run) for run in re.findall(r"`+", value)), default=0) + 1)
    return f"{ticks} {value} {ticks}"


def _markdown(*lines):
    body = ("\n".join(lines).rstrip() + "\n").encode("utf-8")
    return body + f"\n<!-- lens-wiki-sha256: {digest(body)} -->\n".encode("ascii")


def _wiki_markdown(raw):
    raw = raw.replace(b"\r\n", b"\n")
    match = SEAL.search(raw)
    return bool(match and digest(raw[:match.start() - 1]) == match[1].decode("ascii"))


def _read(path):
    safe = local(path)
    if not safe.exists():
        return None
    if not safe.is_file():
        raise ValueError("Expected a local wiki file.")
    limit = 16 * 1024 * 1024
    with safe.open("rb") as stream:
        # Avoid allocating the full limit for every small binding and wiki page.
        size = min(os.fstat(stream.fileno()).st_size, limit)
        raw = stream.read(size + 1)
        if len(raw) > size:  # The file grew. Keep the same one-byte overrun check.
            raw += stream.read(limit - size)
    if len(raw) > limit:
        raise ValueError("Wiki file exceeds the supported size.")
    return raw


def _json(raw):
    return json.loads(raw, object_pairs_hook=unique_fields)


def _checkpoint_data(raw, field):
    if raw is None:
        return []
    document = _json(raw)
    data = document[field]
    if not isinstance(data, list) or document["version"] != 1 or document["sha256"] != digest(encode(data)):
        raise ValueError("The wiki checkpoint was edited.")
    return data


def _read_ledger(raw):
    ledger = {}
    for event in _checkpoint_data(raw, "events"):
        key = tuple(event[field] for field in ("product", "repository", "feature"))
        if (
            not all(isinstance(part, str) and KEY.fullmatch(part) for part in key)
            or key in ledger or not valid_event(event)
            or event.get("confirmed") is not True or event.get("environment") != "production"
        ):
            raise ValueError("The wiki release history is invalid.")
        ledger[key] = {field: value for field, value in event.items()
                       if field not in {"product", "repository", "feature"}}
    return ledger


def _checkpoint_bytes(field, rows):
    return encode({"version": 1, "sha256": digest(encode(rows)), field: rows})


def _ledger_bytes(ledger):
    data = [
        {"product": product, "repository": repository, "feature": feature, **row}
        for (product, repository, feature), row in sorted(ledger.items())
    ]
    return _checkpoint_bytes("events", data)


def _read_intent(raw):
    result = {}
    for row in _checkpoint_data(raw, "rules"):
        scope = tuple(row[field] for field in ("product", "repository", "feature"))
        if not all(isinstance(part, str) and KEY.fullmatch(part) for part in scope):
            raise ValueError("The approved intent scope is invalid.")
        if not all(string(row.get(field)) for field in ("intent", "source")):
            raise ValueError("The approved intent is invalid.")
        result.setdefault(scope, []).append({"intent": row["intent"], "source": row["source"]})
    return result


def _intent_bytes(checkpoint):
    return _checkpoint_bytes("rules", [
        {"product": product, "repository": repository, "feature": feature, **row}
        for (product, repository, feature), rules in sorted(checkpoint.items())
        for row in sorted(rules, key=lambda rule: (rule["intent"], rule["source"]))
    ])


def _retain_intent(data, key, members, features, intent):
    previous = [scope for scope in intent if scope[0] == key and scope[1] in members]
    supplied = data.get("rules")
    source_readable = isinstance(supplied, list) and all(isinstance(row, dict) for row in supplied)
    if source_readable:
        for row in supplied:
            if row.get("product") != key or row.get("approved") is not True:
                continue
            feature, repo = row.get("feature"), row.get("repository")
            if not (isinstance(repo, str) and repo in members and isinstance(feature, str)
                    and KEY.fullmatch(feature) and string(row.get("intent")) and string(row.get("source"))):
                source_readable = False
                break
    if source_readable:
        for scope in previous:
            del intent[scope]
        for (repo, feature), rows in features.items():
            if rows.get("rules"):
                intent[key, repo, feature] = rows["rules"]
        return
    for scope in previous:
        _, repo, feature = scope
        rows = features.setdefault((repo, feature), {})
        rows["rules"] = intent[scope]
        rows["uncertain_intent"] = True


def _write(home, relative, payload, changed, warn, *, ledger=False, before=None):
    path = home / relative
    try:
        parent = home
        for part in Path(relative).parts[:-1]:
            parent = local(parent / part)
            parent.mkdir(exist_ok=True)
        current = _read(path)
        if current is not None and current.replace(b"\r\n", b"\n") == payload:
            return
        if (ledger and current != before) or (not ledger and current is not None and not _wiki_markdown(current)):
            raise ValueError("A manual edit or concurrent write was detected.")
        handle, temporary = tempfile.mkstemp(prefix=".lens-wiki-", dir=parent)
        try:
            with os.fdopen(handle, "wb") as stream:
                stream.write(payload)
                stream.flush()
                os.fsync(stream.fileno())
            if current is None:
                os.link(temporary, path)
            else:
                if _read(path) != current:
                    raise ValueError("The wiki file changed during refresh.")
                os.replace(temporary, path)
        finally:
            Path(temporary).unlink(missing_ok=True)
    except (OSError, ValueError, RuntimeError):
        warn(f"Preserved {relative}. Check for manual edits, linked paths or conflicting changes.")
    else:
        changed.append(relative)


def _bindings(home, warn):
    actor = digest(encode([str(Path.home().resolve()), getattr(os, "getuid", lambda: None)()]))
    try:
        shared = local(local(home / ".lens") / ".setup")
        raw = _read(shared / (actor + ".json"))
        values = _json(raw) if raw is not None else {}
        if not isinstance(values, dict):
            raise ValueError
    except (OSError, ValueError, RuntimeError):
        warn("Local repository bindings are unreadable. Reopen setup to review them.")
        return {}
    bindings = {}
    for repository, item in values.items():
        if isinstance(item, dict) and isinstance(item.get("id"), str) and "path" in item:
            bindings.setdefault(item["id"], []).append((item["path"], repository))
    return bindings


def _bound_path(identifier, bindings):
    matches = bindings.get(identifier, [])
    if len(matches) != 1:
        raise ValueError("Expected one local checkout binding.")
    path, identity = matches[0]
    return discover_checkout(path, identity)


def _name_suffixes(repositories):
    """Disambiguate within this view, even if only one of the namesakes is unavailable."""
    if len(repositories) < 2:
        return {}
    labels = {key: " ".join(repo["name"].split()).casefold() for key, repo in repositories.items()}
    counts = Counter(labels.values())
    return {key: f" (ID {key})" for key, label in labels.items() if counts[label] > 1 and KEY.fullmatch(key)}


def _checkouts(repositories, bindings, warn):
    checkouts = {}
    suffixes = None
    for identifier, repo in repositories.items():
        try:
            checkouts[identifier] = Checkout(_bound_path(identifier, bindings), repo.get("trunk", DEFAULT_TRUNK))
        except (OSError, ValueError, RuntimeError, subprocess.TimeoutExpired):
            if suffixes is None:
                suffixes = _name_suffixes(repositories)
            warn(f"Repository {_plain(repo['name'])} has no verified readable local "
                 f"{_plain(repo.get('trunk', DEFAULT_TRUNK))}. Check its binding and configured branch."
                 f"{suffixes.get(identifier, '')}")
    return checkouts


def _source_paths(lines, heading, paths):
    if paths:
        lines.extend(("", f"## {heading}", ""))
        lines.extend(f"- {_code(path)}" for path in sorted(paths)[:40])
        if len(paths) > 40:
            lines.append(f"- {len(paths) - 40} additional paths are in the Git tree.")


def _repository_page(repo, checkout, review, discovery, groups):
    directories, extensions, entrypoints, architecture, migrations = groups
    lines = [
        f"# {_plain(repo['name'])}", "",
        f"Local {_plain(checkout.trunk)} at {_code(checkout.revision)} contains {len(checkout.paths)} discoverable tracked files.", "",
        "Source paths below are relative to this repository at that revision. Open them in the checkout or "
        "inspect them with `git show <revision>:<path>`.", "",
    ]
    documentation.render(lines, review, False, _plain, _code)
    lines.extend(("", "## Source layout", ""))
    lines.extend(f"- {_code(path)} · {count} files" for path, count in directories.most_common(30))
    if extensions:
        lines.extend(("", "## File types", ""))
        lines.extend(f"- {_code(ext)} · {count} files" for ext, count in extensions.most_common(20))
    _source_paths(lines, "Potential entry points", entrypoints)
    _source_paths(lines, "Architecture documents and build manifests", architecture)
    for heading, paths in documentation.catalog(checkout.paths).items():
        _source_paths(lines, heading, paths)
    for kind, heading in (("services", "Service project candidates"), ("existing", "Existing Aspire AppHosts")):
        _source_paths(lines, heading, [item["path"] for item in discovery[kind] if item["repository"] == repo["id"]])
    _source_paths(lines, "Instructions and skills to review for sharing", migrations)
    lines.extend(("", "## Work in progress", ""))
    lines.extend(f"- {_code(ref)} at {_code(revision)} is outside local {_plain(checkout.trunk)}."
                 for ref, revision in checkout.branches[:40])
    if not checkout.branches:
        lines.append("No unmerged local branches or cached remote branches were found.")
    elif len(checkout.branches) > 40:
        lines.append(f"{len(checkout.branches) - 40} additional unmerged refs were found.")
    return _markdown(*lines)


def _notes(lines, title, rows, field, qualifier=None):
    if rows:
        lines.extend(("", f"#### {title}", ""))
        for row in sorted(rows, key=lambda item: (item[field], item["source"])):
            prefix = f"{_plain(row[qualifier]).capitalize()} · " if qualifier else ""
            lines.append(f"- {prefix}{_plain(row[field])} · Evidence {_plain(row['source'])}")


def _verified(checkout, rows):
    if not checkout:
        return {}
    verified = {}
    for row in rows:
        revision = row["revision"]
        if checkout.contains(revision) and checkout.has_paths(revision, row.get("paths", [])):
            verified.setdefault(revision, []).append(row)
    return verified


def _feature(lines, key, rows, checkout, ledger, finding):
    _, _, name = key
    lines.extend(("", f"### {name}"))
    verified = _verified(checkout, rows.get("verification", []))
    current = verified.get(checkout.revision, []) if checkout else []
    if current:
        lines.extend(("", f"**Implemented** on local {_plain(checkout.trunk)} at {_code(checkout.revision)}.", ""))
        for row in sorted(current, key=lambda item: (item["behavior"], item["source"])):
            paths = ", ".join(_code(path) for path in row.get("paths", []))
            evidence_link = f" · Sources {paths}" if paths else ""
            lines.append(f"- {_plain(row['behavior'])} · Evidence {_plain(row['source'])}{evidence_link}")
    else:
        lines.extend(("", "**Current implementation unknown.**"))
        if rows.get("verification"):
            finding("discrepancy", f"{name} lacks matching verified behavior at the configured working trunk. Recheck its revision and source paths.")

    previous = ledger.get(key)
    latest, uncertain = resolve_release(
        checkout, verified, rows.get("deployments", []), previous, rows.get("invalid_deployment", False)
    )
    if latest:
        ledger[key] = latest
        revision = _code(latest["revision"])
        if latest["action"] == "release":
            lines.extend(("", f"**Live** at last confirmed production revision {revision}."))
        else:
            lines.extend(("", f"**Rolled back** from production revision {revision}."))
            if restored := latest.get("restored_revision"):
                lines.append(f"Production restored {_code(restored)}.")
                if restored in verified:
                    lines.append("The restored revision also has verified behavior for this feature.")
        lines.append(f"Deployment evidence {_plain(latest['source'])}.")
        if current and latest["revision"] != checkout.revision and latest.get("restored_revision") != checkout.revision:
            lines.append(f"The verified {_plain(checkout.trunk)} revision {_code(checkout.revision)} has no current production confirmation.")
    elif current and not uncertain:
        lines.extend(("", "**Awaiting release.** No confirmed production release recorded."))
    else:
        lines.extend(("", "**Production status unknown.**"))
    if uncertain:
        message = f"{name} has missing, stale or conflicting production evidence. Reconcile the confirmed production history."
        lines.extend(("", _plain(message)))
        finding("discrepancy", message)

    _notes(lines, "Approved intent", rows.get("rules"), "intent")
    if rows.get("uncertain_intent"):
        message = f"{name} is showing the last approved intent. Review the missing or unreadable rules evidence."
        lines.extend(("", _plain(message)))
        finding("discrepancy", message)
    _notes(lines, "Observed product usage", rows.get("usage"), "description")
    _notes(lines, "Plans", rows.get("plans"), "description")
    prs = rows.get("pull_requests", [])
    _notes(lines, "Open pull requests", [row for row in prs if row["state"] in {"open", "draft"}],
           "description", "state")
    _notes(lines, "Pull request history", [row for row in prs if row["state"] in {"closed", "merged"}],
           "description", "state")
    for row in sorted(rows.get("discrepancies", []), key=lambda item: (item["description"], item["source"])):
        if checkout and row["revision"] == checkout.revision:
            message = f"{row['description']} Evidence {row['source']}. Next step {row['recommendation']}"
            lines.extend(("", f"**Discrepancy** · {_plain(message)}"))
            finding("discrepancy", message)


def _service_map(home, product, members, discovery, lines, finding, warn):
    services = {(row["repository"], row["path"]): runtime(row) for row in discovery["services"]
                if row["repository"] in members}
    existing = [row for row in discovery["existing"] if row["repository"] in members]
    try:
        hosts = apphosts.managed(home, product)
    except (OSError, ValueError, TypeError, KeyError, RuntimeError):
        warn("Cannot validate the Home Repo AppHost configuration. Preserve it and review the files in aspire/.")
        hosts = []
    if not (existing or hosts or services):
        return
    lines.extend(("", "## Service discovery", ""))
    for item in existing:
        name, path = members[item["repository"]]["name"], item["path"]
        lines.append(f"- Existing source AppHost · {_plain(name)} · {_code(path)}")
        finding("migration", f"Review {name} path {path} for Home Repo orchestration. Keep the existing host intact.")
    configured = set()
    for host in hosts:
        name = host["name"]
        lines.extend(("", f"### [Home Repo AppHost · {name}](../../aspire/{name}/AppHost.csproj)", "",
                      "Configured references describe the intended wiring. Verify runtime resolution separately.", ""))
        for resource, service in sorted(host["services"].items()):
            repo, path = service["repository"], service["path"]
            configured.add((repo, path))
            status = ""
            if (repo, path) not in services:
                status = " · Project unavailable on the local working trunk"
                finding("discrepancy", f"Recheck Aspire resource {resource} in {name} against {path}.")
            lines.append(f"- {_code(resource)} · {runtime(service)} · {_plain(members[repo]['name'])} · {_code(path)}{status}")
        edges = [(a, b) for a, refs in sorted(host["references"].items()) for b in sorted(refs)]
        if edges:
            nodes = {n: f"s{i}" for i, n in enumerate(sorted(host["services"]))}
            lines.extend(("", "References point from the caller to its dependency.", "", "```mermaid", "flowchart LR"))
            lines.extend(f'    {nodes[a]}["{a}"] --> {nodes[b]}["{b}"]' for a, b in edges)
            lines.append("```")
    remaining = services.keys() - configured
    if remaining:
        lines.extend(("", "### Service projects to review", ""))
        lines.extend(f"- {services[repo, path]} · {_plain(members[repo]['name'])} · {_code(path)}"
                     for repo, path in sorted(remaining))


def _scope(registration, product):
    products = registration["products"]
    repositories = {item["id"]: item for item in registration["repositories"]}
    if not all(KEY.fullmatch(key) for key in (*products, *repositories)):
        raise ValueError("The Home Repo map contains unsafe identifiers.")
    if product is None:
        selected = sorted(products)
    elif product in products:
        selected = [product]
    else:
        selected = [key for key, name in products.items() if name.casefold() == product.casefold()]
        if not selected:
            raise ValueError("No registered product matches that selection.")
    if product is not None:
        repositories = {key: value for key, value in repositories.items() if selected[0] in value["products"]}
    return products, repositories, selected


def check_bindings(home, product=None):
    """Check local identity and trunk only. Never open a wiki or create a setup session."""
    home = _folder(home)
    fingerprint, registration = read_map(home / "lens-repositories.json")
    require(fingerprint is not None, "Run Setup Lens in this Home Repo first.")
    require(product is None or product.strip(), "Choose a registered product.")
    _, repositories, _ = _scope(registration, product)
    warnings, available, unavailable = [], [], []
    bindings = _bindings(home, warnings.append) if repositories else {}
    for identifier, repo in repositories.items():
        try:
            git = LocalGit(_bound_path(identifier, bindings))
            git.trunk_revision(repo.get("trunk", DEFAULT_TRUNK))
        except (OSError, ValueError, RuntimeError, subprocess.TimeoutExpired):
            unavailable.append(identifier)
            warnings.append(f"Repository {identifier} unavailable. Check the local binding and working trunk.")
        else:
            available.append(identifier)
    return {"checked": len(repositories), "available": available, "unavailable": unavailable, "warnings": warnings}


def refresh(home: Path, *, product: str | None = None, documents=None) -> dict:
    """Refresh the shared wiki once. Callers serialize refresh writers for a Home Repo."""
    home = _folder(home)
    _, registration = read_map(home / "lens-repositories.json")
    products, repositories, selected = _scope(registration, product)

    changed, findings, warnings = [], [], []
    warned = set()

    def warn(message):
        if message not in warned:
            warned.add(message)
            warnings.append(message)

    wiki = local(home / "wiki")
    try:
        prior = _read(wiki / "releases.json")
        ledger = _read_ledger(prior)
    except (OSError, ValueError, RuntimeError, KeyError, TypeError):
        raise ValueError("Cannot read the wiki release history. Preserve it and resolve the conflict.") from None
    try:
        prior_intent = _read(wiki / "approved-intent.json")
        intent = _read_intent(prior_intent)
    except (OSError, ValueError, RuntimeError, KeyError, TypeError):
        raise ValueError("Cannot read the wiki approved intent. Preserve it and resolve the conflict.") from None
    try:
        raw = _read(home / "lens-evidence.json")
        input_data = _json(raw) if raw is not None else {"version": 1}
        if not isinstance(input_data, dict) or input_data.get("version") != 1:
            raise ValueError
        if raw is None and any(key in selected and repo in repositories for key, repo, _ in (*ledger, *intent)):
            warn("Reviewed evidence is missing. Restore lens-evidence.json and reconcile its records.")
    except (OSError, ValueError, RuntimeError):
        warn("Reviewed evidence is unreadable. Check lens-evidence.json.")
        input_data = {"deployments": None}

    checkouts = _checkouts(repositories, _bindings(home, warn) if repositories else {}, warn)
    missing = len(checkouts) < len(repositories)
    if documents is not None:
        require(isinstance(documents, list) and documents, "Provide one or more source reviews.")
        drafts = {}
        for record in documents:
            relative = documentation.validate(record, repositories, checkouts)
            require(relative not in drafts, "Only submit one review for each scope.")
            payload = encode(record)
            previous = _read(home / relative)
            require(previous is None or _json(previous) == record,
                    f"Preserved existing {relative}. Review corrections in the source file.")
            drafts[relative] = payload if previous is None else None
        for relative, payload in drafts.items():
            if payload is not None:
                _write(home, relative, payload, changed, warn, ledger=True)
                require(relative in changed, f"Could not save {relative}. Inspect the existing files.")
    reviews, pending = documentation.collect(home, repositories, checkouts, selected, _read, _json, warn)
    discovery = apphosts.discover(checkouts)
    groups = {key: source_groups(checkout.paths) for key, checkout in checkouts.items()}
    product_pages = {}
    for key in selected:
        label = products[key]
        lines = [f"# {_plain(label)}"]
        members = {identifier: repo for identifier, repo in repositories.items() if key in repo["products"]}
        features = evidence(input_data, key, members, warn)
        for p, repo, feature in ledger:
            if p == key and repo in members:
                features.setdefault((repo, feature), {})
        _retain_intent(input_data, key, members, features, intent)
        deployments = input_data.get("deployments", [])
        if not isinstance(deployments, list) or any(
                not isinstance(row, dict) or not isinstance(row.get("product"), str) or not row["product"]
                for row in deployments):
            warn("Invalid deployments evidence.")
            for rows in features.values():
                rows["invalid_deployment"] = True

        seen = set()

        def finding(kind, message):
            message = " ".join(message.split())
            if (kind, message) not in seen:
                seen.add((kind, message))
                findings.append({"product": key, "kind": kind, "message": message})

        if not members:
            lines.extend(("", "No repositories are registered for this product."))
        _service_map(home, key, members, discovery, lines, finding, warn)
        suffixes = _name_suffixes(members) if missing else {}
        for identifier, repo in sorted(members.items()):
            checkout = checkouts.get(identifier)
            suffix = "" if checkout else suffixes.get(identifier, "")
            lines.extend(("", f"## {_plain(repo['name'])}{suffix}", ""))
            if (checkout or _readable_page(wiki, identifier)):
                lines.append(f"[Technical overview](../repositories/{identifier}.md)")
            if not checkout:
                lines.append(f"Local {_plain(repo.get('trunk', DEFAULT_TRUNK))} is unavailable for discovery.")
                finding("discrepancy", f"Check the configured working trunk and binding for {repo['name']}.{suffix}")
            else:
                documentation.render(lines, reviews.get((identifier, key)), True, _plain, _code)
                *_, migrations = groups[identifier]
                for path in migrations:
                    finding("migration", f"Review {repo['name']} path {path} at {checkout.revision} for sharing. Leave it in place until a migration is approved.")
            for (repository, feature), rows in sorted(features.items()):
                if repository == identifier:
                    _feature(lines, (key, identifier, feature), rows, checkout, ledger, finding)
        product_pages[key] = _markdown(*lines)

    new_ledger = _ledger_bytes(ledger)
    if ledger and (prior is None or new_ledger != prior.replace(b"\r\n", b"\n")):
        _write(home, "wiki/releases.json", new_ledger, changed, warn, ledger=True, before=prior)
        if "wiki/releases.json" not in changed:
            return {"changed": changed, "findings": findings, "warnings": warnings}
    new_intent = _intent_bytes(intent)
    if (intent or prior_intent is not None) and (
        prior_intent is None or new_intent != prior_intent.replace(b"\r\n", b"\n")
    ):
        _write(home, "wiki/approved-intent.json", new_intent, changed, warn, ledger=True, before=prior_intent)
        if "wiki/approved-intent.json" not in changed:
            return {"changed": changed, "findings": findings, "warnings": warnings}
    for identifier, checkout in sorted(checkouts.items()):
        page = _repository_page(repositories[identifier], checkout, reviews.get((identifier, None)),
                                discovery, groups[identifier])
        _write(home, f"wiki/repositories/{identifier}.md", page, changed, warn)
    for identifier, page in sorted(product_pages.items()):
        _write(home, f"wiki/products/{identifier}.md", page, changed, warn)
    if product is None:
        lines = ["# Lens Home Repo wiki", "",
                 "Open a product for its rules, services and delivery state. Open a repository for the code paths, "
                 "decisions and checks behind it. Source review and runtime verification are tracked separately.",
                 "", "## Products", ""]
        lines.extend(f"- [{_plain(name)}](products/{key}.md)" for key, name in sorted(products.items()))
        if not products:
            lines.append("No products are registered.")
        lines.extend(("", "## Repositories", ""))
        suffixes = _name_suffixes(repositories) if missing else {}
        for key, repo in sorted(repositories.items()):
            name = _plain(repo["name"])
            if key not in checkouts:
                name += suffixes.get(key, "")
            if key in checkouts or _readable_page(wiki, key):
                detail = "Code and verification" if key in checkouts else f"Local {_plain(repo.get('trunk', DEFAULT_TRUNK))} unavailable"
                lines.append(f"- [{name}](repositories/{key}.md) · {detail}")
            else:
                lines.append(f"- {name} · Local {_plain(repo.get('trunk', DEFAULT_TRUNK))} unavailable")
        if not repositories:
            lines.append("No repositories are registered.")
        _write(home, "wiki/README.md", _markdown(*lines), changed, warn)
    return {"changed": changed, "findings": findings, "warnings": warnings,
            "documentation": pending, "apphosts": discovery}


def _readable_page(wiki, identifier):
    try:
        return bool(_read(local(wiki / "repositories") / f"{identifier}.md"))
    except (OSError, ValueError, RuntimeError):
        return False
