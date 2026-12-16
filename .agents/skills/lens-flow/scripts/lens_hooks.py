"""Install static Lens guidance in the Home Repo. Never execute or approve hooks."""

import json
import os
from pathlib import Path
import stat
import tempfile
import tomllib

from registration import encode, local, move_new, require, unique_fields


SKILL = ".agents/skills/lens-flow/SKILL.md"
FILE = ".codex/hooks.json"
START, END = "<!-- lens-flow:start -->", "<!-- lens-flow:end -->"
BLOCK = f"""{START}
## Lens Flow

For every request in this Home Repo, follow [Lens Flow]({SKILL}) even when the user does not name a skill.
Use the installed Setup Lens for onboarding and Lens Refresh for wiki maintenance.
Keep the selected product and topic separate from other work. Follow the current stage, approvals and verification rules.
{END}"""
CONTEXT = {
    "SessionStart": f"Follow Lens Flow in this Home Repo. Read {SKILL} from the project root. "
                    "Use local skills and resume only the relevant product and topic.",
    "UserPromptSubmit": f"Apply {SKILL} to this request. Honor the current Lens stage, approvals and verification.",
}
EVENTS = (*CONTEXT, "Stop")


def handler(event):
    if event == "Stop":
        relative = (Path(SKILL).parent / "scripts/lens_stop.py").as_posix()
        # Locate only the current Git root, including linked Git worktrees.
        code = ("import pathlib,runpy;cwd=pathlib.Path.cwd().resolve();"
                "home=next((p for p in (cwd,*cwd.parents) if (p/'.git').exists()),None);"
                f"script=home/'{relative}' if home else None;"
                "runpy.run_path(str(script),run_name='__main__') if script and script.is_file() "
                "and script.resolve()==script and (home/'.codex/hooks.json').is_file() else print('{}')")
        command = f'-I -S -c "{code}"'
        return {"type": "command", "command": "python3 " + command, "commandWindows": "python " + command,
                "timeout": 30, "statusMessage": "Lens Flow Stop"}
    # A fixed message works from subdirectories and never interpolates a prompt or checkout path.
    command = f'-I -S -c "print({CONTEXT[event]!r})"'
    return {"type": "command", "command": "python3 " + command, "commandWindows": "python " + command,
            "timeout": 5, "statusMessage": "Lens Flow " + event}


def instructions(raw):
    text = raw.decode("utf-8-sig")
    require("\0" not in text, "Expected UTF-8 project instructions.")
    if START in text or END in text:
        require(text.count(START) == text.count(END) == 1 and BLOCK in text.replace("\r\n", "\n"),
                "Preserved an edited or duplicate Lens instruction block.")
        return raw
    newline = "\r\n" if "\r\n" in text else "\n"
    gap = "" if not text else "\n" if text.endswith("\n") else "\n\n"
    return raw + (gap + BLOCK + "\n").replace("\n", newline).encode("utf-8")


def invalid_number(_):
    raise ValueError("Invalid number in Codex hooks.")


def toml_value(value):
    # Codex translates MCP inputs from JSON into its TOML configuration.
    if isinstance(value, dict):
        return all(map(toml_value, value.values()))
    if isinstance(value, list):
        return all(map(toml_value, value))
    if isinstance(value, int):
        return -(2**63) <= value < 2**63
    return value is not None


def validate_handler(event, item):
    require(isinstance(item, dict), f"Invalid {event} handler.")
    kind = item.get("type")
    require(kind in ("command", "mcp_tool"), f"Unrecognized {event} handler.")
    fields = ("command",) if kind == "command" else ("server", "tool")
    for field in fields:
        require(isinstance(item.get(field), str) and item[field].strip(), f"Missing or invalid {event} {field}.")
    if kind == "command":
        require(isinstance(item.get("async", False), bool), f"Invalid {event} async option.")
        require(not {"commandWindows", "command_windows"} <= item.keys(), f"Duplicate {event} Windows command.")
        windows = item.get("commandWindows", item.get("command_windows"))
        require(windows is None or isinstance(windows, str), f"Invalid {event} Windows command.")
    elif "input" in item:
        require(isinstance(item["input"], dict) and toml_value(item["input"]), f"Invalid {event} MCP input.")
    require(item.get("statusMessage") is None or isinstance(item["statusMessage"], str), f"Invalid {event} status.")
    for field in ("timeout", "additionalContextLimit"):
        value = item.get(field)
        require(value is None or (type(value) is int and 0 <= value < 2**64), f"Invalid {event} {field}.")


def validate_groups(hooks):
    # One malformed handler can prevent Codex from loading every event in the file.
    require(isinstance(hooks, dict), "Expected a Codex hooks map.")
    for event, groups in hooks.items():
        require(isinstance(groups, list), f"Expected a list for {event}.")
        for group in groups:
            require(isinstance(group, dict) and isinstance(group.get("hooks"), list)
                    and (group.get("matcher") is None or isinstance(group["matcher"], str)), f"Invalid {event} group.")
            for item in group["hooks"]:
                validate_handler(event, item)


def merge(raw):
    data = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=unique_fields,
                      parse_constant=invalid_number) if raw is not None else {}
    require(isinstance(data, dict), "Expected a Codex hooks object.")
    require(data.keys() <= {"description", "hooks"}, "Unexpected field in Codex hooks file.")
    require(data.get("description") is None or isinstance(data["description"], str), "Invalid hook description.")
    hooks = data.setdefault("hooks", {})
    validate_groups(hooks)
    changed = False
    for event in EVENTS:
        expected = handler(event)
        groups = hooks.setdefault(event, [])
        matches = [(group, item) for group in groups for item in group["hooks"]
                   if any(item.get(key) == expected[key] for key in ("statusMessage", "command", "commandWindows"))]
        if matches:
            require(len(matches) == 1 and matches[0][1] == expected and "matcher" not in matches[0][0],
                    f"Preserved an edited, filtered or duplicate Lens {event} hook.")
        else:
            groups.append({"hooks": [expected]})
            changed = True
    return encode(data) if changed else raw


def read(path):
    path = local(path)
    return path.read_bytes() if path.exists() else None


def publish(path, before, after, previous):
    local(path.parent).mkdir(exist_ok=True)
    fd, name = tempfile.mkstemp(dir=path.parent)
    temporary = Path(name)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(after)
            stream.flush()
            os.fsync(stream.fileno())
        require(read(path) == before, "Project file changed during setup. Review the edit and retry.")
        if before is None:
            move_new(temporary, path)
        else:
            temporary.chmod(stat.S_IMODE(path.stat().st_mode))
            # An editor can save between the read and rename despite the setup lock.
            os.rename(path, previous)
            try:
                require(read(previous) == before, "Preserved a concurrent edit. Review the change and retry.")
                move_new(temporary, path)
            except Exception:
                if not path.exists():
                    move_new(previous, path)
                raise
            require(read(previous) == before, f"Concurrent edit preserved in .lens/.setup/{previous.name}.")
            previous.unlink()
        require(read(path) == after, "Could not confirm the saved project file.")
    finally:
        temporary.unlink(missing_ok=True)


def check_devin_home(home):
    """Reject global settings before even creating the project setup lock."""
    profile = Path.home().resolve()
    settings = {profile / ".devin", profile / ".config/devin", profile / ".codex"}
    for key in ("XDG_CONFIG_HOME", "APPDATA"):
        if folder := os.environ.get(key):
            settings.add(Path(folder) / "devin")
    if folder := os.environ.get("CODEX_HOME"):
        settings.add(Path(folder))
    require(home != profile and not any(home.is_relative_to(root.resolve()) for root in settings),
            "Choose a project outside the user profile root and global agent settings.")


def _codex_limit(home, warnings):
    directory = local(home / ".codex")
    profile = Path.home().resolve()
    settings = {(profile / ".codex").resolve(), Path(os.environ.get("CODEX_HOME") or profile / ".codex").resolve()}
    require(home != profile and all(not home.is_relative_to(root) and directory != root for root in settings),
            "Choose a project outside the user profile root and global Codex settings.")

    limit = 32768
    try:
        raw = read(directory / "config.toml") or b""
        config = tomllib.loads(raw.decode("utf-8-sig"))
        features = config.get("features", {})
        if isinstance(features, dict) and features.get("hooks", features.get("codex_hooks")) is False:
            warnings.append("Project configuration disables Codex hooks. Preserved that setting.")
        if "project_doc_max_bytes" in config:
            size = config["project_doc_max_bytes"]
            require(type(size) is int and size >= 0, "Expected a nonnegative project_doc_max_bytes.")
            limit = size
    except (ValueError, RuntimeError, OSError) as exc:
        warnings.append(f".codex/config.toml — {exc}")
    return limit


def project_hooks(home, *, install=False, harness="codex"):
    """Run updates under the setup writer lock. Readback does not grant runtime trust."""
    require(harness in ("codex", "devin"), "Unknown setup harness.")
    warnings = []
    if harness == "devin":
        result = {"status": "incomplete", "harness": "devin", "file": "AGENTS.md", "events": [],
                  "verification": "Check delivery manually with flow complete. No Devin hooks installed.",
                  "warnings": warnings}
        files = ("AGENTS.md",)
        truncated = "Lens would be truncated. Keep the Lens block within the first 16384 bytes of AGENTS.md."
        repair = "--harness devin hooks-install"
    else:
        result = {"status": "incomplete", "file": FILE, "events": list(EVENTS),
                  "trust": "Review project hooks in Codex Settings > Hooks or /hooks.", "warnings": warnings}
        files = ("AGENTS.md", "AGENTS.override.md", FILE)
        truncated = "Lens would be truncated. Shorten the instructions or adjust project_doc_max_bytes."
        repair = "hooks-install"
    try:
        require(local(home / SKILL).is_file(), "Install Lens in this Home Repo before configuring hooks.")
        if harness == "devin":
            check_devin_home(home)
            limit = 16384
        else:
            limit = _codex_limit(home, warnings)
    except (ValueError, RuntimeError, OSError) as exc:
        warnings.append(str(exc))
        return result

    for relative in files:
        try:
            path = home / relative
            previous = local(home / ".lens/.setup" / ("lens-" + path.name + ".previous"))
            require(not previous.exists(), f"Review the interrupted update in .lens/.setup/{previous.name} first.")
            before = read(path)
            if relative == "AGENTS.override.md" and not (before or b"").strip():
                continue
            after = merge(before) if relative == FILE else instructions(before or b"")
            if relative != FILE:
                require(END.encode() in after[:limit], truncated)
            if before != after:
                require(install, f"Lens guidance is missing. Run {repair}.")
                publish(path, before, after, previous)
        except (ValueError, RuntimeError, OSError) as exc:
            warnings.append(f"{relative} — {exc}")

    if not warnings:
        result["status"] = "configured"
    return result
