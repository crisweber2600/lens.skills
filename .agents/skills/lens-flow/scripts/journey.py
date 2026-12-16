"""Present and approve only the current journey and its decision prerequisites."""

import hashlib
import json
import os
from pathlib import Path
import re
import tempfile
import uuid

from continuity import ancestors, identity, key, progress, stamp
from proof import file_at, relative_components
from registration import local, private_dir, read_map, require, store
import tickets


STAGES = ("approach", "journey", "architecture", "development")
MATERIAL = ("prototype.md", "logic.mmd", "scenarios.feature")


def directory(topic, name):
    require(re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", name), "Use a lowercase journey slug.")
    relative_components(name)
    return local(local(topic / "journeys") / name)


def content(folder, name):
    text = file_at(folder, name).read_text("utf-8").strip()
    require(text, f"Prepare {name} before presenting this stage.")
    return text


def _publish_snapshot(archive, files, hashes):
    """Publish one nonempty directory so readers never see a partially copied revision."""
    with tempfile.TemporaryDirectory(dir=archive.parent) as temporary:
        staged = private_dir(Path(temporary), "contents")
        for name, source in files.items():
            parent = staged
            for part in Path(name).parts[:-1]:
                parent = private_dir(parent, part)
            target = local(staged / name)
            digest = hashlib.sha256()
            with source.open("rb") as original, target.open("xb") as output:
                while block := original.read(1024 * 1024):
                    digest.update(block)
                    output.write(block)
            require(digest.hexdigest() == hashes[name], "Prototype changed while saving. Retry the snapshot.")
        try:
            os.rename(staged, archive)
        except OSError:
            # A concurrent publisher may have won. The caller checks its entire revision.
            if not local(archive).is_dir():
                raise


def snapshot(folder, *, required=True, save=True):
    files = {}
    for name in MATERIAL:
        path = local(folder / name)
        if required or path.exists():
            files[name] = file_at(folder, name)
    tree = local(folder / "prototype")
    if tree.exists():
        require(tree.is_dir(), "Use a regular prototype directory.")
        def collect(directory):
            for path in sorted(directory.iterdir()):
                if local(path).is_dir():
                    collect(path)
                else:
                    name = path.relative_to(folder).as_posix()
                    files[name] = file_at(folder, name)
        collect(tree)
    if not files:
        return None
    hashes = {}
    for name, path in files.items():
        with path.open("rb") as stream:
            hashes[name] = hashlib.file_digest(stream, "sha256").hexdigest()
    revision = key(hashes)
    if save:
        snapshots = private_dir(folder, "snapshots")
        archive = local(snapshots / revision)
        if not archive.exists():
            _publish_snapshot(archive, files, hashes)
        require(local(archive).is_dir() and snapshot(archive, required=False, save=False) == revision,
                "Saved prototype differs. Preserve and inspect it.")
    return revision


def create(topic, plan, args):
    folder = directory(topic, args.journey)
    require(not folder.exists(), "This journey already exists. Resume it with status.")
    ancestors(plan["decisions"], args.decision)
    cases = {"success": "success", "boundary": "boundary"}
    for assignment in args.case:
        name, _, example = assignment.partition("=")
        cases[name] = example or name
    require(set(cases.values()) <= plan["examples"].keys() and len(set(cases.values())) == len(cases),
            "Name distinct examples from this plan.")
    require(args.recording != "transcript" or args.exception, "Record the approved reason for a transcript.")
    private_dir(topic, "journeys")
    folder.mkdir(mode=0o700)
    store(folder / "scope.json", dict(scope=identity(folder), id=folder.name, tracker_namespace=uuid.uuid4().hex,
                                     decisions=args.decision,
                                     outcome=args.outcome, constraints=args.constraint, why=args.why or "",
                                     cases=cases, recording=args.recording, exception=args.exception))
    progress(topic, "journey", folder.name)
    print(folder)


def read_scope(folder):
    spec = json.loads(local(folder / "scope.json").read_bytes())
    require(spec["scope"] == identity(folder) and spec["id"] == folder.name, "Foreign journey scope.")
    return spec


def selection(folder, plan):
    spec = read_scope(folder)
    selected = ancestors(plan["decisions"], spec["decisions"])
    current = {k: spec[k] for k in ("outcome", "why", "constraints")}
    current.update(route=plan["route"], unknowns=plan["unknowns"])
    current["parked"] = []
    fields = ("question", "kind", "name", "needs", "answer", "reason", "generation")
    current["decisions"] = {k: {field: plan["decisions"][k][field] for field in fields
                                 if field in plan["decisions"][k]} for k in selected}
    current["examples"] = {
        name: {k: plan["examples"][example][k] for k in ("given", "when", "then", "observe")}
        for name, example in spec["cases"].items()
    }
    current["journey"] = dict(id=folder.name, prototype="prototype.md", recording=spec["recording"],
                              exception=spec["exception"], cases=spec["cases"])
    return current


def product(topic):
    path = local(topic / "product.json")
    _, registrations = read_map(Path.cwd().resolve() / "lens-repositories.json")
    if not path.exists():
        require(not registrations["products"], f"Bind the topic first with flow status {topic.name} --product <id>.")
        return None
    data = json.loads(path.read_bytes())
    require(data["home"] == str(Path.cwd().resolve()) and data["topic"] == topic.name, "Foreign product binding.")
    require(data["product"] in registrations["products"], "The bound product is missing from this Home Repo.")
    return data["product"]


def stage_inputs(folder, plan, stage, previous, validate):
    scope = json.loads(local(folder / "scope.json").read_bytes())
    topic = folder.parent.parent
    payload = dict(scope=scope, product=product(topic), stage=stage, previous=previous,
                   outcome=plan["outcome"], constraints=plan["constraints"])
    if stage == "approach":
        payload["approach"] = content(folder, "approach.md")
    elif stage == "journey":
        todo = validate(plan)
        require(not todo, todo)
        content(folder, "prototype.md")
        logic = content(folder, "logic.mmd")
        require(re.search(r"(?m)^(?:flowchart|graph)\s+(?:TD|TB|BT|RL|LR)\b", logic) and
                re.search(r"-->|==>|-\.->", logic), "Show the business flow in a Mermaid flowchart.")
        bdd = content(folder, "scenarios.feature")
        require(re.search(r"(?m)^\s*Feature: .+", bdd), "Include the approved BDD feature.")
        lines = [line.strip() for line in bdd.splitlines()]
        scenarios = {tuple(lines[i:i + 4]) for i, line in enumerate(lines) if line.startswith("Scenario: ")}
        for name, example in plan["examples"].items():
            expected = (f"Scenario: {name}", *(f"{k.title()} {example[k]}" for k in ("given", "when", "then")))
            require(expected in scenarios,
                    f"Use the reviewed Given, When and Then in Scenario: {name}.")
        payload.update(prototype=snapshot(folder, save=False), plan=plan)
    elif stage == "architecture":
        payload["architecture"] = content(folder, "architecture.md")
    elif stage == "development":
        # The independent decision review must be current before the user authorizes development.
        try:
            review = json.loads(local(folder / "decision-review.json").read_bytes())
        except FileNotFoundError:
            review = None
        require(isinstance(review, dict) and review.get("accepted") is True
                and review.get("inputs") == review_key(folder, plan, previous),
                "Obtain an accepted independent review of the current design first.")
        payload["review"] = review
    return key(payload)


def review_key(folder, plan, previous):
    return key(dict(folder=identity(folder), plan=plan, through_architecture=previous))


def read_approval(folder, stage, current, *, optional=False):
    path = local(local(folder / "approvals") / f"{stage}.json")
    if optional and not path.exists():
        return None
    require(path.exists(), f"Present and approve {stage} first.")
    approval = json.loads(path.read_bytes())
    if optional and approval["inputs"] != current:
        return None
    require(approval["inputs"] == current and approval["stage"] == stage and approval["by"]
            and approval["reason"], f"Missing or stale {stage} approval. Present the current revision.")
    return approval


def combined_inputs(folder, plan, validate, *, create):
    """Bind one user decision to all design materials, the ticket split and the workflow."""
    previous = ""
    for stage in STAGES[:-1]:
        previous = stage_inputs(folder, plan, stage, previous, validate)
    plan["delivery"] = tickets.prepare(folder, plan, product(folder.parent.parent), previous, create=create)
    return key(dict(design=previous, delivery=plan["delivery"]))


def chain(folder, plan, validate, target=None, *, create=False):
    plan.pop("delivery", None)
    if target in (None, "development") and local(folder / "approvals/combined.json").exists():
        current = combined_inputs(folder, plan, validate, create=False)
        combined = read_approval(folder, "combined", current)
        previous = key(combined)
        if target == "development":
            return stage_inputs(folder, plan, target, previous, validate)
        return previous, {"combined": combined}
    previous = ""
    approvals = {}
    for stage in STAGES:
        if stage == "development":
            plan["delivery"] = tickets.prepare(folder, plan, product(folder.parent.parent), previous, create=create)
        if stage == "development" and not target:
            break
        current = stage_inputs(folder, plan, stage, previous, validate)
        if stage == target:
            return current
        approval = read_approval(folder, stage, current)
        previous = key(approval)
        approvals[stage] = approval
    return previous, approvals


def decide(folder, plan, args, validate):
    require(not args.authorize_development or args.stage == "combined",
            "Only a combined review can include explicit development authority.")
    if args.stage == "combined":
        current = combined_inputs(folder, plan, validate, create=args.action == "present")
    else:
        current = chain(folder, plan, validate, args.stage)
    directory = private_dir(folder, "approvals")
    pending = local(directory / "pending.json")
    if args.action == "present":
        if args.stage in ("journey", "combined"):
            snapshot(folder)
        data = dict(inputs=current, stage=args.stage, revision=uuid.uuid4().hex, presented=stamp())
        if args.stage == "combined":
            data["authorize_development"] = args.authorize_development
        store(pending, data)
        progress(folder, "presented", args.stage)
        print(data["revision"])
    else:
        data = json.loads(pending.read_bytes())
        require(data["stage"] == args.stage and data["revision"] == args.revision and data["inputs"] == current,
                "Missing or stale proposal. Present this stage again.")
        require(data.get("authorize_development", False) == args.authorize_development,
                "Development authority differs from the presented scope.")
        approval = dict(data, by=args.by, reason=args.reason, approved=stamp())
        store(directory / f"{args.revision}.json", approval)
        store(directory / f"{args.stage}.json", approval)
        if args.stage == "approach":
            local(directory / "combined.json").unlink(missing_ok=True)
        pending.unlink()
        progress(folder, "approved", args.stage)
        print(f"Approved {args.stage} for {folder.name}.")


def ready(folder, plan, args, validate):
    revision, approvals = chain(folder, plan, validate, create=args.action == "review")
    check = review_key(folder, plan, revision)
    if args.action != "review":
        # Tracker review can happen before implementation is authorized.
        if args.action != "tracker":
            current = stage_inputs(folder, plan, "development", revision, validate)
            combined = approvals.get("combined", {})
            if combined.get("authorize_development") is True:
                # Preserve the actual user record and bind its effect to the later independent review.
                approval = dict(combined=combined["revision"], inputs=current)
            else:
                approval = read_approval(folder, "development", current, optional=args.action == "link-ticket")
            if approval:
                revision = key(approval)
                approvals["development"] = approval
        plan["delivery"]["references"] = tickets.links(folder, plan["delivery"])
    revision_files = snapshot(folder, save=False)
    archive = local(folder / "snapshots" / revision_files)
    require(archive.is_dir() and snapshot(archive, save=False) == revision_files,
            "Approved prototype snapshot missing or changed. Review the journey again.")
    plan["journey"].update(revision=revision, approvals=approvals, product=product(folder.parent.parent),
                           tracker_namespace=read_scope(folder).get("tracker_namespace"),
                           snapshot=revision_files, approach=content(folder, "approach.md"),
                           architecture=content(folder, "architecture.md"))
    return check


def register(actions, text):
    for name in ("journey", "present", "approve"):
        action = actions.add_parser(name)
        action.add_argument("name")
        action.add_argument("journey")
        if name == "journey":
            action.add_argument("--decision", type=text, action="append", required=True)
            action.add_argument("--outcome", type=text, required=True)
            action.add_argument("--why", type=text)
            action.add_argument("--constraint", type=text, action="append", default=[])
            action.add_argument("--case", type=text, action="append", default=[])
            action.add_argument("--recording", choices=("video", "transcript"), default="video")
            action.add_argument("--exception", type=text)
        else:
            action.add_argument("stage", choices=(*STAGES, "combined"))
            action.add_argument("--authorize-development", action="store_true")
            if name == "approve":
                action.add_argument("revision")
                action.add_argument("--by", type=text, required=True)
                action.add_argument("--reason", type=text, required=True)
