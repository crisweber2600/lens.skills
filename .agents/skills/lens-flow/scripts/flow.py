# /// script
# requires-python = ">=3.11"
# dependencies = ["pyyaml>=6.0.2,<7"]
# ///
"""Persist a Lens conversation and keep behavioral checks tied to its reviewed brief."""

import argparse
import hashlib
import json
import re
import subprocess
import sys
from datetime import datetime, timezone
from graphlib import TopologicalSorter
from pathlib import Path

import yaml

sys.dont_write_bytecode = True
from bundle import PSTACK, SKILL, check_install

BMAD = SKILL / "methods/bmad/brainstorming"


def require(condition, message):
    if not condition:
        raise ValueError(message)


def ideas(folder, action, *args):
    script = BMAD / "scripts/ideas.py"
    subprocess.run([sys.executable, "-B", script, "--project-root", Path.cwd(), action,
                    "--folder", folder, *args], check=True)


def session(name):
    require(re.fullmatch("[a-z0-9]+(-[a-z0-9]+)*", name), "Use a lowercase topic slug.")
    folder = Path(".lens") / name
    require(folder.resolve() == Path.cwd().resolve() / folder, "Session must stay inside this project.")
    if folder.is_dir():
        for entry in folder.iterdir():
            if entry.suffix in (".md", ".json", ".yaml"):
                require(entry.resolve().parent == folder.resolve() and not entry.is_symlink(),
                        f"Session record must be local: {entry.name}")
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
    ideas(folder, "add", "--type", "decision", "--by", "user", "--text", args.outcome)
    ideas(folder, "set", "--key", "status", "--value", "complete")
    with (folder / "plan.yaml").open("x", encoding="utf-8") as f:
        yaml.safe_dump(plan, f, sort_keys=False, allow_unicode=True)
    print(folder / "plan.yaml")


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
        require(name != "decision-review", "The decision-review filename is reserved.")
        if not all(isinstance(example[k], str) and example[k].strip()
                   for k in ("given", "when", "then", "observe")):
            return f"Complete the example and its proof method: {name}."


def brief_for(folder, plan_text, args):
    log = (folder / "ideas.md").read_text("utf-8")
    header = yaml.safe_load(re.split(r"^---$", log, maxsplit=2, flags=re.M)[1])
    require(header.get("status") == "complete", "Wrap up the brainstorm first.")
    fingerprint = digest("\0".join((folder.resolve().as_posix(), log, plan_text)))
    path = folder / "decision-review.json"
    if args.action == "review":
        review = dict(inputs=fingerprint, reviewer=args.by, result=args.result)
        path.write_text(json.dumps(review, indent=2, ensure_ascii=False), "utf-8")
        print(f"Recorded decision review in {path}.")
        return
    review = json.loads(path.read_text("utf-8")) if path.exists() else {}
    if review.get("inputs") != fingerprint:
        message = "Missing or stale decision review. Get an independent review before handoff."
        require(args.action == "status", message)
        print(message)
        return
    return (f"# {header['topic']}\n\n{header['goal']}\n\n"
            f"[Brainstorm](ideas.md) · Reviewed inputs `{fingerprint}`\n\n"
            f"Reviewed by {nonempty(review['reviewer'])} — {nonempty(review['result'])}\n\n"
            "## PStack development brief\n\n"
            f"Use the bundled PStack playbook at `{PSTACK}` relative to the Lens skill folder. "
            "Use only this reviewed scope and relevant project evidence. "
            "Implement the outcome within the constraints. "
            "Keep parked ideas out. Drive each example through the real entry point, "
            "inspect its downstream effect, and retain the evidence for independent review.\n\n"
            f"```yaml\n{plan_text.rstrip()}\n```\n")


def sources(folder, paths):
    root = Path.cwd().resolve()
    result = {}
    for name in paths:
        file = Path(name).resolve()
        require(file.is_relative_to(root), f"Expected a project source file: {name}")
        parts = file.relative_to(root).parts
        if any(part.casefold() == ".lens" for part in parts):
            require(file.is_relative_to(folder.resolve())
                    and all(part.casefold() != ".lens" for part in parts[1:]),
                    f"Cannot watch a different Lens session: {name}")
        require(file.is_file(), f"Expected a project source file: {name}")
        with file.open("rb") as stream:
            result[name] = hashlib.file_digest(stream, "sha256").hexdigest()
    return result


def check(folder, case, command, fingerprint, watched):
    require(command, "Supply a check command after --")
    record = dict(brief=fingerprint, case=case, command=command, cwd=str(Path.cwd()),
                  started=datetime.now(timezone.utc).isoformat(), exit=None)
    path = folder / f"{case}.json"
    path.write_text(json.dumps(record, indent=2), "utf-8")
    record["sources"] = sources(folder, watched)
    result = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    record.update(exit=result.returncode, output=result.stdout.decode("utf-8", "replace"))
    path.write_text(json.dumps(record, indent=2, ensure_ascii=False), "utf-8")
    print(record["output"])
    print(f"{case} exit {result.returncode} | {path}")
    return result.returncode


def run(args):
    if args.action != "status":
        files = check_install()
        if args.action == "methods":
            print("\n".join(files))
            return
    folder = session(args.name)
    if args.action == "start":
        require(not folder.exists(), "Session already exists. Use status.")
        ideas(folder, "start", "--topic", args.topic, "--goal", args.goal, "--mode", args.mode)
        print(f"BMad techniques and mode references: {BMAD}")
        return
    plan_path = folder / "plan.yaml"
    if args.action == "note":
        require(not plan_path.exists(), "Brainstorm closed. Update plan.yaml.")
        ideas(folder, "add", "--type", args.kind, "--by", args.by, "--text", args.text)
        return
    if args.action == "plan":
        return select_outcome(folder, args)
    if not plan_path.exists() and args.action == "status":
        print("Brainstorm", (folder / "ideas.md").read_text("utf-8"), sep="\n")
        return
    raw = plan_path.read_text("utf-8")
    plan = yaml.safe_load(raw)
    todo = next_step(plan)
    if args.action == "status":
        print(raw)
        if todo:
            print(todo)
            return
    require(not todo, todo)
    brief = brief_for(folder, raw, args)
    if not brief:
        return
    path = folder / "brief.md"
    if args.action == "handoff":
        path.write_text(brief, "utf-8")
        print(f"Use {path} with the bundled PStack method at {SKILL / PSTACK}.")
        return
    current = path.exists() and path.read_text("utf-8") == brief
    if args.action == "status" and not current:
        print("No current brief. Confirm review and development scope before handoff.")
        return
    require(current, "Missing or stale brief. Review the plan and run handoff.")
    fingerprint = digest(brief)
    if args.action == "check":
        require(args.case in plan["examples"], "Unknown example.")
        return check(folder, args.case, args.command, fingerprint, args.source)
    print(f"PStack | {path} | saved checks for this brief")
    for case in plan["examples"]:
        receipt = folder / f"{case}.json"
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
    print("Command history only. Check observed effects and independent review in review.md.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest="action", required=True)
    actions.add_parser("methods", help="Check and list the local methods that ship with Lens.")
    commands = {}
    for name in ("start", "note", "plan", "status", "review", "handoff", "check"):
        commands[name] = actions.add_parser(name)
        commands[name].add_argument("name")
    start = commands["start"]
    start.add_argument("--topic", type=nonempty, required=True)
    start.add_argument("--goal", type=nonempty, required=True)
    start.add_argument("--mode", choices=["partner", "facilitator", "autonomous"], default="facilitator")
    note = commands["note"]
    note.add_argument("by", choices=["user", "coach"])
    note.add_argument("kind", choices=["idea", "insight", "question", "decision", "direction", "technique"])
    note.add_argument("text", type=nonempty)
    plan = commands["plan"]
    plan.add_argument("route", nargs="?", default="grill-with-docs",
                      choices=["grill-with-docs", "wayfinder"])
    plan.add_argument("--outcome", type=nonempty, required=True)
    plan.add_argument("--why", type=nonempty)
    plan.add_argument("--question", type=nonempty, action="append", required=True)
    for field in ("constraint", "park"):
        plan.add_argument("--" + field, type=nonempty, action="append", default=[])
    commands["review"].add_argument("--by", type=nonempty, required=True)
    commands["review"].add_argument("--result", type=nonempty, required=True)
    commands["check"].add_argument("--source", action="append", default=[])
    commands["check"].add_argument("case")
    commands["check"].add_argument("command", nargs=argparse.REMAINDER)
    return run(parser.parse_args())


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    try:
        sys.exit(main())
    except (OSError, ValueError, KeyError, TypeError, AttributeError, IndexError,
            yaml.YAMLError, subprocess.CalledProcessError) as exc:
        sys.exit(f"Lens: {exc}")
