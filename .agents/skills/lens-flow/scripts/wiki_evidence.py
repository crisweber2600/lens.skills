"""Read reviewed evidence and resolve product-specific release history."""

import re

from wiki_git import REVISION, public_path


KEY = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*\Z")
FIELDS = {
    "verification": ("behavior",),
    "deployments": ("action", "environment"),
    "plans": ("description",),
    "pull_requests": ("state", "description"),
    "rules": ("intent",),
    "usage": ("description",),
    "discrepancies": ("description", "recommendation"),
}


def string(value):
    return isinstance(value, str) and bool(value.strip()) and len(value) <= 4096


def sha(value):
    return isinstance(value, str) and bool(REVISION.fullmatch(value))


def valid_event(row):
    return (
        sha(row.get("revision")) and type(row.get("sequence")) is int and row["sequence"] > 0
        and row.get("action") in {"release", "rollback"}
        and (
            "restored_revision" not in row
            or row["action"] == "rollback" and sha(row["restored_revision"])
            and row["revision"] != row["restored_revision"]
        )
    )


def evidence(data, product, repositories, warn):
    features = {}
    for kind, fields in FIELDS.items():
        rows = data.get(kind, [])
        if not isinstance(rows, list):
            warn(f"Invalid {kind} evidence.")
            continue
        for row in rows:
            if not isinstance(row, dict) or row.get("product") != product:
                continue
            repository = row.get("repository")
            feature = row.get("feature")
            if not isinstance(repository, str) or repository not in repositories:
                warn(f"Ignored {kind} evidence for an unregistered repository.")
                continue
            if not isinstance(feature, str) or not KEY.fullmatch(feature):
                warn(f"Ignored {kind} evidence with an invalid feature identifier.")
                continue
            if not all(string(row.get(field)) for field in (*fields, "source")):
                warn(f"Ignored incomplete {kind} evidence for {feature}.")
                if kind == "deployments" and row.get("environment") in (None, "production"):
                    features.setdefault((repository, feature), {})["invalid_deployment"] = True
                continue
            if kind in {"verification", "discrepancies"} and not sha(row.get("revision")):
                warn(f"Ignored {kind} evidence without a full Git revision for {feature}.")
                continue
            if kind == "verification":
                paths = row.get("paths", [])
                if not isinstance(paths, list) or not all(public_path(path) for path in paths):
                    warn(f"Ignored verification evidence with unsafe source paths for {feature}.")
                    continue
            if kind == "pull_requests" and row["state"] not in {"open", "draft", "closed", "merged"}:
                warn(f"Ignored pull request evidence with an invalid state for {feature}.")
                continue
            if kind == "rules" and row.get("approved") is not True:
                continue
            if kind == "deployments" and not valid_event(row):
                warn(f"Ignored invalid deployment evidence for {feature}.")
                if row["environment"] == "production":
                    features.setdefault((repository, feature), {})["invalid_deployment"] = True
                continue
            fields_for_row = {
                "verification": ("revision", "paths"),
                "deployments": ("revision", "sequence", "confirmed", "restored_revision"),
                "discrepancies": ("revision",),
            }.get(kind, ())
            clean = {name: row[name] for name in (*fields, "source", *fields_for_row) if name in row}
            bucket = features.setdefault((repository, feature), {}).setdefault(kind, [])
            if clean not in bucket:
                bucket.append(clean)
    return features


def resolve_release(checkout, verified, rows, previous, invalid=False):
    """Accept only unambiguous production history. Never discard a confirmed checkpoint."""
    if invalid:
        return previous, True
    events = {}
    for row in rows:
        if row["environment"] == "production":
            events.setdefault(row["sequence"], []).append(row)
    if previous and previous["sequence"] in events and events[previous["sequence"]] != [previous]:
        return previous, True
    latest = previous
    uncertain = bool(previous and (
        events.get(previous["sequence"]) != [previous] or previous["revision"] not in verified
    ))
    released = None
    for sequence, candidates in sorted(events.items()):
        if previous and sequence == previous["sequence"]:
            if previous["action"] == "release":
                released = previous["revision"]
            continue
        if latest and sequence < latest["sequence"]:
            # Earlier records provide context for a fresh reconstruction only.
            continue
        if len(candidates) != 1:
            uncertain = True
            break
        event = candidates[0]
        if event.get("confirmed") is not True or not checkout:
            uncertain = True
            break
        if event["revision"] not in verified or not checkout.contains(event["revision"]):
            uncertain = True
            break
        if event["action"] == "rollback":
            running = released
            if latest and latest["action"] == "release":
                running = latest["revision"]
            elif latest:
                running = latest.get("restored_revision")
            if running != event["revision"]:
                uncertain = True
                break
            restored = event.get("restored_revision")
            if restored and not checkout.contains(restored):
                uncertain = True
                break
            released = restored
        else:
            released = event["revision"]
        if latest is previous and uncertain:
            # A newer valid event establishes state even if an earlier source disappeared.
            uncertain = False
        latest = event
    return latest, uncertain
