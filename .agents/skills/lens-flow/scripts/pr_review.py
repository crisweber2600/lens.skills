"""Run trusted PStack drivers outside the checkout and retain exact evidence."""
import json
import os
import re
import subprocess
import sys
import uuid

from pr_providers import PAIR_FIELDS
from pr_setup import current, directory, read
from registration import digest, encode, local, private_dir, require, store, unique_fields


def pair_of(snapshot):
    return {k: snapshot.get(k) for k in PAIR_FIELDS}


def eligible(config, state):
    return (state["eligible"] is True and state["ci"] is True and state["target"] == config["trunk"]
            and state["author"] and str(state["author"]).lower() != config["reviewer"].lower()
            and all(re.fullmatch(r"[0-9a-f]{40}", state[k]) for k in ("base", "head", "merge")))


def check_bytes(folder, files):
    for name, expected in files.items():
        require(re.fullmatch(r"[\w.-]+/[\w.-]+", name) and ".." not in name,
                "Invalid artifact path.")
        require(digest(local(folder / name).read_bytes()) == expected, "Missing or changed raw PR evidence.")


def retained(folder, approval, pair, proof):
    require(re.fullmatch(r"[0-9a-f]{64}", proof), "Missing approval digest.")
    ref = read(local(folder / "proofs") / (proof + ".json"))
    require(re.fullmatch("[0-9a-f]{32}", ref["run"]), "Invalid run.")
    run = local(folder / "runs" / ref["run"])
    manifest = read(run / "manifest.json")
    require(digest(encode(manifest)) == proof and manifest["pair"] == pair and
            manifest["profile"] == approval["revision"] and manifest["run"] == ref["run"]
            and manifest["files"], "PR proof belongs to a different candidate or profile.")
    check_bytes(run, manifest["files"])
    return manifest


def execute(home, config, run, role, request, files):
    # Only setup-approved local drivers run here. They delegate candidate execution to isolated runners.
    work = private_dir(run, role)
    script = config["review" if role == "review" else "validator"]
    source = local(home / script).read_bytes()
    require(digest(source) == config["files"][script], "Changed trusted driver.")
    env = {k: os.environ[k] for k in ("SYSTEMROOT", "WINDIR", "TMP", "TEMP", "LANG") if k in os.environ}
    env["PATH"] = os.defpath
    store(work / "request.json", request)
    for name in ("request.json", "stdout.json", "stderr.log"):
        require(name == "request.json" or not (work / name).exists(), "Existing result in new run.")
    # Run the checked bytes. Child input and captured streams never contain the webhook or voting token.
    with (work / "stdout.json").open("xb") as out, (work / "stderr.log").open("xb") as err:
        result = subprocess.run([sys.executable, "-I", "-B", "-c",
                                 "import sys;exec(compile(sys.stdin.buffer.read(),'<approved driver>','exec'))"],
                                cwd=work, env=env, input=source, stdout=out, stderr=err, timeout=3600)
    require(result.returncode == 0, f"{role} failed. Inspect the retained run.")
    raw = local(work / "stdout.json")
    require(raw.stat().st_size <= 1024 * 1024, "Oversized validator response.")
    data = json.loads(raw.read_bytes(), object_pairs_hook=unique_fields)
    require(isinstance(data, dict) and data.get("run") == request["run"] and data.get("pair") == request["pair"]
            and data.get("role") == role, f"Stale or unrelated {role} response.")
    names = ["request.json", "stdout.json", "stderr.log", "evidence.log"]
    for name in names:
        artifact = local(work / name)
        require(artifact.is_file(), f"Missing raw output for {role}.")
        content = artifact.read_bytes()
        require(name == "stderr.log" or content.strip(), f"Empty {role} evidence.")
        files[f"{role}/{name}"] = digest(content)
    require(read(work / "request.json") == request, "Driver changed its assignment.")
    return data


def validate_pair(manager, approval, folder, pair):
    config = approval["config"]
    run_id = uuid.uuid4().hex
    run = private_dir(private_dir(folder, "runs"), run_id)
    base = dict(run=run_id, pair=pair, profile=approval["revision"], repository=config["repository"],
                provider=config["provider"], scenarios=config["scenarios"])
    files = {}
    inputs = {}
    for role, ref in (("baseline", "base"), ("candidate", "merge")):
        request = dict(base, role=role, revision=pair[ref])
        data = execute(manager.home, config, run, role, request, files)
        require(data.get("revision") == pair[ref], "Wrong revision under test.")
        rows = data.get("results")
        require(isinstance(rows, dict) and set(rows) == set(config["scenarios"]),
                "Check every required workflow, including edge cases.")
        for row in rows.values():
            require(isinstance(row, dict) and row.get("passed") is True and
                    all(isinstance(row.get(k), str) and row[k].strip() for k in ("entry", "downstream")),
                    "Missing observed workflow evidence or failed check.")
        inputs[role] = data
    require(files["baseline/evidence.log"] != files["candidate/evidence.log"],
            "Retain distinct raw results with the tested revision on each side.")
    request = dict(base, role="review", inputs=inputs, hashes=files.copy())
    judgment = execute(manager.home, config, run, "review", request, files)
    if judgment.get("accepted") is False:
        store(run / "hold.json", {"review": judgment, "pair": pair})
        return None
    require(judgment.get("accepted") is True and judgment.get("hashes") == request["hashes"]
            and isinstance(judgment.get("finding"), str) and judgment["finding"].strip()
            and isinstance(judgment.get("reviewer"), str) and judgment["reviewer"].strip()
            and judgment["reviewer"].strip().casefold() != str(pair["author"]).casefold(),
            "Independent review held this candidate or did not inspect the exact results.")
    check_bytes(run, files)
    body = dict(base, files=files)
    proof = digest(encode(body))
    store(run / "manifest.json", body)
    store(private_dir(folder, "proofs") / (proof + ".json"), {"run": run_id})
    retained(folder, approval, pair, proof)
    return proof


def confirmed(manager, key, client, number, merge):
    """Read-only gate for a trusted validation build on a specific provider merge."""
    approval = current(manager, key)
    require(approval["config"]["mode"] == "approve", "Observation mode cannot authorize a merge.")
    state = client.snapshot(number)
    require(eligible(approval["config"], state) and state["merge"] == merge and state["approved"] is True,
            "No current approval for this exact merge.")
    manifest = retained(directory(manager, key), approval, pair_of(state), state["proof"])
    again = client.snapshot(number)
    require(again == state and approval == current(manager, key), "PR changed during verification.")
    return {"number": number, "state": "approved", "pair": manifest["pair"], "proof": state["proof"]}


def assess(manager, key, approval, client, number, *, retry=False):
    folder = directory(manager, key)
    config = approval["config"]
    require(approval == current(manager, key), "Profile changed. Restart this worker.")
    state = client.snapshot(number)
    pair = pair_of(state)
    output = {"number": number, "pair": pair}
    publish = config["mode"] == "approve"
    if eligible(config, state) and state.get("proof") and state.get("approved"):
        try:
            return confirmed(manager, key, client, number, pair["merge"])
        except (ValueError, OSError, KeyError, TypeError):
            # Never accept a previously published digest after its raw evidence has changed.
            if publish:
                client.reset(number)
            return dict(output, state="held", reason="Recheck the live pair and retained evidence.")
    if publish and state.get("managed"):
        client.reset(number)
    if not eligible(config, state):
        return dict(output, state="held", reason=state.get("reason") or "Required CI is missing.")
    record = private_dir(folder, "assessments") / (digest(encode([pair, approval["revision"]])) + ".json")
    if local(record).exists():
        last = read(record)
        if last["state"] == "held":
            return dict(output, state="held", reason="An independent review held this pair.")
        if last["state"] == "observed":
            retained(folder, approval, pair, last["proof"])
            return last
        if last["state"] == "running" and not retry:
            raise ValueError("Interrupted review. Inspect the retained run before retrying.")
    store(record, dict(output, state="running"))
    proof = validate_pair(manager, approval, folder, pair)
    if proof is None:
        result = dict(output, state="held", reason="An independent review held this pair.")
        store(record, result)
        return result
    now = client.snapshot(number)
    require(pair_of(now) == pair and eligible(config, now) and approval == current(manager, key),
            "Candidate, CI or profile changed during validation.")
    retained(folder, approval, pair, proof)
    if publish:
        live = client.publish(number, now, proof)
        try:
            require(live["proof"] == proof and pair_of(live) == pair and eligible(config, live)
                    and live["approved"] is True and approval == current(manager, key),
                    "Could not confirm the current profile and exact provider approval.")
            retained(folder, approval, pair, proof)
        except (ValueError, KeyError, TypeError, OSError):
            client.reset(number)
            raise
    result = dict(output, state="approved" if publish else "observed", proof=proof)
    store(record, result)
    return result
