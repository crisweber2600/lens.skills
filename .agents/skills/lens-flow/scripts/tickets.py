"""Build reviewed stories and dependency-ordered PStack tickets for one journey."""

import json
from graphlib import TopologicalSorter
from pathlib import Path
import re
from urllib.parse import urlsplit

import yaml

from bundle import PSTACK, SKILL
from continuity import identity, key, stamp
import proof
from registration import local, private_dir, require, store, unique_fields
from refresh import exclusive
from workflow_settings import for_delivery, linear_team


class WorkLoader(yaml.SafeLoader):
    def construct_mapping(self, node, deep=False):
        return unique_fields(self.construct_pairs(node, deep=deep))


def identifier(name):
    require(isinstance(name, str) and re.fullmatch("[a-z][a-z0-9-]{0,55}", name),
            "Use short lowercase story and ticket IDs.")
    proof.relative_components(name)


def fields(item, required, optional=()):
    require(isinstance(item, dict) and set(required) <= item.keys() <= set(required) | set(optional),
            "Expected these fields for the work breakdown: " + ", ".join(required))


def text(value):
    require(isinstance(value, str) and value.strip() and value.isprintable(), "Expected a line of reviewed text.")
    return value.strip()


def breakdown(folder, plan):
    path = local(folder / "work.yaml")
    if path.exists():
        work = yaml.load(path.read_text("utf-8"), Loader=WorkLoader)
    else:
        # A single vertical slice is enough for a small, already reviewed behavior.
        story = dict(actor="user", need=plan["outcome"], benefit=plan["why"] or plan["examples"]["success"]["then"])
        ticket = dict(title=plan["outcome"], outcome=plan["examples"]["success"]["then"],
                      stories=["s1"], needs=[], cases=list(plan["examples"]))
        work = dict(stories={"s1": story}, tickets={"t1": ticket})
    fields(work, ("stories", "tickets"), ("problem", "excluded"))
    if "problem" in work:
        text(work["problem"])
    require(isinstance(work.get("excluded", []), list), "Expected a list of scope exclusions.")
    for item in work.get("excluded", []):
        text(item)
    stories, tasks = work["stories"], work["tickets"]
    require(isinstance(stories, dict) and stories and isinstance(tasks, dict) and tasks,
            "Include at least one story and one ticket.")
    for name, story in stories.items():
        identifier(name)
        fields(story, ("actor", "need", "benefit"))
        for value in story.values():
            text(value)
    covered, used = set(), set()
    for name, task in tasks.items():
        identifier(name)
        fields(task, ("title", "outcome", "stories", "needs", "cases"))
        text(task["title"])
        text(task["outcome"])
        for field, allowed in (("stories", stories), ("needs", tasks), ("cases", plan["examples"])):
            items = task[field]
            require(isinstance(items, list) and (field == "needs" or items)
                    and all(isinstance(i, str) and i in allowed for i in items)
                    and len(items) == len(set(items)), f"Check {field} on ticket {name}.")
        require(covered.isdisjoint(task["cases"]), "Assign each approved case to exactly one ticket.")
        covered.update(task["cases"])
        used.update(task["stories"])
    require(covered == plan["examples"].keys(), "Every approved example needs a ticket.")
    require(used == stories.keys(), "Every story needs a ticket.")
    order = TopologicalSorter({k: row["needs"] for k, row in tasks.items()}).static_order()
    work["tickets"] = {name: tasks[name] for name in order}
    return work


def documents(work, plan, architecture):
    rows = ["# " + plan["outcome"], "", "## Problem and outcome", "",
            work.get("problem") or plan["why"] or plan["outcome"], "", "## User stories", ""]
    stories = {}
    for i, (name, story) in enumerate(work["stories"].items(), 1):
        phrase = f"As a {story['actor']}, I want {story['need']} so that {story['benefit']}"
        stories[name] = f"**{name}** · {phrase}"
        rows.append(f"{i}. {stories[name]}")
    rows.extend(["", "## Agreed decisions", ""])
    for item in plan["decisions"].values():
        rows.extend([f"**{item['question']}**  ", item["answer"], "", item["reason"], ""])
    rows += [architecture, "", *("- " + c for c in plan["constraints"]), "", "## Out of scope", "",
             *("- " + c for c in work.get("excluded", [])),
             "Anything beyond the approved interaction and its examples.", "", "## Implementation and proof", ""]
    result = {}
    for name, task in work["tickets"].items():
        rows.append(f"- [{name} · {task['title']}](tickets/{name}.md)")
        body = [f"# {name} · {task['title']}", "", "[Approved scope](../spec.md)", "", task["outcome"], "",
                *(stories[s] for s in task["stories"]), "",
                "Blocked by " + (", ".join(task["needs"]) or "no prerequisites"), "",
                "## Acceptance and downstream verification", ""]
        for case in task["cases"]:
            sample = plan["examples"][case]
            block = [f"### {case}", "", f"Given {sample['given']}  ", f"When {sample['when']}  ",
                     f"Then {sample['then']}", "", f"Verify by observing {sample['observe']}", ""]
            body.extend(block)
            rows.extend(["", *block])
        result[f"tickets/{name}.md"] = "\n".join(body)
    result["spec.md"] = "\n".join(rows)
    return result


def prepare(folder, plan, product, through_architecture, *, create):
    work = breakdown(folder, plan)
    settings = for_delivery(Path.cwd(), product)
    architecture = proof.file_at(folder, "architecture.md").read_text("utf-8").strip()
    rendered = documents(work, plan, architecture)
    revision = key(dict(scope=identity(folder), approved=through_architecture, work=work,
                        settings=settings, documents=rendered))
    # Only preview and decision review may create a new packet. All later steps compare it.
    root = local(local(folder / "delivery") / revision)
    if create:
        private_dir(private_dir(folder, "delivery"), revision)
        private_dir(root, "tickets")
    for relative, content in rendered.items():
        path = local(root / relative)
        expected = content.encode("utf-8")
        if create and not path.exists():
            with path.open("xb") as stream:
                stream.write(expected)
        require(path.exists() and proof.file_at(root, relative).read_bytes() == expected,
                f"Missing or changed {relative}. Inspect this packet and review the current ticket proposal.")
    return dict(revision=revision, settings=settings, **work)


def folder_for(folder, packet):
    return local(local(folder / "delivery") / packet["revision"])


def links(folder, packet):
    path = local(folder_for(folder, packet) / "references.json")
    saved = json.loads(path.read_bytes(), object_pairs_hook=unique_fields) if path.exists() else {}
    require(isinstance(saved, dict) and saved.keys() <= packet["tickets"].keys(),
            "Invalid external ticket references.")
    saved = {name: canonical_reference(packet, ref) for name, ref in saved.items()}
    require(len(set(saved.values())) == len(saved), "Different tickets need separate references.")
    return saved


def canonical_reference(packet, ref):
    tracker = packet["settings"]["tracker"]
    kind = tracker["kind"]
    require(kind != "local", "Configure a shared tracker before recording a link.")
    destination = tracker["destination"]
    require(text(ref) == ref and len(ref) < 512, "Use a tracker issue ID or a credential-free HTTPS link.")
    if kind in ("github", "gitlab"):
        parsed = urlsplit(destination if "://" in destination else f"https://{kind}.com/{destination}")
        project = parsed.path.strip("/")
        prefix = f"https://{parsed.netloc}/{project}/" + ("issues/" if kind == "github" else "-/issues/")
        for start in (prefix, project + "#"):
            if ref.startswith(start) and re.fullmatch("[1-9][0-9]*", ref[len(start):]):
                return prefix + ref[len(start):]
        raise ValueError("Reference the configured tracker project.")
    if kind == "linear":
        workspace, team = linear_team(destination)
        if workspace:
            prefix = f"https://linear.app/{workspace}/issue/"
            if ref.startswith(prefix):
                ref, _, slug = ref[len(prefix):].partition("/")
                require(re.fullmatch("[A-Za-z0-9_-]*", slug), "Use the Linear issue key or its direct link.")
        require(re.fullmatch(re.escape(team) + "-[1-9][0-9]*", ref), "Use a key for the configured Linear team.")
        return ref
    prefix = destination.rstrip("/") + ("/" if "://" in destination else "#")
    require(ref.startswith(prefix) and re.fullmatch("[A-Za-z0-9_-]+", ref[len(prefix):]),
            f"Use an issue key prefixed with {prefix!r} for this queue.")
    return ref


def link(folder, packet, ticket, ref):
    require(ticket in packet["tickets"], "Unknown implementation ticket.")
    ref = canonical_reference(packet, ref)
    root = folder_for(folder, packet)
    with exclusive(root, "references.lock", wait=True):
        saved = links(folder, packet)
        if ticket in saved:
            require(saved[ticket] == ref, "This ticket already has another tracker reference.")
            return
        require(ref not in saved.values(), "This tracker reference belongs to another ticket.")
        saved[ticket] = ref
        store(root / "references.json", saved)


def instructions(packet):
    root = "delivery/" + packet["revision"]
    lines = [f"Read the [reviewed specification]({root}/spec.md) and the approved workflow settings below.",
             "Run `flow board` and `flow dispatch` for this journey before choosing work. Give PStack only ready tickets. "
             "Retain separate observations and recheck the integrated result.", ""]
    for name, task in packet["tickets"].items():
        blockers = ", ".join(task["needs"]) or "none"
        ref = packet.get("references", {}).get(name, "")
        lines.append(f"- [{name} · {task['title']}]({root}/tickets/{name}.md) · prerequisites {blockers} {ref}".rstrip())
    return "\n".join(lines) + "\n\n"


def tracker_preview(folder, plan):
    """Prepare provider-neutral fields. Tracker writes belong to an authorized harness."""
    packet = plan["delivery"]
    settings = packet["settings"]
    # Use the same private scope as approvals. Only the digest goes to the tracker.
    scope = [plan["journey"].get("tracker_namespace") or identity(folder), plan["journey"]["product"]]
    parent = "lens-" + key(scope)[:24]
    items = []
    for name, task in packet["tickets"].items():
        criteria = {case: {k: plan["examples"][case][k] for k in ("given", "when", "then")}
                    for case in task["cases"]}
        items.append(dict(id=name, key=f"{parent}-{name}", title=task["title"], outcome=task["outcome"],
                          stories=task["stories"], needs=task["needs"], acceptance=criteria,
                          ref=packet["references"].get(name)))
    return dict(tracker=settings["tracker"], triage=settings["triage"], parent=parent,
                outcome=plan["outcome"], stories=packet["stories"], tickets=items)


def dispatch(plan, rows, selected):
    """Return one eligible slice with its proof obligations and exact reviewed inputs."""
    row = next((row for row in rows if row["state"] == "ready" and
                (selected is None or selected == row["id"])), None)
    require(row, "No matching ready ticket. Inspect the current board and its prerequisites.")
    packet = plan["delivery"]
    task = packet["tickets"][row["id"]]
    return dict(ticket=row, outcome=task["outcome"], method=PSTACK,
                spec=f"delivery/{packet['revision']}/spec.md", settings=packet["settings"],
                product=plan["journey"]["product"], snapshot="snapshots/" + plan["journey"]["snapshot"],
                constraints=plan["constraints"], excluded=packet.get("excluded", []),
                decisions=plan["decisions"], architecture=plan["journey"]["architecture"],
                stories={k: packet["stories"][k] for k in task["stories"]},
                examples={k: plan["examples"][k] for k in task["cases"]})


def assignment(folder, plan, brief, name, dependencies, *, implementer=None):
    """A preview alone never starts work. Bind the worker and method to this exact ticket."""
    packet = plan["delivery"]
    path = local(folder_for(folder, packet) / f"dispatch-{name}.json")
    expected = dict(brief=brief, ticket=name, prerequisites=dependencies, method=PSTACK,
                    method_sha256=proof.checksum((SKILL / PSTACK).read_bytes()))
    if implementer:
        review = json.loads(local(folder / "decision-review.json").read_bytes())
        require(implementer.casefold() != review["reviewer"].strip().casefold(),
                "Use an implementer independent of the design reviewer.")
        store(path, dict(**expected, implementer=implementer, at=stamp()))
    message = f"Dispatch {name} to PStack with --implementer before checking this revision."
    require(path.is_file(), message)
    saved = json.loads(path.read_bytes(), object_pairs_hook=unique_fields)
    require(all(saved.get(k) == v for k, v in expected.items()) and text(saved.get("implementer")), message)
    return saved


def check_assignment(folder, plan, fingerprint, case, receipt):
    ticket = next(name for name, task in plan["delivery"]["tickets"].items() if case in task["cases"])
    expected = assignment(folder, plan, fingerprint, ticket, receipt.get("prerequisites", {}))
    require(receipt.get("pstack") == expected, "Missing or stale PStack dispatch. Repeat the ticket check.")
    return expected["implementer"]


def observation_set(folder, plan, fingerprint, sources, ticket, dependencies):
    seen, people = {}, set()
    for case in ticket["cases"]:
        receipt, data, sha = proof.observed_case(folder, plan, case, fingerprint, sources, dependencies)
        people.add(receipt["pstack"]["implementer"].casefold())
        seen[case] = sha
        people.add(data["observer"].strip().casefold())
    return seen, people


def board(folder, plan, fingerprint, sources, accept=None):
    packet = plan["delivery"]
    approved, rows = {}, []
    if accept:
        require(accept.ticket in packet["tickets"], "Unknown implementation ticket.")
    for name, task in packet["tickets"].items():
        accepted = None
        deps = {d: approved[d] for d in task["needs"] if d in approved}
        selected = accept and accept.ticket == name
        state = "blocked"
        if len(deps) == len(task["needs"]):
            state = "ready"
            try:
                seen, people = observation_set(folder, plan, fingerprint, sources, task, deps)
            except (OSError, ValueError, KeyError, TypeError):
                require(not selected, "Inspect all current observations before accepting this ticket.")
            else:
                state = "awaiting-review"
                identity_data = dict(brief=fingerprint, ticket=name, observations=seen, dependencies=deps)
                path = local(folder_for(folder, packet) / f"accepted-{key(identity_data)}.json")
                if selected:
                    require(accept.by.casefold() not in people,
                            "Choose a reviewer independent of implementation and observation.")
                    with exclusive(path.parent, "accept.lock", wait=True):
                        if not path.exists():
                            store(path, dict(inputs=identity_data, by=accept.by, result=accept.result, at=stamp()))
                if path.exists():
                    approval = json.loads(path.read_bytes(), object_pairs_hook=unique_fields)
                    require(approval["inputs"] == identity_data and text(approval["by"]).casefold() not in people
                            and text(approval["result"]), "Invalid independent ticket review.")
                    approved[name] = key(approval)
                    accepted = dict(digest=approved[name], observations=seen)
                    state = "accepted"
        elif selected:
            raise ValueError("Clear this ticket's prerequisites first.")
        rows.append(dict(id=name, state=state, acceptance=accepted, prerequisites=deps,
                         needs=task["needs"], cases=task["cases"],
                         title=task["title"], ref=packet["references"].get(name),
                         path=f"delivery/{packet['revision']}/tickets/{name}.md"))
    return rows


def dependencies(rows, case):
    for row in rows:
        if case in row["cases"]:
            require(row["state"] != "blocked", f"Ticket {row['id']} is blocked by its prerequisites.")
            return row["prerequisites"]
    raise ValueError("No approved ticket owns this example.")


def register(actions, text):
    for name in ("tickets", "board", "dispatch", "tracker", "accept-ticket", "link-ticket"):
        cmd = actions.add_parser(name)
        cmd.add_argument("name")
        cmd.add_argument("--journey", required=True, type=text)
        if name in ("accept-ticket", "link-ticket"):
            cmd.add_argument("ticket", type=text)
        if name == "dispatch":
            cmd.add_argument("ticket", type=text, nargs="?")
            cmd.add_argument("--implementer", type=text, help="Start this PStack assignment. Omit for a preview.")
        if name == "accept-ticket":
            cmd.add_argument("--by", type=text, required=True)
            cmd.add_argument("--result", type=text, required=True)
        elif name == "link-ticket":
            cmd.add_argument("--ref", required=True, type=text)
