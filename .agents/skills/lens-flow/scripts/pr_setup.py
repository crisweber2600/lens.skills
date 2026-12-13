"""Stage local PR worker settings separately from tracker and branch approvals."""
import json
import re
import uuid
from pathlib import Path
from urllib.parse import quote

from inventory import _remote_evidence
from pr_providers import GUID, Provider, ProviderError
from registration import digest, encode, local, private_dir, require, store, unique_fields
from workflow_settings import relative_path


def read(path):
    return json.loads(local(path).read_bytes(), object_pairs_hook=unique_fields)


def repositories(manager):
    return {r["id"]: r for r in manager.base()[1]["repositories"]}


def options(manager):
    return [{"id": k, "name": r["name"], "trunk": r.get("trunk", "main"),
             "providers": ["github", "ado"], "next": "pr-propose"}
            for k, r in repositories(manager).items()]


def repository(manager, key):
    require(re.fullmatch(r"[0-9a-f]{32,64}", key), "Use the repository ID from pr-options.")
    item = repositories(manager).get(key)
    require(item, "Select a registered repository.")
    return item


def origins(provider, name):
    parts = [quote(p, safe="") for p in name.split("/")]
    if provider == "github":
        return [f"https://github.com/{name}", f"git@github.com:{name}.git",
                f"ssh://git@github.com/{name}.git"]
    org, project, repo = parts
    return [f"https://dev.azure.com/{org}/{project}/_git/{repo}",
            f"https://{org}.visualstudio.com/{project}/_git/{repo}",
            f"git@ssh.dev.azure.com:v3/{org}/{project}/{repo}",
            f"ssh://git@ssh.dev.azure.com/v3/{org}/{project}/{repo}"]


def validate(home, item, profile):
    fields = {"provider", "repository", "reviewer", "checks", "validator", "review",
              "inputs", "mode", "protected", "scenarios", "exclusiveMerger"}
    require(isinstance(profile, dict) and profile.keys() <= fields and
            fields - {"inputs", "protected", "exclusiveMerger"} <= profile.keys(), "Invalid PR profile fields.")
    provider = profile["provider"]
    name = profile["repository"]
    require(provider in ("github", "ado") and isinstance(name, str) and
            len(name.split("/")) == (2 if provider == "github" else 3) and all(
                re.fullmatch(r"[\w.-]+(?: [\w.-]+)*", p, re.ASCII) and p not in (".", "..")
                for p in name.split("/")), "Use owner/name or organization/project/repository.")
    require(item["id"] in {_remote_evidence(url)[0] for url in origins(provider, name)},
            "The selected checkout origin does not match this provider repository.")
    for key in ("checks", "scenarios"):
        values = profile[key]
        require(isinstance(values, list) and 1 <= len(values) <= 100 and all(
            isinstance(v, str) and v.isprintable() and 0 < len(v) <= 160 and v.strip() == v for v in values)
            and len(set(values)) == len(values), "Supply distinct required checks and workflow scenarios.")
    require(isinstance(profile["reviewer"], str) and profile["mode"] in ("observe", "approve") and
            type(profile.get("protected", False)) is bool, "Choose observe or approve and a dedicated reviewer ID.")
    require(profile["mode"] != "approve" or profile.get("protected") is True,
            "Confirm independent required checks, target expiration and restricted merge permissions first.")
    if profile["mode"] == "approve" or "exclusiveMerger" in profile:
        merger = profile.get("exclusiveMerger")
        require(isinstance(merger, str) and re.fullmatch(r"[1-9][0-9]*" if provider == "github" else GUID, merger.lower())
                and merger.lower() != profile["reviewer"].lower(),
                "Identify the sole permitted merger that runs the live verifier for every attempt.")
    worker = {name: digest(Path(__file__).with_name(name).read_bytes()) for name in (
        "pr_worker.py", "pr_providers.py", "pr_review.py", "pr_setup.py",
        "registration.py", "inventory.py", "remotes.py", "workflow_settings.py", "bundle.py")}
    config = dict(profile, trunk=item.get("trunk", "main"), worker=worker)
    try:
        Provider(config, "validation-only")
    except ProviderError as exc:
        raise ValueError(str(exc)) from None
    require(isinstance(profile.get("inputs", []), list), "List the local driver dependencies.")
    scripts = [profile["validator"], profile["review"]]
    files = {}
    for name in scripts + profile.get("inputs", []):
        require(relative_path(name), "Select trusted Home-relative driver files outside private records.")
        path = local(home / name)
        require(path.is_file() and path not in files, "Use distinct local files for the two independent roles.")
        files[path] = digest(path.read_bytes())
    require(all(p.endswith(".py") for p in scripts) and files[home / scripts[0]] != files[home / scripts[1]],
            "Choose separate Python validator and independent review programs.")
    config["files"] = {path.relative_to(home).as_posix(): value for path, value in files.items()}
    return config


def directory(manager, key):
    repository(manager, key)
    # Keep even full-length proof hashes below Windows' common path limit.
    scope = digest(encode([manager.context, key]))[:40]
    return private_dir(private_dir(manager.bindings.parent, "reviews"), scope)


def verify(manager, key, draft):
    require(draft["context"] == manager.context and draft["id"] == key, "Foreign PR approval.")
    body = {k: draft[k] for k in ("context", "id", "config", "nonce")}
    require(draft["revision"] == digest(encode(body)), "Edited PR proposal. Propose again.")
    data = {k: v for k, v in draft["config"].items() if k not in {"files", "trunk", "worker"}}
    require(validate(manager.home, repository(manager, key), data) == draft["config"],
            "Working trunk, worker or trusted driver changed. Review a fresh PR profile.")
    return draft


def current(manager, key):
    file = directory(manager, key) / "approved.json"
    require(local(file).is_file(), "No approved PR profile for this repository.")
    return verify(manager, key, read(file))


def configure(manager, args, profile):
    if args.action == "pr-options":
        return {"repositories": options(manager)}
    key = args.repository
    folder = directory(manager, key)
    pending = folder / "pending.json"
    if args.action == "pr-pause":
        active = local(folder / "approved.json")
        require(read(active)["revision"] == args.revision, "Stale PR profile.")
        active.unlink()
        if local(pending).exists():
            pending.unlink()
        return {"status": "paused", "repository": key}
    if args.action == "pr-propose":
        config = validate(manager.home, repository(manager, key), profile)
        data = dict(context=manager.context, id=key, config=config, nonce=uuid.uuid4().hex)
        data["revision"] = digest(encode(data))
        store(pending, data)
        status = "pending"
    elif args.action == "pr-approve":
        data = verify(manager, key, read(pending))
        require(data["revision"] == args.revision, "Stale PR approval.")
        store(folder / "approved.json", data)
        pending.unlink()
        data = current(manager, key)
        status = "configured"
    else:
        data = current(manager, key)
        status = "configured"
    config = data["config"]
    events = (["pull_request", "push", "check_run"] if config["provider"] == "github" else
              ["git.pullrequest.created", "git.pullrequest.updated", "git.push", "build.complete"])
    return {"status": status, "revision": data["revision"], "config": config, "events": events,
            "endpoint": "/lens/" + key, "requiredStatus": "Lens/PStack",
            "activation": "Review provider policies, configure the authenticated HTTPS webhook and start the worker."}
