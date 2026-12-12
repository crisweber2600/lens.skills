"""Prepare the Aspire CLI and project-local workflow skills for a Lens Home Repo."""

import os
import re
import shutil
import stat
import subprocess
import tempfile
from pathlib import Path
from urllib.request import urlopen
from zipfile import BadZipFile, ZipFile

SKILLS = (
    "aspire", "aspire-init", "aspire-orchestration", "aspire-monitoring",
    "aspire-deployment", "aspireify",
)
OPTIONAL_SKILLS = ("aspire-project-v2-migration", "aspire-terminals")
ASPIREIFY_GUIDES = ("references/apphost-wiring.md", "references/scan-and-propose.md",
                    "references/validation.md")
SKILL_DIR = Path(".agents", "skills")
ASPIRE_NAME = "aspire.exe" if os.name == "nt" else "aspire"
# The official Aspire 17 marketplace source, pinned for a repeatable installation.
SKILLS_RELEASE = "https://codeload.github.com/microsoft/aspire-skills/zip/refs/tags/v0.0.6"


def _environment(profile, excluded=()):
    profile.mkdir(exist_ok=True)
    environment = os.environ.copy()
    for name in ("HOME", "USERPROFILE", "APPDATA", "LOCALAPPDATA", "DOTNET_CLI_HOME",
                 "XDG_CONFIG_HOME", "XDG_CACHE_HOME", "XDG_DATA_HOME", "XDG_STATE_HOME",
                 "CODEX_HOME", "CLAUDE_CONFIG_DIR", "TEMP", "TMP", "TMPDIR"):
        environment[name] = str(profile)
    environment.update(
        ASPIRE_HOME=str(profile / ".aspire"),
        ASPIRE_CLI_TELEMETRY_OPTOUT="true",
        DOTNET_CLI_TELEMETRY_OPTOUT="true",
        GIT_CONFIG_NOSYSTEM="1",
        GIT_CONFIG_GLOBAL=os.devnull,
        GIT_TERMINAL_PROMPT="0",
        GIT_CEILING_DIRECTORIES=str(profile.parent),
    )
    environment["PATH"] = os.pathsep.join(
        entry for entry in os.get_exec_path()
        if Path(entry).is_absolute() and not any(Path(entry).resolve().is_relative_to(root) for root in excluded)
    )
    return environment


def _command(arguments, folder, environment, timeout=120):
    return subprocess.run(
        list(map(str, arguments)), cwd=folder, env=environment, timeout=timeout,
        stdin=subprocess.DEVNULL, capture_output=True, text=True, encoding="utf-8",
        errors="replace", check=False,
    )


def _version(cli, folder):
    try:
        result = _command([_isolated_cli(cli, folder), "--version"], folder,
                          _environment(folder / "profile"), timeout=15)
    except (OSError, subprocess.TimeoutExpired):
        return False
    return result.returncode == 0 and bool(re.search(r"(?m)^\d+\.\d+\.\d+(?:[-+][\w.+-]+)?\s*$", result.stdout.strip()))


def _tool_paths(name, excluded):
    for entry in os.get_exec_path():
        directory = Path(entry)
        if directory.is_absolute():
            candidate = directory / name
            if candidate.is_file() and not any(candidate.resolve().is_relative_to(root) for root in excluded):
                yield candidate


def _isolated_cli(cli, folder):
    binary = cli.resolve()
    if not (binary.parent / ".aspire-install.json").is_file():
        return cli
    # Script installs use a sidecar next to the executable that takes priority
    # over ASPIRE_HOME. Copy the native executable without the install sidecar.
    isolated = folder / "bin"
    isolated.mkdir(exist_ok=True)
    for name in (ASPIRE_NAME, "libsodium.dll", "libsodium.so", "libsodium.dylib", "Aspire.TypeSystem.xml"):
        source = binary if name == ASPIRE_NAME else binary.parent / name
        destination = isolated / name
        if source.is_file() and not destination.is_file():
            shutil.copy2(source, destination)
    return isolated / ASPIRE_NAME


def find_cli(*, exclude=None):
    """Return the path of a working installed CLI, ignoring checkout-local paths."""
    excluded = {Path.cwd().resolve(), Path(__file__).resolve().parents[4]}
    if exclude is not None:
        excluded.add(Path(exclude).resolve())
    profile = Path.home()
    candidates = [profile / ".aspire/bin" / ASPIRE_NAME, profile / ".dotnet/tools" / ASPIRE_NAME]
    candidates.extend(_tool_paths(ASPIRE_NAME, excluded))
    if os.name == "nt":
        # npm exposes a batch shim on Windows. Probe its official native
        # package directly so discovery does not invoke a shell.
        for shim in _tool_paths("aspire.cmd", excluded):
            packages = shim.parent / "node_modules/@microsoft"
            for arch in ("x64", "arm64"):
                candidates.append(packages / f"aspire-cli-win-{arch}" / "bin" / ASPIRE_NAME)
    for candidate in dict.fromkeys(candidates):
        if candidate.is_file() and not any(candidate.resolve().is_relative_to(root) for root in excluded):
            with tempfile.TemporaryDirectory(prefix="lens-aspire-probe-") as temporary:
                folder = Path(temporary)
                if _version(candidate, folder):
                    return candidate
    return None


def _download(url, destination):
    limit = 20 * 1024 * 1024
    with urlopen(url, timeout=45) as response:
        content = response.read(limit + 1)
    if len(content) > limit:
        raise RuntimeError("Aspire download exceeds the supported size.")
    destination.write_bytes(content)


def _check(result, action):
    if result.returncode:
        detail = (result.stderr.strip() or result.stdout.strip())[-600:]
        raise RuntimeError(f"{action} failed (exit {result.returncode}). {detail}")


def _install_cli(folder, destination, excluded):
    if os.path.lexists(destination / ASPIRE_NAME):
        raise RuntimeError("The existing Aspire CLI could not be verified. Repair its installation first.")
    env = _environment(folder / "profile", excluded)
    if os.name == "nt":
        powershell = next(_tool_paths("pwsh.exe", excluded), None)
        if powershell is None:
            powershell = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
        script = folder / "aspire-install.ps1"
        _download("https://aspire.dev/install.ps1", script)
        arguments = [powershell, "-NoProfile", "-NonInteractive", "-File", script,
                     "-InstallPath", destination, "-SkipPath"]
        if re.search(r"\[switch\]\s*\$SkipCompletions\b", script.read_text(encoding="utf-8"), re.I):
            arguments.append("-SkipCompletions")
    else:
        bash = next(_tool_paths("bash", excluded), None)
        if bash is None:
            raise RuntimeError("The Aspire CLI installer requires Bash.")
        script = folder / "aspire-install.sh"
        _download("https://aspire.dev/install.sh", script)
        arguments = [bash, script, "--install-path", destination, "--skip-path"]
        if "--skip-completions)" in script.read_text(encoding="utf-8"):
            arguments.append("--skip-completions")
    result = _command(arguments, folder, env, 240)
    _check(result, "Aspire CLI installation")
    cli = destination / ASPIRE_NAME
    if not cli.is_file() or not _version(cli, folder):
        raise RuntimeError("The Aspire CLI installer did not produce a working CLI.")
    return cli


def _copy_release(folder):
    archive = folder / "aspire-skills.zip"
    _download(SKILLS_RELEASE, archive)
    target = folder / "skills"
    accepted = {*SKILLS, *OPTIONAL_SKILLS}
    with ZipFile(archive) as release:
        for member in release.infolist():
            _, *parts = member.filename.split("/")
            if member.is_dir() or len(parts) < 3 or parts[0] != "skills" or parts[1] not in accepted:
                continue
            if parts[2] == "evals":
                continue
            if stat.S_ISLNK(member.external_attr >> 16) or any(
                not re.fullmatch(r"[A-Za-z0-9_.-]+", part) or part in {".", ".."} for part in parts
            ):
                raise RuntimeError("The Aspire skill release contains an unsafe path.")
            destination = target.joinpath(*parts[1:])
            destination.parent.mkdir(parents=True, exist_ok=True)
            with release.open(member) as source, destination.open("xb") as output:
                shutil.copyfileobj(source, output)
    return target


def _agent_init(cli, folder, excluded):
    workspace = folder / "workspace"
    workspace.mkdir()
    env = _environment(folder / "profile", excluded)
    command = [_isolated_cli(cli, folder), "agent", "init"]
    help_result = _command([*command, "--help"], workspace, env)
    if help_result.returncode:
        return None, "The Aspire CLI does not expose a supported agent init command."
    flags = set(re.findall(r"--[a-z-]+", help_result.stdout))
    if {"--skill-locations", "--skills", "--workspace-root", "--non-interactive"} <= flags:
        # Legacy Aspire's Standard destination also writes to the OS user profile.
        # Its GitHub skill location is explicitly workspace-only.
        _check(_command([*command, "--workspace-root", workspace, "--non-interactive",
                         "--skill-locations", "github", "--skills", ",".join(SKILLS)], workspace, env),
               "Aspire agent init")
        return workspace / ".github/skills", "Aspire agent init staged the workflow skills."
    if {"--agents", "--scope", "--skills", "--non-interactive"} <= flags:
        # Aspire 17's project configuration targets Copilot, Claude Code, and OpenCode.
        # Codex reads the workflow skills directly from the official marketplace source.
        _check(_command([*command, "--agents", "none", "--scope", "project",
                         "--skills", "aspire", "--non-interactive"], workspace, env),
               "Aspire agent init")
        return _copy_release(folder), "Aspire agent init ran in project scope. Codex skills came from the official Aspire skills release."
    return None, "This Aspire CLI uses an unsupported agent init interface."


def _is_link(path):
    info = path.lstat()
    return stat.S_ISLNK(info.st_mode) or bool(getattr(info, "st_file_attributes", 0) & 0x400)


def _real_directory(path):
    path.mkdir(exist_ok=True)
    if _is_link(path) or not path.is_dir():
        raise RuntimeError(f"Expected a local directory at {path}.")


def _aspireify_body(text):
    # Setup runs without a YAML dependency. Recognize the official top-level name field.
    parts = re.split(r"(?m)^---[ \t]*$", text, maxsplit=2)
    if len(parts) != 3 or parts[0]:
        return ""
    names = re.findall(r"(?m)^name[ \t]*:(.*)$", parts[1])
    if len(names) != 1 or not re.fullmatch(r"""[ \t]+(["']?)aspireify\1(?:[ \t]+#.*)?[ \t]*""", names[0]):
        return ""
    body = parts[2]
    if not any(line.strip() and not line.lstrip().startswith("#") for line in body.splitlines()):
        return ""
    return body


def _complete_skill(path):
    try:
        if _is_link(path) or not path.is_dir():
            return False
        skill_file = path / "SKILL.md"
        if _is_link(skill_file) or not skill_file.is_file():
            return False
        text = skill_file.read_text("utf-8-sig")
        is_aspireify = path.name == "aspireify"
        link = r"\]\(\s*(<[^>\r\n]+>|[^\s)]+)"
        if is_aspireify:
            text = _aspireify_body(text)
            # A truncated wiring link cannot establish that the workflow is usable.
            link += r"""(?:\s+(?:"[^"]*"|'[^']*'|\([^)]*\)))?\s*\)"""
        if not text.strip():
            return False
        # An interrupted copy may have the entry point but none of its local references.
        assets = set()
        for destination in re.findall(link, text):
            name = destination.strip("<>").partition("#")[0].removeprefix("./")
            if name.startswith(("references/", "scripts/", "assets/")):
                assets.add(name)
        if is_aspireify:
            if "references/apphost-wiring.md" not in assets:
                return False
            assets.update(ASPIREIFY_GUIDES)
        for name in assets:
            asset = path
            for part in name.split("/"):
                if not re.fullmatch(r"[\w. -]+", part) or part.endswith((".", " ")):
                    return False
                asset = asset / part
                if _is_link(asset):
                    return False
            if not asset.is_file() or asset.stat().st_size == 0:
                return False
            if is_aspireify and name in ASPIREIFY_GUIDES and not asset.read_text("utf-8-sig").strip():
                return False
    except (OSError, UnicodeDecodeError):
        return False
    return True


def aspireify_available(home):
    """Check only the Home Repo's Aspireify skill, even when offline."""
    home = Path(home)
    try:
        for parent in (home, home / SKILL_DIR.parent, home / SKILL_DIR):
            if _is_link(parent) or not parent.is_dir():
                return False
        return _complete_skill(home / SKILL_DIR / "aspireify")
    except OSError:
        return False


def _publish(home, source, added, preserved):
    candidates = sorted(source.iterdir()) if source.is_dir() and not _is_link(source) else []
    skills = [skill for skill in candidates if skill.name in {*SKILLS, *OPTIONAL_SKILLS} and
              _complete_skill(skill)]
    missing = set(SKILLS).difference(skill.name for skill in skills)
    if missing:
        raise RuntimeError("Aspire setup did not produce the expected workflow skills. "
                           f"Check {', '.join(sorted(missing))} for missing or incomplete files.")
    for skill in skills:
        if any(_is_link(asset) for asset in skill.rglob("*")):
            raise RuntimeError(f"The staged Aspire skill contains a link at {skill.name}.")

    _real_directory(home / SKILL_DIR.parent)
    target = home / SKILL_DIR
    _real_directory(target)
    incomplete = []
    for skill in skills:
        destination = target / skill.name
        relative = (SKILL_DIR / skill.name).as_posix()
        try:
            destination.mkdir()
        except FileExistsError:
            preserved.append(relative)
            if not _complete_skill(destination):
                incomplete.append(relative)
            continue
        try:
            shutil.copytree(skill, destination, dirs_exist_ok=True)
        except OSError:
            shutil.rmtree(destination)
            raise
        added.append(relative)
    if incomplete:
        raise RuntimeError("Existing Aspire skill locations are incomplete: " + ", ".join(incomplete))


def run(home):
    """Install Aspire if needed and set up workflow skills within the Home Repo."""
    home = Path(home).resolve()
    result = {"status": "error", "cli": None, "cli_installed": False,
              "added": [], "preserved": [], "message": ""}
    try:
        if not home.is_dir():
            raise RuntimeError("Aspire setup requires an existing Home Repo directory.")
        cli = find_cli(exclude=home)
        with tempfile.TemporaryDirectory(prefix="lens-aspire-") as temporary:
            folder = Path(temporary)
            if cli is None:
                cli = _install_cli(folder, Path.home() / ".aspire/bin", {home, Path.cwd().resolve()})
                result["cli_installed"] = True
            result["cli"] = str(cli)
            source, message = _agent_init(cli, folder, {home, Path.cwd().resolve()})
            result["message"] = message
            if source is None:
                result["status"] = "unsupported"
            else:
                _publish(home, source, result["added"], result["preserved"])
                result["status"] = "ready"
    except (OSError, ValueError, RuntimeError, subprocess.TimeoutExpired, BadZipFile) as error:
        result["message"] = str(error)
    return result
