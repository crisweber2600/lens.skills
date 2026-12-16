"""Project workflow settings and an approval-bound, create-only setup draft."""

import json
import re
import uuid
from pathlib import PurePosixPath, PureWindowsPath
from urllib.parse import urlsplit

from registration import (DEVIN_GUIDANCE, digest, encode, finish_move, local, move_new, read_map,
                          require, require_harness, stage_map, store, unique_fields)


FILENAME = "lens-workflow.json"
ROLES = {"needs-triage", "needs-info", "ready-for-agent", "ready-for-human", "wontfix"}
EFFORTS = {"none", "minimal", "low", "medium", "high", "xhigh", "max"}
PANELS = {"arena runners", "arena cross-judge pool", "interrogate reviewers"}
MODEL_ROLES = PANELS | {
    "feature", "refactoring", "feature, refactoring", "bug-fix", "perf-issue", "hillclimb",
    "judgment and prose", "strongest judgment", "swarm workers", "thermos reviewers",
    "no-comments reviewer",
}


def fields(data, allowed, name):
    require(isinstance(data, dict) and data.keys() <= allowed, f"Invalid {name} fields.")


def clean(value):
    return isinstance(value, str) and bool(value) and value == value.strip() and value.isprintable()


def relative_path(value):
    if not clean(value) or re.search(r'[\\:<>"|?*]', value):
        return False
    path = PurePosixPath(value)
    return path.as_posix() == value and not path.is_absolute() and bool(path.parts) and not any(
        part.casefold() in {"..", ".git", ".lens"} or part.rstrip(" .") != part
        or PureWindowsPath(part).is_reserved() for part in path.parts
    )


def linear_team(value):
    """Accept TEAM, workspace/TEAM or a team's base URL."""
    match = re.fullmatch(r"(?:(?:https://linear\.app/([\w-]+)/team/|([\w-]+)/))?([A-Za-z][A-Za-z0-9]*)/?",
                         value, re.ASCII)
    require(match, "Use a Linear team key, workspace/TEAM or https://linear.app/workspace/team/TEAM.")
    return match[1] or match[2], match[3].upper()


def destination(kind, value):
    if not clean(value):
        return False
    if kind == "local":
        return relative_path(value)
    if kind == "linear":
        linear_team(value)
        return True
    if "://" in value:
        url = urlsplit(value)
        if (url.scheme != "https" or not url.hostname or url.username is not None
                or url.query or url.fragment or not url.path.strip("/") or re.search(r"[\\\s%?#]", value)
                or any(part in {".", "..", ""} for part in url.path.rstrip("/").split("/")[1:])):
            return False
        if kind in {"github", "gitlab"}:
            value = url.path.strip("/")
        else:
            return True
    if kind in {"github", "gitlab"}:
        segments = value.split("/")
        return len(segments) >= 2 and (kind == "gitlab" or len(segments) == 2) and all(
            re.fullmatch(r"[\w.-]+", part, re.ASCII) and part not in {".", ".."} for part in segments
        )
    return not value.startswith("/") and not PureWindowsPath(value).drive and not any(
        char in value for char in "@?#\\"
    )


def validate_pstack(data):
    fields(data, {"models", "effort"}, "PStack")
    require(data.get("effort", "session") in EFFORTS | {"session"}, "Invalid PStack default effort.")
    models = data.get("models", {})
    fields(models, MODEL_ROLES, "PStack model role")
    require("feature, refactoring" not in models or not models.keys() & {"feature", "refactoring"},
            "Use either the combined or separate feature and refactoring roles.")
    for role, choice in models.items():
        options = choice if role in PANELS else [choice]
        require(isinstance(options, list) and options, "PStack panels need an ordered list of models.")
        for option in options:
            match = re.fullmatch(r"[A-Za-z0-9][\w./:-]*(?: @([a-z]+))?", option, re.ASCII) if clean(option) else None
            require(match and (match[1] is None or match[1] in EFFORTS), "Invalid PStack model or effort.")


def validate_scope(data):
    fields(data, {"tracker", "triage", "docs", "pstack"}, "workflow scope")
    if "tracker" in data:
        tracker = data["tracker"]
        fields(tracker, {"kind", "destination", "guidance"}, "tracker")
        kind = tracker.get("kind")
        require(kind in {"local", "github", "gitlab", "linear", "custom"}, "Unknown tracker kind.")
        require(("destination" not in tracker and kind == "local")
                or destination(kind, tracker.get("destination")), "Invalid tracker destination.")
        require("guidance" not in tracker or relative_path(tracker["guidance"]),
                "Use a project-relative tracker guidance path.")
    triage = data.get("triage", {})
    fields(triage, ROLES, "triage role")
    require(all(clean(value) for value in triage.values()), "Invalid triage label.")
    docs = data.get("docs", {})
    fields(docs, {"context", "decisions"}, "documentation")
    require(all(relative_path(value) for value in docs.values()), "Use project-relative documentation paths.")
    validate_pstack(data.get("pstack", {}))


def validate(settings):
    fields(settings, {"version", "defaults", "products"}, "workflow")
    require(type(settings.get("version")) is int and settings["version"] == 1, "Unsupported workflow version.")
    validate_scope(settings.get("defaults", {}))
    products = settings.get("products", {})
    require(isinstance(products, dict) and all(clean(key) and not re.search(r"[/\\:]", key) for key in products),
            "Use product names or IDs for workflow overrides.")
    require(len({key.casefold() for key in products}) == len(products), "Repeated workflow product.")
    for scope in products.values():
        validate_scope(scope)
    return settings


def product_routes(home, settings):
    overrides = settings.get("products", {})
    if not overrides:
        return None, {}, {}, {}
    fingerprint, registrations = read_map(home / "lens-repositories.json")
    aliases = {}
    for key, label in registrations["products"].items():
        for alias in {key.casefold(), label.casefold()}:
            aliases.setdefault(alias, set()).add(key)
    scopes = {}
    identities = {}
    for key, scope in overrides.items():
        product = registered_product(aliases, key)
        require(product not in scopes, "Multiple workflow overrides identify the same product.")
        scopes[product] = scope
        identities[key] = [product, registrations["products"][product]]
    return fingerprint, aliases, scopes, identities


def registered_product(aliases, key):
    matches = aliases.get(key.casefold(), set())
    require(matches, f"Unknown workflow product {key!r}. Register it before configuring its workflow.")
    require(len(matches) == 1, f"Ambiguous workflow product {key!r}. Use an unambiguous registered name or ID.")
    return next(iter(matches))


def read_settings(home, product=None):
    path = local(home / FILENAME)
    if not path.exists():
        return None, {}
    try:
        settings = validate(json.loads(path.read_bytes(), object_pairs_hook=unique_fields))
        _, aliases, scopes, _ = product_routes(home, settings)
        scoped = scopes.get(registered_product(aliases, product), {}) if product and scopes else {}
        return settings, scoped
    except (ValueError, TypeError) as error:
        raise ValueError(f"Invalid {FILENAME}. Preserve it and resolve the issue. {error}") from None


def for_delivery(home, product):
    """Return the effective settings for the reviewed product or standalone project."""
    home = home.resolve()
    settings, scoped = read_settings(home, product)
    settings = settings or {}
    defaults = settings.get("defaults", {})
    pstack = defaults.get("pstack", {}) | scoped.get("pstack", {})
    models = {}
    for scope in (defaults, scoped):
        choices = scope.get("pstack", {}).get("models", {}).copy()
        if "feature, refactoring" in choices:
            models["feature"] = models["refactoring"] = choices.pop("feature, refactoring")
        models.update(choices)
    if models:
        pstack["models"] = models
    return {
        "tracker": scoped.get("tracker", defaults.get("tracker", {"kind": "local"})),
        "triage": defaults.get("triage", {}) | scoped.get("triage", {}),
        "docs": defaults.get("docs", {}) | scoped.get("docs", {}),
        "pstack": pstack,
    }


def revision(draft):
    material = [draft["context"], draft["nonce"], draft["settings"], draft["map"]]
    if "products" in draft:
        material.append(draft["products"])
    if "harness" in draft:
        material.append(draft["harness"])
    return digest(encode(material))


def check_approved_map(home, draft):
    if draft["map"] is not None:
        require(read_map(home / "lens-repositories.json")[0] == draft["map"],
                "Stale workflow approval. The registration map changed. Review a fresh proposal.")


def check_saved_products(home, draft):
    if "products" not in draft:
        check_approved_map(home, draft)
        return
    _, _, _, identities = product_routes(home, draft["settings"])
    require(identities == draft["products"],
            "Saved workflow product identity changed. Review the affected overrides.")


def setup_workflow(manager, action, settings=None, approved=None, *, harness="codex"):
    """Run within the setup writer lock. Existing shared settings are read-only."""
    state = manager.folder / "workflow.json"
    target = manager.home / FILENAME
    draft = None
    if local(state).exists():
        draft = json.loads(state.read_bytes(), object_pairs_hook=unique_fields)
        require(draft["context"] == manager.context and draft["revision"] == revision(draft),
                "Stale workflow context. Review the current project settings.")
        validate(draft["settings"])
        if action in ("workflow-approve", "workflow-resume", "workflow-verify"):
            require_harness(draft, harness)

    if action == "workflow-approve":
        require(draft and approved == draft["revision"] and draft["status"] == "pending",
                "Stale workflow approval. Show the current proposal.")
        check_approved_map(manager.home, draft)
        require(read_settings(manager.home)[0] is None, f"{FILENAME} already exists. Preserve the current file.")
        draft["status"] = "saving"
        store(state, draft)

    if draft and draft["status"] == "saving":
        expected = digest(encode(draft["settings"]))
        stage = manager.folder / (draft["revision"] + ".workflow-part")
        if action in {"workflow-approve", "workflow-resume"}:
            check_approved_map(manager.home, draft)
            finish_move(stage, target, expected)
            if read_settings(manager.home)[0] is None:
                require(not draft.get("publishing") or local(stage).is_file(),
                        "The approved workflow file disappeared. Preserve the current project state.")
                stage_map(stage, draft["settings"])
                draft["publishing"] = True
                store(state, draft)
                check_approved_map(manager.home, draft)
                move_new(stage, target)
            require(local(target).is_file() and digest(target.read_bytes()) == expected,
                    f"{FILENAME} differs from the approved proposal. Preserve the current file.")
            draft["status"] = "saved"
            store(state, draft)
        else:
            require(action == "workflow-show", "Resume the interrupted workflow save first.")
            result = {"status": "saving", "file": FILENAME, "revision": draft["revision"],
                      "settings": draft["settings"]}
            if draft.get("harness") == "devin":
                result.update(harness="devin", message="Continue with --harness devin workflow-resume.")
            return result

    current, _ = read_settings(manager.home)
    if action == "workflow-propose":
        validate(settings)
        map_fingerprint, _, _, identities = product_routes(manager.home, settings)
        if current is not None:
            require(settings == current, f"{FILENAME} already exists. Preserve the current file.")
        elif (not draft or draft["status"] != "pending" or draft["settings"] != settings
              or draft["map"] != map_fingerprint or "products" not in draft
              or draft.get("harness", "codex") != harness):
            draft = {"context": manager.context, "nonce": uuid.uuid4().hex,
                     "settings": settings, "status": "pending", "map": map_fingerprint,
                     "products": identities}
            if harness == "devin":
                draft["harness"] = harness
            draft["revision"] = revision(draft)
            store(state, draft)

    if action == "workflow-verify":
        require(current is not None, f"No saved {FILENAME}.")
        if draft and draft["status"] == "saved":
            check_saved_products(manager.home, draft)
            require(current == draft["settings"], "Saved workflow differs from the approved proposal.")
    if action == "workflow-resume":
        require(draft and draft["status"] == "saved", "There is no approved workflow save to resume.")
        check_saved_products(manager.home, draft)
        require(current == draft["settings"], "Saved workflow differs from the approved proposal.")

    if current is not None:
        return {"status": "configured", "file": FILENAME, "settings": current}
    if draft:
        status = "changed" if draft["status"] == "saved" else draft["status"]
        if status == "pending" and draft["map"] is not None:
            if read_map(manager.home / "lens-repositories.json")[0] != draft["map"]:
                status = "changed"
        result = {"status": status, "file": FILENAME, "revision": draft["revision"], "settings": draft["settings"]}
        if status == "pending" and draft.get("harness") == "devin":
            result.update(harness="devin", message=DEVIN_GUIDANCE)
        return result
    return {"status": "unconfigured", "file": FILENAME}
