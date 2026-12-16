# /// script
# requires-python = ">=3.11"
# dependencies = ["pyyaml>=6.0.2,<7"]
# ///
"""Persist a Lens conversation and keep behavioral checks tied to its reviewed brief."""

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import uuid
from datetime import datetime, timezone
from functools import lru_cache
from graphlib import TopologicalSorter
from pathlib import Path

import yaml

sys.dont_write_bytecode = True
from bundle import PSTACK, SKILL, check_install
import proof
import refresh
import journey
import tickets
import continuity
from workflow_settings import for_delivery
from registration import local, private_dir, protect, read_map, store

BMAD = SKILL / "methods/bmad/brainstorming"


def require(condition, message):
    if not condition:
        raise ValueError(message)


def ideas(folder, action, *args):
    from runpy import run_path

    script = BMAD / "scripts/ideas.py"
    writer = run_path(str(script))["main"]
    argv = ["--project-root", Path.cwd(), action, "--folder", folder, *args]
    try:
        status = writer([str(arg) for arg in argv])
    except SystemExit as error:  # argparse rejects invalid arguments.
        status = error.code
    if status:
        raise subprocess.CalledProcessError(status, [sys.executable, "-B", script, *argv])


def session(name):
    require(re.fullmatch("[a-z0-9]+(-[a-z0-9]+)*", name), "Use a lowercase topic slug.")
    folder = local(local(Path.cwd().resolve() / ".lens") / name)
    if folder.is_dir():
        for entry in folder.iterdir():
            if entry.suffix in (".md", ".json", ".yaml"):
                local(entry)
    return folder


def nonempty(s):
    require(isinstance(s, str) and s.strip(), "Expected nonempty text. Quote YAML scalar answers.")
    return s.strip()


def digest(text):
    return hashlib.sha256(text.encode()).hexdigest()


def select_outcome(folder, args):
    require(not (folder / "plan.yaml").exists(), "Plan exists. Resume it with status.")
    log = (folder / "ideas.md").read_text("utf-8")
    require(re.search(r"^- \((idea|insight|direction|decision) by (coach|user)\) .+", log, re.M),
            "Capture the brainstorm before choosing an outcome.")
    plan = {
        "outcome": args.outcome, "route": args.route,
        "why": args.why or "",
        "constraints": args.constraint, "parked": args.park, "unknowns": [],
        "decisions": {f"d{i}": dict(question=q, needs=[], answer="", reason="")
                      for i, q in enumerate(args.question, 1)},
        "examples": {key: dict(given="", when="", then="", observe="")
                     for key in ("success", "boundary")},
    }
    plan["guided"] = True
    ideas(folder, "add", "--type", "decision", "--by", "user", "--text", args.outcome)
    ideas(folder, "set", "--key", "status", "--value", "complete")
    with (folder / "plan.yaml").open("x", encoding="utf-8") as f:
        yaml.safe_dump(plan, f, sort_keys=False, allow_unicode=True)
    print(folder / "plan.yaml")
    continuity.progress(folder, "plan", args.route)


def next_step(plan):
    nonempty(plan["outcome"])
    route = plan["route"]
    require(route in ("grill-with-docs", "wayfinder"), "Unknown planning route.")
    for field in ("constraints", "parked", "unknowns"):
        require(isinstance(plan[field], list), f"Expected a list for {field}.")
    decisions = plan["decisions"]
    require(isinstance(decisions, dict) and decisions, "Missing decisions.")
    dependencies = {}
    for key, d in decisions.items():
        nonempty(d["question"])
        require(isinstance(d["needs"], list) and all(k in decisions for k in d["needs"]),
                f"Unknown prerequisite for {key}.")
        dependencies[key] = d["needs"]
    pending, ready, claimed = set(), [], []
    for key in TopologicalSorter(dependencies).static_order():
        d = decisions[key]
        if not pending.isdisjoint(d["needs"]):
            pending.add(key)
        elif not all(isinstance(d[k], str) and d[k].strip() for k in ("answer", "reason")):
            pending.add(key)
            if d.get("owner"):
                claimed.append(f"{key} by {d['owner']}")
            else:
                ready.append(key)
    if pending:
        return "\n".join(filter(None, [
            f"{route} ready: {', '.join(ready)}" if ready else "",
            f"Claimed: {', '.join(claimed)}" if claimed else "",
        ]))
    if plan["unknowns"]:
        return "Resolve remaining in-scope unknowns."
    examples = plan["examples"]
    require(isinstance(examples, dict) and {"success", "boundary"} <= examples.keys(),
            "Include success and boundary examples.")
    for name, example in examples.items():
        require(re.fullmatch("[a-z][a-z0-9-]*", name), "Use lowercase example slugs.")
        require(name not in {"decision-review", "scope", "checkpoint", "approval", "product", "history",
                             "pending", "progress", "state", "approval-log", "session"},
                f"The {name} filename is reserved.")
        proof.relative_components(name)
        if not all(isinstance(example[k], str) and example[k].strip()
                   for k in ("given", "when", "then", "observe")):
            return f"Complete the example and its proof method: {name}."


def brief_for(folder, plan_text, args, reviewed, plan):
    topic = folder.parent.parent if reviewed else folder
    log = (topic / "ideas.md").read_text("utf-8")
    header = yaml.safe_load(re.split(r"^---$", log, maxsplit=2, flags=re.M)[1])
    require(header.get("status") == "complete", "Wrap up the brainstorm first.")
    fingerprint = reviewed or digest("\0".join((folder.resolve().as_posix(), log, plan_text)))
    path = local(folder / "decision-review.json")
    if args.action == "review":
        review = dict(inputs=fingerprint, reviewer=args.by, result=args.result)
        if reviewed:
            require(args.accepted, "Resolve open findings and explicitly record --accepted after independent review.")
            review["accepted"] = True
        store(path, review)
        print(f"Recorded decision review in {path}.")
        return
    review = json.loads(path.read_text("utf-8")) if path.exists() else {}
    if review.get("inputs") != fingerprint:
        message = "Missing or stale decision review. Get an independent review before handoff."
        require(args.action == "status", message)
        print(message)
        return
    base = "snapshots/" + plan["journey"]["snapshot"] if reviewed else ""
    work = tickets.instructions(plan["delivery"]) if reviewed else ""
    scope = (f"# {header['topic']}\n\n{header['goal']}\n\n[Brainstorm](ideas.md)" if not reviewed else
             f"# {folder.name}\n\nUse the approved [prototype]({base}/prototype.md), [logic]({base}/logic.mmd) "
             f"and [scenarios]({base}/scenarios.feature) in this folder. Match the approved steps, controls and "
             "displayed information. Stop for approval before changing the journey.")
    return (f"{scope} · Reviewed inputs `{fingerprint}`\n\n"
            f"Reviewed by {nonempty(review['reviewer'])} — {nonempty(review['result'])}\n\n"
            f"## PStack development brief\n\n{work}"
            f"Use the bundled PStack playbook at `{PSTACK}` relative to the Lens skill folder. "
            "Use only this reviewed scope and relevant project evidence. "
            "Implement the outcome within the constraints. "
            "Keep parked ideas out. Drive each example through the real entry point, "
            "inspect its downstream effect, and retain the evidence for independent review.\n\n"
            f"```yaml\n{plan_text.rstrip()}\n```\n")


def checkout_for(folder, root, key):
    from wiki import _bindings
    from wiki_git import discover_checkout
    _, data = read_map(root / "lens-repositories.json")
    repo = next((row for row in data["repositories"] if row["id"] == key), None)
    require(repo, "Unknown repository in the Home Repo map.")
    topic = root.joinpath(*folder.relative_to(root).parts[:2])
    binding = local(topic / "product.json")
    if binding.exists():
        record = json.loads(binding.read_bytes())
        require(record["home"] == str(root) and record["topic"] == topic.name and
                record["product"] in repo["products"], "Repository does not belong to this product.")
        product = record["product"]
    else:
        require(len(data["products"]) == 1, "Bind the topic to its product first.")
        product = next(iter(data["products"]))
    matches = _bindings(root, lambda warning: None).get(key, [])
    require(len(matches) == 1, "Resolve this repository's local binding through Setup Lens.")
    return product, matches[0], discover_checkout(*matches[0])


def sibling_worktree(root, name, sibling):
    """Support a linked checkout of a repository registered in a legacy Home Repo."""
    require(not (root / "lens-repositories.json").exists(), "Use the current Home Repo's registered checkout.")
    require(re.fullmatch(r"[A-Za-z0-9_.-]+", sibling) and sibling not in (".", ".."), "Invalid worktree name.")
    repos = json.loads(local(root / ".lens/repos.json").read_bytes())["repos"]
    base = (root / repos[name]).resolve(strict=True)
    checkout = local(base.parent / sibling)

    def git_directory(path):
        output = subprocess.check_output(
            ["git", "-C", str(path), "rev-parse", "--path-format=absolute", "--show-toplevel", "--git-common-dir"],
            encoding="utf-8", timeout=10).splitlines()
        require(len(output) == 2 and Path(output[0]).resolve() == path, "Expected a Git worktree root.")
        return Path(output[1]).resolve()

    require(git_directory(base) == git_directory(checkout), "Worktree does not belong to this registered repository.")
    listed = subprocess.check_output(["git", "-C", str(base), "worktree", "list", "--porcelain", "-z"],
                                     encoding="utf-8", timeout=10)
    require(any(Path(field[9:]) == checkout for field in listed.split("\0") if field.startswith("worktree ")),
            "Expected a listed worktree of this registered repository.")
    return checkout


def sources(folder, paths):
    root = Path.cwd().resolve()
    result = {}
    worktrees = {}
    checkouts = {}
    reused = set()
    for name in paths:
        anchor = root
        if name.startswith("worktree:"):
            _, key, sibling, relative = name.split(":", 3)
            if (key, sibling) not in worktrees:
                worktrees[key, sibling] = sibling_worktree(root, key, sibling)
            anchor = worktrees[key, sibling]
            file = anchor.joinpath(*proof.relative_components(relative))
        elif name.startswith("repo:"):
            _, key, relative = name.split(":", 2)
            if key in checkouts:
                reused.add(key)
            else:
                checkouts[key] = checkout_for(folder, root, key)
            _, _, anchor = checkouts[key]
            file = anchor.joinpath(*proof.relative_components(relative))
        else:
            file = root / name
        require(file.is_relative_to(anchor), f"Expected a project source file: {name}")
        parts = file.relative_to(anchor).parts
        require(not any(part.casefold() in {"..", ".git"} or ":" in part for part in parts),
                f"Unsafe project source file: {name}")
        if any(part.casefold() == ".lens" for part in parts):
            require(not name.startswith("repo:") and file.is_relative_to(folder)
                    and all(part.casefold() != ".lens" for part in parts[1:])
                    and "journeys" not in [part.casefold() for part in file.relative_to(folder).parts],
                    f"Cannot watch a different Lens session: {name}")
        proof.checked_path(anchor, file)
        require(local(file).is_file(), f"Expected a project source file: {name}")
        with file.open("rb") as stream:
            result[name] = hashlib.file_digest(stream, "sha256").hexdigest()
    for key in reused:
        # A matching path alone cannot establish the same product and repository identity.
        require(checkout_for(folder, root, key) == checkouts[key],
                "The product or repository binding changed while reading watched sources.")
    return result


def check(folder, case, command, fingerprint, watched, prerequisites=None, integrated=False, assignment=None):
    require(command, "Supply a check command after --")
    run_id = uuid.uuid4().hex
    record = dict(brief=fingerprint, case=case, command=command, cwd=str(Path.cwd()), run=run_id,
                  started=datetime.now(timezone.utc).isoformat(), exit=None)
    if prerequisites:
        record["prerequisites"] = prerequisites
    if assignment:
        record["pstack"] = assignment
    target = private_dir(folder, "integration") if integrated else folder
    path = local(target / f"{case}.json")
    archive = private_dir(private_dir(target, "attempts"), case)
    with refresh.exclusive(archive, "receipt.lock", wait=True):
        if path.exists():
            old = json.loads(path.read_bytes())
            key = uuid.UUID(old["run"]).hex if "run" in old else uuid.uuid4().hex
            store(archive / f"{key}.json", old)
        store(path, record)
    record["sources"] = sources(folder, watched)
    result = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                            env=dict(os.environ, LENS_PROOF_RUN=run_id))
    record.update(exit=result.returncode, output=result.stdout.decode("utf-8", "replace"),
                  finished=datetime.now(timezone.utc).isoformat())
    with refresh.exclusive(archive, "receipt.lock", wait=True):
        if json.loads(local(path).read_bytes())["run"] != run_id:
            path = archive / f"{run_id}.json"
            print("Another check started later. Retaining this earlier result in history.")
        store(path, record)
    print(record["output"])
    print(f"LENS_PROOF_RUN={run_id}")
    print(f"{case} exit {result.returncode} | {path}")
    return result.returncode


def run(args):
    if args.action != "status":
        files = check_install()
        if args.action == "refresh":
            return refresh.run(args)
        if args.action == "methods":
            print("\n".join(files))
            return
    folder = session(args.name)
    if args.action == "start":
        require(not folder.exists(), "Session already exists. Use status.")
        if args.product or (Path.cwd() / "lens-repositories.json").exists():
            refresh.for_session(Path.cwd().resolve(), args.product)
        ideas(folder, "start", "--topic", args.topic, "--goal", args.goal, "--mode", args.mode)
        protect(folder)
        refresh.session_refresh(Path.cwd().resolve(), folder, args.product)
        continuity.progress(folder, "brainstorm", args.goal)
        print(f"BMad techniques and mode references: {BMAD}")
        return
    topic = folder
    plan_path = folder / "plan.yaml"
    if args.action == "workflow":
        require(folder.is_dir(), "Missing topic. Start it first.")
        print(json.dumps(for_delivery(Path.cwd(), journey.product(topic)), ensure_ascii=False))
        return
    if args.action == "status":
        require(folder.is_dir(), "Missing topic. Start it first.")
        refresh.session_refresh(Path.cwd().resolve(), folder, args.product)
    if args.action == "note":
        require(not plan_path.exists(), "Brainstorm closed. Update plan.yaml.")
        ideas(folder, "add", "--type", args.kind, "--by", args.by, "--text", args.text)
        continuity.progress(folder, "brainstorm", args.kind)
        return
    if args.action == "plan":
        return select_outcome(folder, args)
    if getattr(args, "journey", None) and args.action != "journey":
        folder = journey.directory(topic, args.journey)
        require(folder.is_dir(), "Missing journey. Select the journey scope first.")
        journey.read_scope(folder)
        journey.product(topic)
    if args.action in ("stages", "record-release"):
        import release_evidence
        return release_evidence.run(folder, args)
    if args.action == "checkpoint":
        require(not continuity.completion_claim(args.step),
                "Checkpoints are work notes. Use flow complete for a current PStack completion claim.")
        return continuity.checkpoint(folder, args, sources)
    if args.action == "restore":
        return continuity.restore(folder, sources, args.revision)
    decode_plan = yaml.safe_load
    if args.action == "status":
        # Both reads are of this topic's plan. Reread after the watched files, and
        # reuse the parse only for identical text within this status invocation.
        decode_plan = lru_cache(maxsize=1)(yaml.safe_load)
        continuity.restore(folder, sources, summary=True, decode_plan=decode_plan)
        plan_path = local(plan_path)
    if not plan_path.exists() and args.action == "status":
        print("Brainstorm", (folder / "ideas.md").read_text("utf-8"), sep="\n")
        return
    raw = plan_path.read_text("utf-8")
    plan = decode_plan(raw)
    todo = next_step(plan)
    if args.action in ("tracker", "complete"):
        require(all("depends_on" not in item or item["depends_on"] == continuity.basis(plan["decisions"], name)
                    for name, item in plan["decisions"].items()), "Decisions changed. Resume the topic first.")
    elif continuity.invalidate_changed(topic, plan):
        raw = plan_path.read_text("utf-8")
        todo = next_step(plan)
    if getattr(args, "edit_plan", False):
        return continuity.change(topic, plan, args, next_step)
    if args.action == "journey":
        return journey.create(topic, plan, args)
    scoped = folder != topic
    require(args.action != "complete" or scoped, "Select a reviewed journey for delivery completion.")
    integrated = getattr(args, "integrated", False)
    require(not integrated or scoped, "Use --integrated only with a multi-ticket journey.")
    if scoped:
        plan = journey.selection(folder, plan)
        todo = next_step(plan)
        if args.action == "status":
            raw = yaml.safe_dump(plan, sort_keys=False, allow_unicode=True)
        if args.action in ("present", "approve"):
            return journey.decide(folder, plan, args, next_step)
        if args.action == "tickets":
            journey.chain(folder, plan, next_step, create=True)
            packet = plan["delivery"]
            print(json.dumps(dict(spec=str(tickets.folder_for(folder, packet) / "spec.md"), **packet),
                             ensure_ascii=False))
            return
    elif plan.get("guided") or local(folder / "journeys").exists():
        message = "Select one journey with --journey before review or delivery."
        require(args.action == "status", message)
        print(message)
    if args.action == "status":
        print(raw)
        if not scoped and (plan.get("guided") or (folder / "journeys").exists()):
            if (folder / "journeys").exists():
                print("Journeys", ", ".join(sorted(p.name for p in (folder / "journeys").iterdir() if p.is_dir())))
            print(todo or "Present the next journey for review.")
            return
        if todo:
            print(todo)
            return
    require(not todo, todo)
    reviewed = None
    if scoped:
        try:
            reviewed = journey.ready(folder, plan, args, next_step)
        except (ValueError, FileNotFoundError) as error:
            if args.action != "status":
                raise
            print("Next review", error)
            return
        raw = yaml.safe_dump(plan, sort_keys=False, allow_unicode=True)
    brief = brief_for(folder, raw, args, reviewed, plan)
    if not brief:
        return
    path = local(folder / "brief.md")
    if args.action == "handoff":
        continuity.write_text(path, brief)
        continuity.progress(folder, "handoff", "Verify the approved examples.")
        print(f"Use {path} with the bundled PStack method at {SKILL / PSTACK}.")
        return
    current = path.exists() and path.read_text("utf-8") == brief
    if scoped and args.action == "tracker":
        print(json.dumps(tickets.tracker_preview(folder, plan), ensure_ascii=False))
        return
    if args.action == "status" and not current:
        print("No current brief. Confirm review and development scope before handoff.")
        return
    if scoped and args.action == "link-ticket":
        packet = plan["delivery"]
        tickets.link(folder, packet, args.ticket, args.ref)
        if current and "development" in plan["journey"]["approvals"]:
            packet["references"] = tickets.links(folder, packet)
            raw = yaml.safe_dump(plan, sort_keys=False, allow_unicode=True)
            continuity.write_text(path, brief_for(folder, raw, args, reviewed, plan))
        print(f"Recorded {args.ref} against {args.ticket}.")
        return
    require(current, "Missing or stale brief. Review the plan and run handoff.")
    fingerprint = digest(brief)
    prerequisites = None
    accepted = None
    assignment = None
    if scoped and args.action != "review":
        rows = tickets.board(folder, plan, fingerprint, sources, args if args.action == "accept-ticket" else None)
        cleared = len(rows) == 1 or all(row["state"] == "accepted" for row in rows)
        if args.action == "dispatch":
            task = tickets.dispatch(plan, rows, args.ticket)
            if args.implementer:
                row = task["ticket"]
                task["pstack"] = tickets.assignment(folder, plan, fingerprint, row["id"], row["prerequisites"],
                                                     implementer=args.implementer)
            else:
                task["preview"] = True
            print(json.dumps(task, ensure_ascii=False))
            return
        if len(rows) > 1 and cleared:
            accepted = {row["id"]: row["acceptance"] for row in rows}
        if args.action in ("finish", "report", "complete"):
            require(cleared, "Obtain independent acceptance of every ticket before integrated verification.")
        if integrated:
            require(accepted, "Accept every ticket in a multi-ticket journey before integrated checks.")
            prerequisites = {name: item["digest"] for name, item in accepted.items()}
            if args.action == "check":
                # Watch the union of implementation and test files for every ticket.
                for case in plan["examples"]:
                    receipt, _ = proof.current_receipt(folder, case, fingerprint, sources)
                    args.source.extend(receipt["sources"])
                args.source = sorted(set(args.source))
        elif args.action in ("check", "attest"):
            prerequisites = tickets.dependencies(rows, args.case)
            if args.action == "check":
                owner = next(row["id"] for row in rows if args.case in row["cases"])
                assignment = tickets.assignment(folder, plan, fingerprint, owner, prerequisites)
        if args.action in ("board", "accept-ticket", "status"):
            verified = False
            if cleared:
                try:
                    proof.run(argparse.Namespace(action="report"), folder, plan, fingerprint, sources,
                              accepted=accepted, quiet=True)
                    verified = True
                except (OSError, ValueError, KeyError, TypeError):
                    pass
            if verified:
                for row in rows:
                    row["state"] = "verified"
            if args.action == "status":
                print("Delivery verified by current PStack report." if verified else
                      "Delivery open. Current PStack proof and independent acceptance required.")
                return
            print(json.dumps(dict(revision=plan["delivery"]["revision"], verified=verified, tickets=rows),
                             ensure_ascii=False))
            return
    if getattr(args, "proof_action", False):
        if proof.run(args, folder, plan, fingerprint, sources, accepted=accepted, prerequisites=prerequisites):
            refresh.session_refresh(Path.cwd().resolve(), session(args.name))
            continuity.progress(folder, "independent review", "Revalidate the saved proof with report.")
        return
    if args.action == "check":
        require(args.case in plan["examples"], "Unknown example.")
        return check(folder, args.case, args.command, fingerprint, args.source, prerequisites, integrated, assignment)
    print(f"PStack | {path} | saved checks for this brief")
    for case in plan["examples"]:
        receipt = local(folder / f"{case}.json")
        last = json.loads(receipt.read_text("utf-8")) if receipt.exists() else {}
        state = "missing or stale"
        if last.get("brief") == fingerprint and last.get("case") == case:
            watched = last.get("sources", {})
            try:
                if sources(folder, watched) == watched:
                    state = "command exited 0" if last["exit"] == 0 else "failed or incomplete"
                    if not watched:
                        state += " (implementation untracked)"
            except (OSError, ValueError):
                pass
        print(f"{case}: {state}")
    print("Command history only. Use report to revalidate observed effects and independent review.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest="action", required=True)
    import release_evidence
    release_evidence.commands(actions)
    proof.add_commands(actions)
    tickets.register(actions, nonempty)
    journey.register(actions, nonempty)
    continuity.register(actions, nonempty)
    refresh.options(actions.add_parser("refresh", help="Refresh local Home Repo evidence once."))
    actions.add_parser("methods", help="Check and list the local methods that ship with Lens.")
    commands = {}
    for name in ("start", "note", "plan", "status", "workflow", "review", "handoff", "check"):
        commands[name] = actions.add_parser(name)
        commands[name].add_argument("name")
    start = commands["start"]
    for name in ("status", "review", "handoff", "check"):
        commands[name].add_argument("--journey", type=nonempty)
    for action in (start, commands["status"]):
        action.add_argument("--product", type=nonempty)
    start.add_argument("--topic", type=nonempty, required=True)
    start.add_argument("--goal", type=nonempty, required=True)
    start.add_argument("--mode", choices=["partner", "facilitator", "autonomous"], default="facilitator")
    note = commands["note"]
    note.add_argument("by", choices=["user", "coach"])
    note.add_argument("kind", choices=["idea", "insight", "question", "decision", "direction", "technique"])
    note.add_argument("text", type=nonempty)
    plan = commands["plan"]
    plan.add_argument("--guided", action="store_true", help="Require journey approval (default for new plans).")
    plan.add_argument("route", nargs="?", default="grill-with-docs",
                      choices=["grill-with-docs", "wayfinder"])
    plan.add_argument("--outcome", type=nonempty, required=True)
    plan.add_argument("--why", type=nonempty)
    plan.add_argument("--question", type=nonempty, action="append", required=True)
    for field in ("constraint", "park"):
        plan.add_argument("--" + field, type=nonempty, action="append", default=[])
    commands["review"].add_argument("--by", type=nonempty, required=True)
    commands["review"].add_argument("--accepted", action="store_true")
    commands["review"].add_argument("--result", type=nonempty, required=True)
    commands["check"].add_argument("--source", action="append", default=[])
    commands["check"].add_argument("--integrated", action="store_true")
    commands["check"].add_argument("case")
    commands["check"].add_argument("command", nargs=argparse.REMAINDER)
    argv = sys.argv[1:]
    # Python 3.11 cannot resume dispatch's optional positional after an option.
    if sys.version_info[:2] == (3, 11) and argv[:1] == ["dispatch"] and "--" not in argv:
        dispatch = actions.choices["dispatch"]
        return run(dispatch.parse_intermixed_args(argv[1:], namespace=argparse.Namespace(action="dispatch")))
    return run(parser.parse_args(argv))


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    try:
        sys.exit(main())
    except (OSError, ValueError, KeyError, TypeError, AttributeError, IndexError,
            yaml.YAMLError, subprocess.CalledProcessError) as exc:
        sys.exit(f"Lens: {exc}")
