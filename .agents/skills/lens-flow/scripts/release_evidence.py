"""Record deploy and runtime observations without changing the local completion authority."""
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import subprocess
import sys

import proof
import journey
from registration import digest, local, locked, read_map, require, store, unique_fields


def commands(actions):
    for name in ("stages", "record-release"):
        cmd = actions.add_parser(name, help="Inspect stages or record a separately reviewed production event.")
        cmd.add_argument("name")
        cmd.add_argument("--journey", required=True)
        if name == "record-release":
            cmd.add_argument("manifest")
        else:
            cmd.add_argument("--repository")
            cmd.add_argument("--pr", type=int)
            cmd.add_argument("--merge")
            cmd.add_argument("--setup-topic", default="setup")


def parse(path):
    return json.loads(path.read_bytes(), object_pairs_hook=unique_fields)


def check_repository(folder, key):
    product = journey.product(folder.parent.parent)
    if product:
        _, data = read_map(Path.cwd().resolve() / "lens-repositories.json")
        require(any(row["id"] == key and product in row["products"] for row in data["repositories"]),
                "Choose a repository belonging to the bound product.")


def check(folder, file):
    source = proof.file_at(folder, file, "evidence")
    row = parse(source)
    required = {"topic", "journey", "repository", "target", "kind", "revision", "deployment", "environment", "observed", "observer", "reviewer",
                "finding", "capture"}
    runtime = row["kind"] == "runtime"
    expected = required | ({"outcome", "trigger", "run"} if runtime else set())
    require(row.keys() == expected and row["environment"] == "production" and
            row["kind"] in ("deploy", "rollback", "runtime"), "Invalid production observation.")
    require(all(isinstance(row[k], str) and row[k].strip() and row[k].isprintable()
                for k in expected - {"capture"}), "Complete each production field.")
    require(re.fullmatch(r"(?:[0-9a-f]{40}|[0-9a-f]{64})", row["revision"]) and
            row["observer"].strip().casefold() != row["reviewer"].strip().casefold(),
            "Supply a full revision and an independent reviewer.")
    stamp = datetime.fromisoformat(row["observed"])
    require(row["topic"] == folder.parent.parent.name and row["journey"] == folder.name,
            "Observation belongs to a different journey.")
    check_repository(folder, row["repository"])
    require(stamp.tzinfo and stamp <= datetime.now(timezone.utc), "Use a past, timezone-aware observation.")
    if runtime:
        require(row["trigger"] in ("manual", "scheduled", "interactive", "event")
                and row["outcome"] in ("passed", "failed"), "Name the trigger and runtime outcome.")
    ref = row["capture"]
    artifact = proof.file_at(folder, ref["path"], "evidence")
    raw = artifact.read_bytes()
    require(artifact != source and raw.strip() and digest(raw) == ref["sha256"], "Invalid production capture.")
    capture = json.loads(raw, object_pairs_hook=unique_fields)
    identity = expected - {"observer", "reviewer", "finding", "capture"}
    require(isinstance(capture, dict) and all(capture.get(k) == row[k] for k in identity)
            and all(isinstance(capture.get(k), str) and capture[k].strip() for k in ("source", "downstream")),
            "Independent readback must match the actual release, trigger, observation time and outcome.")
    return row, {"manifest": file, "sha256": digest(source.read_bytes())}


def history(folder, events):
    deployment = None
    latest = {}
    seen = set()
    activations = set()
    runs = set()
    previous = None
    for event in events:
        row, actual = check(folder, event["manifest"])
        require(event == actual, "A saved production observation has changed.")
        stamp = datetime.fromisoformat(row["observed"])
        require(previous is None or stamp >= previous, "Record events in observation order.")
        previous = stamp
        sha = row["capture"]["sha256"]
        require(sha not in seen, "Retain separate evidence for every observation.")
        seen.add(sha)
        if deployment:
            require(all(row[k] == deployment[k] for k in ("repository", "target")),
                    "This journey tracks a different deployment target.")
        if row["kind"] == "runtime":
            run = (row["deployment"], row["run"].strip().casefold())
            require(run not in runs, "A runtime execution can attest only one trigger and outcome.")
            runs.add(run)
            require(deployment and all(row[k] == deployment[k] for k in ("revision", "deployment")),
                    "Observe the exact deployed release first.")
            latest[row["trigger"]] = row
        else:
            require(row["deployment"] not in activations,
                    "An activation or rollback needs its own deployment ID.")
            activations.add(row["deployment"])
            deployment = row
            latest.clear()
    return deployment, latest


def run(folder, args):
    # Reopen the exact existing report. A successful process alone cannot prove a deployed outcome.
    command = [sys.executable, "-B", str(Path(__file__).with_name("flow.py")), "complete",
               args.name, "--journey", args.journey]
    result = subprocess.run(command, capture_output=True, text=True, encoding="utf-8")
    marker = result.stdout.strip()
    verified = not result.returncode and re.fullmatch(
        rf"Lens verified {re.escape(args.name)} {re.escape(args.journey)} verified-[0-9a-f]{{64}}\.md", marker)
    record = local(folder / "release-history.json")
    scope = str(folder.resolve())
    def load():
        data = parse(record) if record.exists() else {"scope": scope, "events": []}
        require(data["scope"] == scope and isinstance(data["events"], list), "Foreign release history.")
        return data

    if args.action == "record-release":
        with locked(Path.cwd().resolve(), args.name):
            data = load()
            _, event = check(folder, args.manifest)
            data["events"].append(event)
            history(folder, data["events"])
            store(record, data)
            require(parse(record) == data, "Could not confirm the saved release evidence.")
    else:
        data = load()
    deployment, checks = history(folder, data["events"])
    stages = {"local": marker if verified else "open", "pullRequest": "unchecked",
              "deployment": deployment or "unconfirmed", "production": checks or "unconfirmed"}
    if args.action == "stages" and any(v is not None for v in (args.repository, args.pr, args.merge)):
        require(args.repository and args.pr and args.merge, "Check the repository, PR and exact merge together.")
        check_repository(folder, args.repository)
        require(not deployment or deployment["repository"] == args.repository, "Different deployment repository.")
        base = Path(__file__).with_name("pr_worker.py")
        live = subprocess.run([sys.executable, "-B", str(base), "--topic", args.setup_topic,
                               "verify", args.repository, "--pr", str(args.pr), "--merge", args.merge],
                              capture_output=True, text=True, encoding="utf-8")
        stages["pullRequest"] = json.loads(live.stdout) if live.returncode == 0 else "unconfirmed"
    print(json.dumps(stages))
