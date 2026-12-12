"""Check Lens delivery claims at Codex Stop using the current local proof gate."""

import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
from time import monotonic


HOME = Path(__file__).absolute().parents[4]
SLUG = r"[a-z0-9]+(?:-[a-z0-9]+)*"
PROOF = re.compile(rf"Lens verified ({SLUG}) ({SLUG}) verified-[0-9a-f]{{64}}\.md")
SCOPE = re.compile(rf"(?<![\w-])\.lens[\\/]({SLUG})[\\/]journeys[\\/]({SLUG})(?![\w-])")
WORK = r"(?:work|fix|feature|implementation|delivery|journey|ticket|task|closeout)"
TICKET = r"(?:AB#\d+|[A-Z][A-Z0-9]+-\d+)"
DELIVERY = re.compile(
    rf"^(?:I (?:have )?|I've )?(?:"
    rf"(?:completed|finished|closed|delivered|shipped|verified|implemented and verified) "
    rf"(?:{TICKET}|(?:the |this |all (?:requested )?)?{WORK})\b|implemented {TICKET}\b"
    rf"|(?:the |this |all (?:requested )?)?(?:{WORK}|{TICKET})\s*:?\s+"
    r"(?:(?:is|are|was|were|has been) )?(?:now )?(?:done|complete(?:d)?|delivered|shipped|verified|closed)\b"
    r"|(?:all done|done|completed|shipped|verified|implemented|delivered)\s*[.!]?$)",
    re.IGNORECASE,
)
OPEN_CONTEXT = re.compile(
    r"\b(?:complete|done|verified) (?:means|would mean|is (?:the next|a future) milestone|once|if)\b"
    r"|^verified .+ (?:is|are|was|were) (?:still )?(?:incomplete|open|blocked|pending)\b",
    re.IGNORECASE,
)


def local_directory(path):
    return path.is_dir() and path.resolve() == path


def local_file(path):
    return path.is_file() and path.resolve() == path


def delivery_scopes(home):
    root = home / ".lens"
    if not local_directory(root):
        return set()
    found = set()
    for topic in root.iterdir():
        journeys = topic / "journeys"
        if not re.fullmatch(SLUG, topic.name) or not local_directory(journeys):
            continue
        for journey in journeys.iterdir():
            if re.fullmatch(SLUG, journey.name) and local_directory(journey) and any(
                local_file(journey / name) for name in ("scope.json", "brief.md")
            ):
                found.add((topic.name, journey.name))
    return found


def completion_claims(message):
    fenced = None
    for raw in message.splitlines():
        line = raw.strip()
        if line.startswith(("```", "~~~")):
            fence = line[:3]
            fenced = None if fenced == fence else fenced or fence
            continue
        if fenced or line.startswith(">"):
            continue
        if line.startswith("Lens verified "):
            yield raw
            continue
        for sentence in re.split(r"(?<=[.!?])\s+", line):
            sentence = re.sub(r"^(?:[#*_-]+|\d+[.)])\s+", "", sentence).replace("**", "")
            if not sentence.endswith("?") and not OPEN_CONTEXT.search(sentence) and DELIVERY.match(sentence):
                yield sentence


def revalidate(home, topic, journey, deadline):
    script = home / ".agents/skills/lens-flow/scripts/flow.py"
    if not local_file(script):
        return ""
    uv = shutil.which("uv")

    def run(command):
        return subprocess.run([*command, str(script), "complete", topic, "--journey", journey],
                              cwd=home, capture_output=True, encoding="utf-8", errors="replace",
                              timeout=max(0.01, deadline - monotonic()))

    if uv:
        result = run([uv, "run", "--offline", "--no-project", "--python", "python", "--script"])
        # A nested uv-managed interpreter can fail to launch Python on Windows.
        if result.returncode == 2 and "Failed to spawn" in result.stderr:
            # The Windows venv launcher can report the base executable, which lacks PyYAML.
            interpreter = shutil.which("python") if sys.platform == "win32" else None
            result = run([interpreter or sys.executable, "-E", "-B"])
    else:
        result = run([sys.executable, "-E", "-B"])
    return result.stdout if result.returncode == 0 else ""


def check(home, payload):
    message = payload.get("last_assistant_message")
    cwd = payload.get("cwd")
    if payload.get("hook_event_name") != "Stop" or not isinstance(message, str) or not isinstance(cwd, str):
        return {}
    if not Path(cwd).resolve().is_relative_to(home):
        return {}
    claims = list(completion_claims(message))
    if not claims:
        return {}
    scopes = delivery_scopes(home)
    references = {scope for claim in claims for scope in SCOPE.findall(claim)}
    # Closeout paths narrow the check. Unknown paths cannot suppress an open local scope.
    relevant = scopes & references or scopes
    tokens = {line for line in claims if line.lstrip().startswith("Lens verified ")}
    if not relevant and not tokens:
        return {}

    checked = set()
    deadline = monotonic() + 25
    for line in sorted(tokens):
        token = PROOF.fullmatch(line)
        if not token or token.groups() not in relevant or monotonic() >= deadline:
            break
        topic, journey = token.groups()
        try:
            output = revalidate(home, topic, journey, deadline)
        except (OSError, subprocess.SubprocessError):
            break
        if line not in output.splitlines():
            break
        checked.add((topic, journey))
    else:
        if checked and checked == relevant and references <= scopes:
            return {}

    reason = ("Current Lens delivery proof is missing or does not match this closeout. "
              "Run the selected journey's `flow complete <topic> --journey <journey>` and include its exact "
              "Lens verified line. If proof is still missing, report the journey as open and state the blocker.")
    if not references and len(relevant) > 1:
        reason += " Identify each journey you are closing with its `.lens/<topic>/journeys/<journey>` path."
    if payload.get("stop_hook_active") is True:
        return {"systemMessage": reason}
    return {"decision": "block", "reason": reason}


def main():
    try:
        payload = json.load(sys.stdin)
        result = check(HOME, payload) if isinstance(payload, dict) else {}
    except (OSError, ValueError, RuntimeError):
        result = {"systemMessage": "Lens Stop could not check delivery proof. Check the current journey before closing it."}
    print(json.dumps(result))


if __name__ == "__main__":
    main()
