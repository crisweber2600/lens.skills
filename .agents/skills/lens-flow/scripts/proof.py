"""Record Lens verification with scoped, replay-resistant evidence references."""

import hashlib
import json
import os
import re
import stat
import tempfile
import uuid
from datetime import datetime
from pathlib import Path, PureWindowsPath


def require(condition, message):
    if not condition:
        raise ValueError(message)


def statement(value, field):
    require(isinstance(value, str) and value.strip(), f"Supply {field}.")
    return value.strip()


def mapping(value, field):
    require(isinstance(value, dict), f"Expected an object for {field}.")
    return value


def checksum(data):
    return hashlib.sha256(data).hexdigest()


def checked_path(base, path):
    """Check lexical containment and every component before opening a file."""
    require(path.is_relative_to(base), f"Path is outside its permitted directory: {path}")
    current = base
    for part in ("", *path.relative_to(base).parts):
        current /= part
        info = current.lstat()
        require(
            not stat.S_ISLNK(info.st_mode)
            and not getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT,
            f"Links and reparse points are forbidden in proof paths: {current}",
        )
    return path


def relative_components(name):
    require(isinstance(name, str), "Expected a topic-relative filename.")
    parts = name.split("/")
    require(all(
        part and not re.search(r'[<>:"\\|?*\x00-\x1f]', part)
        and part.rstrip(" .") == part and not PureWindowsPath(part).is_reserved()
        for part in parts
    ), f"Unsafe topic-relative filename: {name!r}")
    return parts


def file_at(folder, name, prefix=None):
    parts = relative_components(name)
    if prefix:
        require(len(parts) >= 2 and parts[0] == prefix, f"Keep inputs under {prefix}/: {name}")
    path = checked_path(folder, folder.joinpath(*parts))
    info = path.stat()
    require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1, f"Expected a local regular file: {name}")
    return path


def unique_fields(pairs):
    fields = dict(pairs)
    require(len(fields) == len(pairs), "Duplicate field in proof data.")
    return fields


def read_json(path):
    data = path.read_bytes()
    return mapping(json.loads(data.decode("utf-8"), object_pairs_hook=unique_fields), str(path)), checksum(data)


def required_record(folder, name, missing):
    try:
        return read_json(file_at(folder, name))
    except FileNotFoundError:
        raise FileNotFoundError(missing) from None


def write(folder, name, data):
    directory = folder / "verification"
    directory.mkdir(exist_ok=True, mode=0o700)
    checked_path(folder, directory)
    path = directory / name
    handle, filename = tempfile.mkstemp(dir=directory)
    temporary = Path(filename)
    try:
        with os.fdopen(handle, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        try:
            os.link(temporary, path)
        except FileExistsError:
            require(file_at(folder, f"verification/{name}").read_bytes() == data,
                    f"Proof already exists with different contents: {path}. Run a new check.")
    finally:
        temporary.unlink()


def timestamp(receipt, field):
    time = datetime.fromisoformat(statement(receipt.get(field), f"receipt {field} time"))
    require(time.utcoffset() is not None, f"Receipt {field} time needs a time zone.")
    return time.timestamp()


def current_receipt(folder, case, fingerprint, source_hashes, *, integrated=False):
    path = f"integration/{case}.json" if integrated else f"{case}.json"
    missing = (f"Repeat check and attest with --integrated for {case} after ticket acceptance."
               if integrated else f"No receipt for {case}. Run check for this example first.")
    receipt, digest = required_record(folder, path, missing)
    require(
        receipt.get("case") == case and receipt.get("brief") == fingerprint
        and receipt.get("cwd") == str(Path.cwd())
        and type(receipt.get("exit")) is int and receipt["exit"] == 0,
        f"{case} needs a current successful command receipt from this project.",
    )
    run = receipt.get("run")
    require(isinstance(run, str) and re.fullmatch(r"[0-9a-f-]{32,36}", run),
            f"{case} needs a receipt with a fresh run identifier. Run the check again.")
    run_id = uuid.UUID(run)
    require(run in (str(run_id), run_id.hex), f"Invalid check run identifier for {case}.")
    require(timestamp(receipt, "finished") >= timestamp(receipt, "started"),
            f"{case} has invalid receipt times.")
    command = receipt.get("command")
    require(isinstance(command, list) and command and all(isinstance(arg, str) for arg in command),
            f"{case} has no recorded command.")
    watched = mapping(receipt.get("sources"), "receipt sources")
    root = Path.cwd().resolve()
    watches_project_file = False
    for name in watched:
        if name.startswith(("repo:", "worktree:")):
            locator = re.fullmatch(r"(?:repo|worktree:[^:]+):([A-Za-z0-9_.-]+):(.+)", name)
            require(locator, f"Invalid registered repository source: {name}")
            parts = relative_components(locator[2])
            require(all(part.casefold() != ".lens" for part in parts),
                    f"Cannot watch private Lens records through a repository pointer: {name}")
            # The source resolver owns registry and filesystem checks for these locators.
            watches_project_file = True
            continue
        candidate = Path(name)
        parts = candidate.parts[1:] if candidate.is_absolute() else candidate.parts
        require(not candidate.drive or candidate.is_absolute(), f"Unsafe source path: {name}")
        require(not any(part == ".." or ":" in part for part in parts),
                f"Unsafe source path: {name}")
        path = checked_path(root, candidate if candidate.is_absolute() else root / candidate)
        require(path.is_file() and path.stat().st_nlink == 1, f"Expected an unlinked source file: {name}")
        watches_project_file |= all(part.casefold() != ".lens" for part in path.relative_to(root).parts)
    require(watches_project_file and source_hashes(folder, watched) == watched,
            f"{case} needs current fingerprints of the project source used by the command.")
    return receipt, digest


def artifact(folder, descriptor, started):
    descriptor = mapping(descriptor, "artifact")
    name = descriptor.get("path")
    path = file_at(folder, name, "evidence")
    with path.open("rb") as stream:
        info = os.fstat(stream.fileno())
        # Windows filesystem timestamps can lag the process wall clock by one timer tick.
        tolerance = 0.020 if os.name == "nt" else 0.001
        require(info.st_size > 0 and info.st_mtime + tolerance >= started,
                f"Evidence is empty or predates its run: {name}")
        actual = hashlib.file_digest(stream, "sha256").hexdigest()
    require(actual == descriptor.get("sha256"), f"Evidence bytes changed or could not be verified: {name}")
    return path


def transcript(path, run, sha256):
    require(path.suffix.lower() in {".txt", ".log", ".md"}, "Use a UTF-8 text capture.")
    data = path.read_bytes()
    require(checksum(data) == sha256, f"Evidence bytes changed while reading: {path.name}")
    text = data.decode("utf-8").replace("\r\n", "\n")
    markers = re.findall(r"^LENS_PROOF_RUN=([^\n]+)$", text, re.MULTILINE)
    require(markers == [run], f"{path.name} must contain the exact current run marker on its own line.")
    lines = captured_lines(text)
    require(lines, f"{path.name} contains no captured outcome.")
    return lines


def captured_lines(text):
    return [line.strip() for line in text.splitlines()
            if line.strip() and not line.startswith("LENS_PROOF_RUN=")]


def scope(folder, plan, fingerprint):
    project = Path.cwd().resolve()
    parts = folder.relative_to(project).parts
    require(len(parts) in (2, 4) and parts[0] == ".lens", "Expected a local Lens topic or journey.")
    journey = plan.get("journey")
    topic = parts[1]
    if journey is None:
        require(len(parts) == 2, "Expected topic-local proof.")
        return dict(topic=topic, project=str(project), brief=fingerprint,
                    journey=topic, revision=fingerprint)
    require(parts[2:] == ("journeys", journey["id"]), "Expected proof under the approved journey.")
    return dict(topic=topic, project=str(project), brief=fingerprint,
                journey=journey["id"], revision=journey["revision"])


def validate_observation(folder, data, receipt):
    require(data.get("run") == receipt["run"], "Observation belongs to another check run.")
    for field in ("observer", "entry", "outcome", "downstream"):
        statement(data.get(field), f"observed {field}")
    evidence = artifact(folder, data.get("capture"), timestamp(receipt, "started"))
    observed_lines = transcript(evidence, receipt["run"], data["capture"]["sha256"])
    output = receipt.get("output")
    require(isinstance(output, str), "Malformed receipt output.")
    require(observed_lines != captured_lines(output),
            "Capture independent readback or the actual interaction. Command stdout alone cannot establish the outcome.")
    supporting = data.get("supporting", [])
    require(isinstance(supporting, list), "Supporting evidence must be a list.")
    for descriptor in supporting:
        artifact(folder, descriptor, timestamp(receipt, "started"))


def encoded(record):
    return (json.dumps(record, indent=2, ensure_ascii=False, sort_keys=True) + "\n").encode("utf-8")


def observation_name(case, receipt):
    return f"{case}-{receipt['run']}.json"


def mp4_boxes(stream, size):
    """Read top-level box headers without loading the recording."""
    boxes = {}
    while stream.tell() < size:
        start = stream.tell()
        header = stream.read(8)
        require(len(header) == 8, "Truncated MP4 recording.")
        length = int.from_bytes(header[:4], "big")
        if length == 0:
            length = size - start
        elif length == 1:
            length = int.from_bytes(stream.read(8), "big")
        overhead = stream.tell() - start
        require(overhead <= length <= size - start, "Invalid or truncated MP4 recording.")
        tag = header[4:8]
        boxes[tag] = max(boxes.get(tag, 0), length - overhead)
        stream.seek(start + length)
    return boxes


def recording(folder, data, kind, primary):
    require(kind in {"video", "transcript"}, "Approved recording must be video or transcript.")
    require(data.get("kind") == kind, f"This brief requires a {kind} recording.")
    require(data.get("run") == primary["run"], "Recording belongs to another journey run.")
    path = artifact(folder, data, timestamp(primary, "started"))
    if kind == "transcript":
        lines = transcript(path, primary["run"], data["sha256"])
        require(lines != captured_lines(primary["output"]),
                "Supply the full observed journey. Command stdout alone cannot establish the outcome.")
        return
    require(re.fullmatch(r"\d{2,}:[0-5]\d:[0-5]\d(?:\.\d+)?", statement(data.get("marker_at"), "video marker time")),
            "Give the playback time for the visible run marker (HH:MM:SS).")
    with path.open("rb") as stream:
        if path.suffix.lower() == ".mp4":
            boxes = mp4_boxes(stream, os.fstat(stream.fileno()).st_size)
            require(boxes.get(b"ftyp", 0) >= 8 and boxes.get(b"moov", 0) and boxes.get(b"mdat", 0),
                    "MP4 recording has no complete format, movie, or media data.")
        else:
            header = stream.read(256)
            require(path.suffix.lower() == ".webm" and header.startswith(b"\x1a\x45\xdf\xa3")
                    and b"webm" in header and b"\x18\x53\x80\x67" in header,
                    "Use an MP4 or WebM recording.")


def verify_review(folder, plan, review, receipts, observed, final_key):
    reviewer = statement(review.get("reviewer"), "independent reviewer")
    require(all(reviewer.casefold() != row["data"]["observer"].strip().casefold()
                for row in observed.values()), "Reviewer and case observers must be different.")
    if "delivery" in plan:
        for case, receipt in receipts.items():
            original = receipt
            if len(plan["delivery"]["tickets"]) > 1:
                original, _ = read_json(file_at(folder, f"{case}.json"))
            require(reviewer.casefold() != original["pstack"]["implementer"].strip().casefold(),
                    "Choose a reviewer independent of implementation.")
    checks = mapping(review.get("checks"), "reviewed cases")
    require(checks.keys() == observed.keys(), "Independent review must cover every current case.")
    for case, check in checks.items():
        check = mapping(check, f"review of {case}")
        require(check.get("observation") == observed[case]["sha256"],
                f"Independent review did not inspect the current observation for {case}.")
        statement(check.get("finding"), f"review finding for {case}")
    statement(review.get("disposition"), "resolution of review findings")
    require(review.get("accepted") is True, "Independent review has open findings.")
    statement(review.get("alignment"), "independent comparison with the approved behavior")
    journey = plan.get("journey")
    if journey is None:
        kind = mapping(plan.get("proof", {}), "approved proof settings").get("recording", "video")
    else:
        kind = journey.get("recording", "video")
        comparison = mapping(review.get("prototype"), "prototype comparison")
        require(comparison.get("path") == journey["prototype"], "Compare with the currently approved prototype.")
        with file_at(folder, journey["prototype"]).open("rb") as stream:
            require(comparison.get("sha256") == hashlib.file_digest(stream, "sha256").hexdigest(),
                    "Independent review did not inspect the current prototype.")
    primary = receipts["success" if "success" in receipts else next(iter(receipts))]
    media = mapping(review.get("recording"), "journey recording")
    recording(folder, media, kind, primary)
    statement(media.get("review"), "review of playback or transcript")
    directory = checked_path(folder, folder / "verification")
    for earlier in directory.glob("verified-*.json"):
        if earlier.stem != final_key:
            prior, _ = read_json(file_at(folder, f"verification/{earlier.name}"))
            old_recording = prior["review"]["recording"]
            if old_recording["sha256"] == media["sha256"]:
                require(prior["scope"] == scope(folder, plan, primary["brief"])
                        and old_recording["run"] == primary["run"],
                        "This recording already supports another completed proof. Capture a new journey run.")
    captures = [media]
    supporting = []
    for row in observed.values():
        captures.append(row["data"]["capture"])
        supporting.extend(row["data"].get("supporting", []))
    primary_hashes = {item["sha256"] for item in captures}
    require(len(primary_hashes) == len(captures)
            and primary_hashes.isdisjoint(item["sha256"] for item in supporting),
            "Each case capture and recording needs distinct evidence.")
    artifacts = captures + supporting
    require(len({item["path"].casefold() for item in artifacts}) == len(artifacts),
            "Use a distinct path for each evidence file.")


def render(identity, plan, observed, review):
    rows = [
        "# Verified journey",
        "",
        f"{identity['topic']} / {identity['journey']} · revision {identity['revision']}",
        "",
        "Reviewed [brief](../brief.md).",
        "",
    ]
    if "delivery" in plan:
        packet = plan["delivery"]
        rows.extend(["## PStack tickets", ""])
        for name, task in packet["tickets"].items():
            ref = packet["references"].get(name, "")
            link = f"../delivery/{packet['revision']}/tickets/{name}.md"
            rows.append(f"- [{name}](<{link}>) {ref} · {task['title']} · {', '.join(task['cases'])}")
        rows.append("")
    for case, row in observed.items():
        data = row["data"]
        rows.extend([
            f"## {case}",
            "",
            f"Expected — {plan['examples'][case]['then']}",
            f"Observation method — {plan['examples'][case]['observe']}",
            f"Observed by {data['observer']} — {data['entry']}. {data['outcome']}. {data['downstream']}",
            f"Independent finding — {review['checks'][case]['finding']}",
            "",
            f"[Observation]({row['file']}) · [Capture](<../{data['capture']['path']}>)"
            f" · Run `{data['run']}`",
            "",
        ])
    rows.extend([
        "## Independent review",
        "",
        f"{review['reviewer']} — {review['disposition']}",
        review["alignment"],
        f"[Journey recording](<../{review['recording']['path']}>) — {review['recording']['review']}",
        "",
    ])
    if review["recording"]["kind"] == "video":
        rows.append(f"Current run marker at {review['recording']['marker_at']}.")
    if "journey" in plan:
        rows.append(f"[Approved prototype](<../{review['prototype']['path']}>)")
    return "\n".join(rows).encode("utf-8")


def add_commands(actions):
    for command, help_text in (
        ("attest", "Record a case observation against its latest check receipt."),
        ("finish", "Validate the current proof and record independent acceptance."),
        ("report", "Revalidate and show the current verification report."),
        ("complete", "Revalidate current proof and print the completion marker for the harness."),
    ):
        action = actions.add_parser(command, help=help_text)
        action.set_defaults(proof_action=True)
        action.add_argument("name")
        action.add_argument("--journey", required=command == "complete")
        if command == "attest":
            action.add_argument("--integrated", action="store_true")
            action.add_argument("case")
        if command not in ("report", "complete"):
            action.add_argument("manifest")


def observed_case(folder, plan, case, fingerprint, source_hashes, dependencies=None, *, integrated=False):
    receipt, digest = current_receipt(folder, case, fingerprint, source_hashes, integrated=integrated)
    if "delivery" in plan and not integrated:
        from tickets import check_assignment
        check_assignment(folder, plan, fingerprint, case, receipt)
    if dependencies is not None:
        require(receipt.get("prerequisites", {}) == dependencies, "Ticket prerequisites changed. Repeat the check.")
    name = observation_name(case, receipt)
    action = "attest --integrated" if integrated else "attest"
    record, sha256 = required_record(folder, f"verification/{name}",
                                     f"Observe the result of {case} and use {action} for the current run.")
    require(record.get("scope") == scope(folder, plan, fingerprint) and record.get("receipt") == digest
            and record.get("check") == receipt and record.get("case") == case,
            f"{case} observation belongs to a different scope or receipt.")
    data = mapping(record.get("data"), f"{case} observation")
    validate_observation(folder, data, receipt)
    return receipt, data, sha256


def run(args, folder, plan, fingerprint, source_hashes, *, accepted=None, prerequisites=None, quiet=False):
    folder = folder.absolute()
    identity = scope(folder, plan, fingerprint)
    checked_path(Path.cwd().resolve(), folder)
    examples = plan["examples"]
    if args.action == "attest":
        case = args.case
        require(case in examples, "Unknown example for this journey.")
        data, _ = read_json(file_at(folder, args.manifest, "evidence"))
        receipt, digest = current_receipt(folder, case, fingerprint, source_hashes,
                                          integrated=getattr(args, "integrated", False))
        if "delivery" in plan and not getattr(args, "integrated", False):
            from tickets import check_assignment
            check_assignment(folder, plan, fingerprint, case, receipt)
        if prerequisites is not None:
            require(receipt.get("prerequisites", {}) == prerequisites, "Ticket prerequisites changed. Repeat the check.")
        validate_observation(folder, data, receipt)
        name = observation_name(case, receipt)
        payload = encoded(dict(scope=identity, case=case, receipt=digest, check=receipt, data=data))
        write(folder, name, payload)
        print(f"Observation {folder / 'verification' / name} SHA-256 {checksum(payload)}")
        return False

    receipts, observed = {}, {}
    require(examples, "No reviewed cases in this scope.")
    required = {name: item["digest"] for name, item in accepted.items()} if accepted else None
    for case in examples:
        receipt, data, sha256 = observed_case(folder, plan, case, fingerprint, source_hashes,
                                              required, integrated=bool(accepted))
        receipts[case] = receipt
        observed[case] = dict(data=data, sha256=sha256, file=observation_name(case, receipt))

    bindings = {case: row["sha256"] for case, row in observed.items()}
    binding = dict(scope=identity, observations=bindings)
    if accepted:
        binding["tickets"] = accepted
    key = checksum(encoded(binding))
    basename = f"verified-{key}"
    if args.action in ("report", "complete"):
        final, _ = required_record(folder, f"verification/{basename}.json",
                                   "Get an independent review of the current evidence and record it with finish.")
        require(all(final.get(k) == v for k, v in binding.items()),
                "Saved review does not match the current scope and observations.")
        review = mapping(final.get("review"), "saved review")
    else:
        review, _ = read_json(file_at(folder, args.manifest, "evidence"))
    verify_review(folder, plan, review, receipts, observed, basename)
    for case, receipt in receipts.items():
        current, _ = current_receipt(folder, case, fingerprint, source_hashes, integrated=bool(accepted))
        require(current == receipt, f"{case} changed during proof review. Inspect the latest check.")
    if accepted:
        reviewed = {k: v for ticket in accepted.values() for k, v in ticket["observations"].items()}
        for case, expected in reviewed.items():
            original, _, actual = observed_case(folder, plan, case, fingerprint, source_hashes)
            require(expected == actual and original["run"] != receipts[case]["run"],
                    "Ticket evidence changed or reused. Recheck the current board.")
            require(all(original["sources"].items() <= row["sources"].items() for row in receipts.values()),
                    "Integrated checks must cover all accepted ticket sources.")
    markdown = render(identity, plan, observed, review)
    final_bytes = encoded(dict(**binding, review=review))
    report_name = f"verified-{checksum(final_bytes)}.md"
    if args.action in ("report", "complete"):
        try:
            report = file_at(folder, f"verification/{report_name}")
        except FileNotFoundError:
            report_name = f"{basename}.md"
            report = file_at(folder, f"verification/{report_name}")
        require(report.read_bytes() == markdown,
                "The saved Markdown report differs from the verified result.")
        if args.action == "complete":
            print(f"Lens verified {identity['topic']} {identity['journey']} {report_name}")
            return False
        if not quiet:
            print(markdown.decode("utf-8"))
    else:
        # Publish the authority last. An interrupted draft's name includes the
        # exact review, so a corrected review can retry the same observations.
        write(folder, report_name, markdown)
        write(folder, f"{basename}.json", final_bytes)
    if not quiet:
        print(f"Verified {identity['journey']} revision {identity['revision']} | {folder / 'verification' / report_name}")
    return args.action == "finish"
