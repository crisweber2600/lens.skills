"""Drive the Setup Lens skill from the selected Home Repo."""

import argparse
import json
import os
import sys
from pathlib import Path

sys.dont_write_bytecode = True
from bundle import check_setup_install
from inventory import discover
from registration import DEVIN_GUIDANCE, Registration, locked, require, require_harness, unique_fields
from refresh import after_setup, product_id
from remotes import collect_sources, git_url
from workflow_settings import setup_workflow


def validate_selection(selection, candidates):
    require(isinstance(selection, dict), "Expected a selection object.")
    repositories = set()
    for relative, labels in selection.items():
        require(relative in candidates, "Unknown repository. Keep the current selection.")
        repository = candidates[relative]["repository"]
        require(repository not in repositories, "Choose a single checkout per repository.")
        repositories.add(repository)
        require(isinstance(labels, list) and labels, "Each repository needs a product.")
        for label in labels:
            require(isinstance(label, str) and label.strip() == label and label and label.isprintable()
                    and not any(c in label for c in "/\\:"),
                    "Use product names without paths or control characters.")
        require(len({label.casefold() for label in labels}) == len(labels), "Repeated product link.")


def read_json(arg):
    return json.loads(sys.stdin.read() if arg == "-" else arg, object_pairs_hook=unique_fields)


def validate_draft_selection(draft):
    selection = draft["selection"]
    validate_selection(selection, draft["candidates"])
    if "sources" in draft:
        selected = set(map(Path, selection))
        for key in selection.keys() & draft["clones"].keys():
            path = Path(key)
            require(not any(other != path and (path in other.parents or other in path.parents)
                            for other in selected),
                    "Choose clone destinations outside other selected checkout paths.")


def alternatives(candidates):
    paths = {}
    for relative, candidate in candidates.items():
        paths.setdefault(candidate["repository"], []).append(relative)
    return [options for options in paths.values() if len(options) > 1]


def response(draft, trunks):
    selection = draft["selection"]
    excluded = sorted(draft["candidates"].keys() - selection.keys())
    count = len(selection)
    noun = "repository" if count == 1 else "repositories"
    lines = []
    if draft["status"] == "pending":
        if draft["folder"]:
            lines.append(draft["folder"])
        groups = {}
        for relative, labels in selection.items():
            label = " + ".join(labels)
            shown = relative if relative != "." else draft["candidates"][relative]["name"] + " (.)"
            if len(labels) > 1:
                shown += " (registered once)"
            groups.setdefault(label, []).append(shown)
        for label, paths in groups.items():
            lines.append(f"{label}   {', '.join(paths)}")
        for path, details in draft.get("clones", {}).items():
            if path in selection:
                lines.append(f"Clone {details['url']} to {path}")
        for entry in draft.get("sources", {}).get("remotes", []):
            origin = git_url(entry["url"])[1]
            for key in selection:
                if key not in draft["clones"] and draft["candidates"][key]["remote"] == origin:
                    lines.append(f"Reuse {key} for {entry['url']}")
        for key, choice in trunks.items():
            lines.append("Working trunk for " + key + "   " + (choice["branch"] or "choose a branch"))
        omitted = dict.fromkeys(excluded)
        for paths in alternatives(draft["candidates"]):
            if all(path in omitted for path in paths):
                lines.append("Left out · choose one   " + " or ".join(paths))
                for path in paths:
                    omitted.pop(path)
        if omitted:
            lines.append(f"Left out   {', '.join(omitted)}")
        if draft.get("harness") == "devin":
            lines.append(DEVIN_GUIDANCE)
            lines.append("If this Home includes services, setup can install the Aspire CLI for this user and add "
                         "project skills. To defer it, put --skip-aspire before approve or resume.")
        question = f"Add {'this' if count == 1 else 'these'} {count} {noun} to the Home Repo?"
        lines.append("\n" + (question if count else "Set up the Home Repo without adding repositories?"))
    elif draft["status"] == "saving":
        lines.append("An approved save needs verification.")
        if draft.get("harness") == "devin":
            lines.append("Continue with --harness devin resume. Add --skip-aspire before resume to defer Aspire.")
    elif draft["status"] == "superseded":
        lines.append("Previous save set aside. Review a fresh selection.")
    else:
        lines.append(f"Verified {count} {noun} in the Home Repo." if count else
                     "Home Repo verified. No repositories added.")
        for relative, labels in selection.items():
            if len(labels) > 1:
                lines.append(f"{' and '.join(labels)} share one {relative} entry.")
    result = {"message": "\n".join(lines), "revision": draft["revision"], "status": draft["status"],
              "selection": selection, "excluded": excluded, "trunks": trunks}
    if draft.get("harness") == "devin":
        result["harness"] = "devin"
    return result


def run(args):
    from lens_hooks import check_devin_home, project_hooks

    home = Path.cwd().resolve()
    harness = getattr(args, "harness", "codex")
    if harness == "devin":
        check_devin_home(home)
    if args.action == "hooks-verify":
        return {"hooks": project_hooks(home, harness=harness)}
    if args.action == "aspire-search":
        from aspire_catalog import search

        target = None
        if args.apphost:
            target = (home / args.apphost).resolve()
            require(target.is_relative_to(home) and target.is_file(),
                    "Choose an existing AppHost file inside this Home Repo.")
        return search(args.query, args.language, apphost=target, cwd=home)
    if args.action == "aspire-setup":
        import aspire_setup

        return aspire_setup.run(home)
    with locked(home, args.topic):
        if args.action == "hooks-install":
            return {"hooks": project_hooks(home, install=True, harness=harness)}
        manager = Registration(home, args.topic)
        if args.action == "document":
            records = read_json(args.records)
            require(isinstance(records, (dict, list)), "Provide cited reviews as a JSON object or array.")
            return after_setup(home, {"status": "recorded"}, documents=records if isinstance(records, list) else [records])
        if args.action.startswith("pr-hook-"):
            from pr_subscriptions import configure
            return configure(manager, args)
        if args.action.startswith("pr-"):
            from pr_setup import configure
            return configure(manager, args, read_json(args.settings) if args.action == "pr-propose" else None)
        if args.action.startswith("apphost-"):
            from apphosts import run_apphosts, wiring_workflow
            from wiki import _bindings, _checkouts

            warnings = []
            _, mapping = manager.base()
            members = {item["id"]: item for item in mapping["repositories"]}
            product = None
            if args.action == "apphost-candidates" and args.product is not None:
                require(args.product.strip(), "Choose a registered product.")
                product = product_id(home, args.product)
                members = {key: item for key, item in members.items() if product in item["products"]}
            checkouts = _checkouts(members, _bindings(home, warnings.append), warnings.append)
            if args.action == "apphost-env":
                from apphosts import environment_for

                return environment_for(home, args.name, checkouts)
            settings = read_json(args.settings) if args.action == "apphost-propose" else None
            result = run_apphosts(manager, args.action, checkouts, settings, getattr(args, "revision", None))
            if product:
                result["workflow"] = wiring_workflow(home, product, result, checkouts, members)
            if args.action == "apphost-approve":
                return after_setup(home, result)
            if warnings:
                result["warnings"] = warnings
            return result
        if args.action.startswith("workflow-"):
            settings = read_json(args.settings) if args.action == "workflow-propose" else None
            result = setup_workflow(manager, args.action, settings, getattr(args, "revision", None),
                                    harness=harness)
            if args.action in ("workflow-approve", "workflow-resume", "workflow-verify"):
                result["hooks"] = project_hooks(home, install=args.action != "workflow-verify", harness=harness)
            return result
        if args.action in ("scan", "sources", "empty"):
            if manager.state.exists():
                require(manager.load()["status"] != "saving", "Resume the interrupted save first.")
            if args.action == "scan":
                folder = Path(os.path.abspath(args.folder))
                candidates, selection = discover(folder, home)
                require(all(path.isprintable() for path in candidates), "Invalid characters in a checkout name.")
                draft = {"folder": str(folder), "candidates": candidates, "selection": selection}
            elif args.action == "sources":
                draft = collect_sources(read_json(args.sources), home, manager.locations())
            else:
                draft = {"folder": "", "candidates": {}, "selection": {}}
            for options in alternatives(draft["candidates"]):
                for path in options:
                    draft["selection"].pop(path, None)
            validate_draft_selection(draft)
            draft.update(base=manager.base()[0], status="pending", clarified=False)
            if harness == "devin":
                draft["harness"] = harness
            manager.prepare_trunks(draft)
            manager.save(draft)
        else:
            draft = manager.load()
            if args.action != "show":
                require_harness(draft, harness)
            if args.action == "restart":
                require(args.revision == draft["revision"], "Stale save. Check the current draft.")
                manager.restart(draft)
            elif args.action in ("approve", "select", "clarify", "set-trunk"):
                require(draft["status"] == "pending" and args.revision == draft["revision"],
                        "Stale approval or edit. Show the current draft.")
                if args.action == "approve":
                    manager.approve(draft)
                elif args.action == "set-trunk":
                    manager.set_trunk(draft, args.repository, args.branch)
                else:
                    if args.action == "select":
                        selection = read_json(args.selection)
                        draft["selection"] = selection
                        validate_draft_selection(draft)
                        manager.prepare_trunks(draft)
                    draft["clarified"] = args.action == "clarify"
                    manager.save(draft)
            elif args.action == "resume":
                manager.resume(draft)
            elif args.action == "verify" or draft["status"] == "saved":
                require(draft["status"] == "saved", "No completed approval. Check the current draft.")
                manager.verify(draft)
        result = response(draft, manager.trunk_options(draft))
        if args.action in ("approve", "resume", "verify") and draft["status"] == "saved":
            result["hooks"] = project_hooks(home, install=args.action != "verify", harness=harness)
    if args.action in ("approve", "resume", "verify") and draft["status"] == "saved":
        after_setup(home, result)
        from pr_setup import options
        result["prReview"] = options(manager)
        hosts = result["wiki"].get("apphosts", {})
        if args.action != "verify" and hosts.get("applicable"):
            import aspire_setup

            result["aspire"] = {"status": "deferred"} if args.skip_aspire else aspire_setup.run(home)
            if result["aspire"]["status"] == "ready":
                result["aspire"]["next"] = "apphost-candidates --product PRODUCT"
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--topic", default="setup")
    parser.add_argument("--harness", choices=("codex", "devin"), default="codex",
                        help="Select project setup guidance. Defaults to Codex.")
    parser.add_argument("--skip-aspire", action="store_true", help="Defer CLI and agent setup for this save.")
    actions = parser.add_subparsers(dest="action", required=True)
    actions.add_parser("scan").add_argument("folder")
    actions.add_parser("sources").add_argument("sources", help="JSON object, or - for standard input")
    actions.add_parser("hooks-install", help="Install local Lens setup guidance for the selected harness.")
    actions.add_parser("hooks-verify", help="Inspect local Lens setup guidance for the selected harness.")
    actions.add_parser("document").add_argument("records", help="Cited source review(s), or - for standard input")
    actions.add_parser("apphost-candidates").add_argument(
        "--product", help="Scope discovery and the Aspireify handoff to this product name or ID.")
    actions.add_parser("aspire-setup", help="Ensure the Aspire CLI and project-local agent skills are available.")
    catalog = actions.add_parser("aspire-search", help="Research a public integration or workload.")
    catalog.add_argument("query")
    catalog.add_argument("--language")
    catalog.add_argument("--apphost", help="Existing AppHost file in this Home Repo.")
    actions.add_parser("apphost-env").add_argument("name")
    actions.add_parser("apphost-propose").add_argument("settings", help="AppHost JSON, or - for standard input")
    actions.add_parser("apphost-approve").add_argument("revision")
    for command in ("workflow-show", "workflow-verify", "workflow-resume"):
        actions.add_parser(command)
    actions.add_parser("workflow-propose").add_argument("settings", help="JSON object, or - for standard input")
    actions.add_parser("workflow-approve").add_argument("revision")
    actions.add_parser("pr-options", help="Offer provider review for registered repositories.")
    for name in ("pr-hook-plan", "pr-hook-install", "pr-hook-verify"):
        command = actions.add_parser(name)
        command.add_argument("repository")
        if name == "pr-hook-plan":
            command.add_argument("endpoint")
        if name == "pr-hook-install":
            command.add_argument("revision")
    for name in ("pr-propose", "pr-approve", "pr-verify", "pr-pause"):
        command = actions.add_parser(name)
        command.add_argument("repository")
        if name == "pr-propose":
            command.add_argument("settings", help="JSON PR profile or - for stdin")
        if name in ("pr-approve", "pr-pause"):
            command.add_argument("revision")
    trunk = actions.add_parser("set-trunk", help="Choose the proposed working branch before approval.")
    trunk.add_argument("revision")
    trunk.add_argument("repository")
    trunk.add_argument("branch")
    for command in ("empty", "show", "verify", "resume"):
        actions.add_parser(command)
    for command in ("select", "clarify", "approve", "restart"):
        action = actions.add_parser(command)
        action.add_argument("revision")
        if command == "select":
            action.add_argument("selection", help="JSON object, or - for standard input")
    args = parser.parse_args()
    check_setup_install()
    print(json.dumps(run(args), ensure_ascii=False))


if __name__ == "__main__":
    sys.stdin.reconfigure(encoding="utf-8-sig")
    sys.stdout.reconfigure(encoding="utf-8")
    try:
        main()
    except (ValueError, OSError, KeyError, TypeError, AttributeError) as exc:
        sys.exit(f"Setup Lens: {exc}")
