"""Edit one decision tree and retain versioned, private stopping points."""

import hashlib
import json
import os
import re
import tempfile
from datetime import datetime, timezone
from pathlib import Path

import yaml

from registration import encode, local, private_dir, replace_private, require, store


def write_text(path, text):
    local(path)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        temp = Path(stream.name)
        stream.write(text.encode("utf-8"))
        stream.flush()
        os.fsync(stream.fileno())
    try:
        replace_private(temp, path)
    finally:
        temp.unlink(missing_ok=True)


def stamp():
    return datetime.now(timezone.utc).isoformat()


def key(data):
    return hashlib.sha256(encode(data)).hexdigest()


def identity(folder):
    return folder.absolute().as_posix()


def progress(folder, action, detail):
    store(folder / "progress.json", dict(scope=identity(folder), at=stamp(), action=action, detail=detail))


def context(folder, decode_plan=yaml.safe_load):
    from journey import selection, product
    scoped = (folder / "scope.json").exists()
    topic = folder.parent.parent if scoped else folder
    path = local(topic / "plan.yaml")
    plan = decode_plan(path.read_text("utf-8")) if path.exists() else {}
    return key(dict(plan=selection(folder, plan) if scoped else plan, product=product(topic)))


def completion_claim(step):
    from lens_stop import completion_claims
    return any(completion_claims(step)) or bool(re.search(
        r"(?i)\b(?:validation|verification|pstack|release|development|delivery) (?:is )?"
        r"(?:done|complete[d]?|verified|delivered|shipped|finished|closed|passed)\b", step))


def checkpoint(folder, args, sources):
    values = json.loads(args.inputs)
    require(isinstance(values, dict), "Use a JSON object of safe mock inputs.")
    record = dict(scope=identity(folder), at=stamp(), step=args.step, version=args.version, inputs=values,
                  next=args.next, blockers=args.blocker, sources=sources(folder, args.watch), context=context(folder))
    if (folder / "scope.json").exists():
        from journey import snapshot
        record["prototype"] = snapshot(folder, required=False)
    revision = key(record)
    store(private_dir(folder, "checkpoints") / f"{revision}.json", record)
    store(folder / "checkpoint.json", {"revision": revision})
    print(revision)


def restore(folder, sources, revision=None, summary=False, *, decode_plan=yaml.safe_load):
    pointer = local(folder / "checkpoint.json")
    if summary:
        path = local(folder / "progress.json")
        if path.exists():
            last = json.loads(path.read_bytes())
            require(last["scope"] == identity(folder), "Progress belongs to another scope.")
            print(f"Last {last['action']} · {last['detail']}")
        if not pointer.exists():
            return
    revision = revision or json.loads(pointer.read_bytes())["revision"]
    require(re.fullmatch("[0-9a-f]{64}", revision), "Invalid checkpoint revision.")
    path = local(local(folder / "checkpoints") / f"{revision}.json")
    record = json.loads(path.read_bytes())
    require(key(record) == revision and record["scope"] == identity(folder), "Foreign or edited checkpoint.")
    if completion_claim(record["step"]):
        record["step"] = "Historical checkpoint. Use flow complete to establish delivery status."
    differences = []
    if record.get("context") != context(folder, decode_plan):
        differences.append("decisions or scope")
    saved_sources = record["sources"]
    registered = [name for name in saved_sources if name.startswith("repo:")]
    current = {}
    if len(registered) > 1:
        try:
            current = sources(folder, registered)
        except (OSError, ValueError, KeyError):
            # Retry independently for precise differences when the batch fails.
            pass
    for name, expected in saved_sources.items():
        try:
            actual = current[name] if name in current else sources(folder, [name])[name]
            if actual == expected:
                continue
        except (OSError, ValueError, KeyError):
            pass
        differences.append(name)
    if record.get("prototype"):
        from journey import snapshot
        saved = record["prototype"]
        archive = local(local(folder / "snapshots") / saved)
        require(snapshot(archive, required=False, save=False) == saved,
                "Saved prototype changed. Recover it before retrying.")
        if snapshot(folder, required=False, save=False) != saved:
            differences.append("prototype")
        record["saved_prototype"] = str(archive)
    if summary:
        print(f"Work note only · Resume {record['step']} · {record['version']} · Next {record['next']}")
        for blocker in record["blockers"]:
            print(f"Blocked by {blocker}")
        if differences:
            print(f"Changed {', '.join(differences)}. Offer the saved version or try the current one.")
    else:
        print(json.dumps(dict(record, revision=revision, changed=differences), ensure_ascii=False))


def ancestors(tickets, selected):
    required = set(selected)
    require(required and required <= tickets.keys(), "Select valid decisions.")
    remaining = list(selected)
    while remaining:
        for dependency in tickets[remaining.pop()]["needs"]:
            if dependency not in required:
                required.add(dependency)
                remaining.append(dependency)
    return [k for k in tickets if k in required]


def reopen(folder, tickets, name, why):
    affected = {name}
    while True:
        dependent = {k for k, d in tickets.items() if affected.intersection(d["needs"])}
        if dependent <= affected:
            break
        affected.update(dependent)
    record = dict(scope=identity(folder), at=stamp(), decision=name, reason=why,
                  earlier={k: d for k, d in tickets.items() if k in affected})
    revision = key(record)
    store(private_dir(folder, "history") / f"{revision}.json", record)
    for item in affected:
        ticket = tickets[item]
        ticket.update(answer="", reason="", generation=revision)
        for field in ("owner", "review", "evidence", "depends_on"):
            ticket.pop(field, None)
    print("Reopened " + ", ".join(sorted(affected)))


def basis(tickets, name):
    return key({k: {field: tickets[k].get(field) for field in ("answer", "reason", "question", "needs", "generation")}
                for k in sorted(ancestors(tickets, [name])) if k != name})


def invalidate_changed(folder, plan):
    tickets = plan["decisions"]
    changed = False
    for name, ticket in tickets.items():
        if "depends_on" in ticket and ticket["depends_on"] != basis(tickets, name):
            reopen(folder, tickets, name, "A prerequisite changed outside the interview.")
            changed = True
    if changed:
        write_text(folder / "plan.yaml", yaml.safe_dump(plan, sort_keys=False, allow_unicode=True))
    return changed


def change(folder, plan, args, validate):
    tickets = plan["decisions"]
    if args.action == "map":
        if args.accept:
            plan["route"] = "wayfinder"
        else:
            require(plan["route"] != "wayfinder", "Keep the existing Wayfinder map.")
        plan["map_choice"] = "accepted" if args.accept else "declined"
    elif args.action == "ticket":
        require(re.fullmatch("[a-z][a-z0-9-]*", args.key) and args.key not in tickets,
                "Use a new lowercase decision key.")
        tickets[args.key] = dict(question=args.question, needs=args.needs, kind=args.kind, answer="", reason="")
    else:
        ticket = tickets[args.key]
        if args.action == "reopen":
            reopen(folder, tickets, args.key, args.reason)
        else:
            for dep in ancestors(tickets, [args.key]):
                if dep != args.key:
                    require(all(str(tickets[dep].get(k) or "").strip() for k in ("answer", "reason")),
                            f"Resolve {dep} first.")
            require(not ticket.get("owner") or ticket["owner"] == args.owner, "Another owner holds this decision.")
            if args.action == "claim":
                require(not ticket["answer"], "Decision already settled.")
                ticket["owner"] = args.owner
            else:
                if ticket["answer"]:
                    require((ticket["answer"], ticket["reason"]) != (args.answer, args.reason),
                            "This decision is already recorded.")
                    reopen(folder, tickets, args.key, args.reason)
                ticket.update(answer=args.answer, reason=args.reason)
                ticket["depends_on"] = basis(tickets, args.key)
                ticket.pop("owner", None)
    todo = validate(plan)
    write_text(folder / "plan.yaml", yaml.safe_dump(plan, sort_keys=False, allow_unicode=True))
    progress(folder, args.action, getattr(args, "key", plan["route"]))
    print(todo or "Ready for review.")


def register(actions, text):
    for name in ("map", "ticket", "decide", "claim", "reopen", "checkpoint", "restore"):
        cmd = actions.add_parser(name)
        cmd.add_argument("name")
        if name in ("checkpoint", "restore"):
            cmd.add_argument("--journey")
            if name == "restore":
                cmd.add_argument("--revision")
            else:
                for attr in ("step", "version", "next"):
                    cmd.add_argument("--" + attr, type=text, required=True)
                for attr in ("blocker", "watch"):
                    cmd.add_argument("--" + attr, type=text, action="append", default=[])
                cmd.add_argument("--inputs", default="{}")
            continue
        cmd.set_defaults(edit_plan=True)
        if name == "map":
            group = cmd.add_mutually_exclusive_group(required=True)
            group.add_argument("--accept", action="store_true")
            group.add_argument("--decline", action="store_true")
            continue
        cmd.add_argument("key")
        if name == "ticket":
            cmd.add_argument("--question", type=text, required=True)
            cmd.add_argument("--needs", action="append", default=[])
            cmd.add_argument("--kind", choices=("grilling", "prototype", "task", "research"), default="grilling")
        if name in ("decide", "claim"):
            cmd.add_argument("--owner", type=text, required=name == "claim")
        if name == "decide":
            cmd.add_argument("--answer", type=text, required=True)
        if name in ("decide", "reopen"):
            cmd.add_argument("--reason", type=text, required=True)
