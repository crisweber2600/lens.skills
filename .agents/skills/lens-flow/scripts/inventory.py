"""Read-only discovery of local Git checkouts within a selected folder."""

import hashlib
import json
import os
import re
import shutil
import stat
import subprocess
from collections import Counter
from pathlib import Path, PurePosixPath, PureWindowsPath
from urllib.parse import urlsplit


BUILD_DIRECTORIES = {"bin", "build", "dist", "obj", "out", "target"}
SKIP_DIRECTORIES = {"__pycache__", "node_modules", "vendor", "venv"}
WORKSPACE_DIRECTORIES = {
    "archive", "archives", "experiment", "experiments", "sandbox", "sandboxes",
    "scratch", "temp", "tmp",
}
COMPONENT_DIRECTORIES = {
    "api", "app", "backend", "client", "frontend", "mobile", "server", "web",
}
COLLECTION_DIRECTORIES = {"projects", "repositories", "repos", "src", "workspace", "workspaces"}
DEPENDENCY_FIELDS = ("dependencies", "devDependencies", "optionalDependencies", "peerDependencies")
DEFAULT_TRUNK = "main"


def valid_trunk(branch):
    """Accept a literal local branch name, with no ref namespace or revision syntax."""
    return (isinstance(branch, str) and bool(branch) and branch.isprintable()
            and not branch.startswith(("-", "refs/")) and branch != "HEAD"
            and not branch.endswith(".") and ".." not in branch and "@{" not in branch
            and not any(char.isspace() or char in "~^:?*[\\" for char in branch)
            and all(part and not part.startswith(".") and not part.endswith(".lock")
                    for part in branch.split("/")))


class LocalGit:
    def __init__(self, root):
        self.root = root
        search = os.pathsep.join(p for p in os.get_exec_path() if Path(p).is_absolute())
        self.git = shutil.which("git", path=search)
        if not self.git:
            raise ValueError("Git is unavailable for local discovery.")
        self.env = {key: value for key, value in os.environ.items() if not key.upper().startswith("GIT_")}
        self.env.update({
            "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull,
            "GIT_OPTIONAL_LOCKS": "0", "GIT_NO_REPLACE_OBJECTS": "1",
            "GIT_NO_LAZY_FETCH": "1", "GIT_ALLOW_PROTOCOL": "", "GIT_GRAFT_FILE": os.devnull,
        })
        top = self.run("rev-parse", "--show-toplevel").decode("utf-8").rstrip("\r\n")
        if Path(top).resolve() != root.resolve():
            raise ValueError("Git did not resolve to the registered checkout.")

    def command(self, *args, input=None):
        return subprocess.run(
            [self.git, "--no-optional-locks", "--no-pager", "-c", "core.fsmonitor=false", *args],
            cwd=self.root, env=self.env, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            input=input, timeout=15, check=False,
        )

    def run(self, *args, input=None):
        result = self.command(*args, input=input)
        if result.returncode:
            raise ValueError("A read-only Git discovery command failed.")
        return result.stdout

    def branch_options(self):
        refs = self.run("for-each-ref", "--format=%(refname)%09%(objecttype)", "refs/heads/")
        branches = []
        for row in refs.splitlines():
            ref, _, kind = row.partition(b"\t")
            branch = ref.removeprefix(b"refs/heads/").decode("utf-8", errors="replace")
            if kind == b"commit" and valid_trunk(branch) and ("refs/heads/" + branch).encode() == ref:
                branches.append(branch)
        remote_head = self.command("symbolic-ref", "--quiet", "refs/remotes/origin/HEAD")
        origin = remote_head.stdout.rstrip(b"\r\n").removeprefix(b"refs/remotes/origin/")
        suggested = next((branch for branch in branches if branch.encode() == origin), None)
        if suggested is None:
            if DEFAULT_TRUNK in branches:
                suggested = DEFAULT_TRUNK
            elif len(branches) == 1:
                suggested = branches[0]
        return branches, suggested

    def trunk_revision(self, branch):
        if not valid_trunk(branch):
            raise ValueError("Use a literal local Git branch name for the working trunk.")
        ref = "refs/heads/" + branch
        refs = self.run("for-each-ref", "--format=%(refname)%09%(objecttype)%09%(objectname)", ref)
        for row in refs.splitlines():
            name, kind, revision = row.split(b"\t", maxsplit=2)
            if name == ref.encode() and kind == b"commit" and re.fullmatch(rb"[a-f0-9]{40}|[a-f0-9]{64}", revision):
                return revision.decode("ascii")
        raise ValueError("The local working trunk does not identify a readable commit.")


def _entry(path: Path, kind: int) -> os.stat_result:
    info = path.lstat()
    if getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
        raise ValueError("Linked entries are outside the supported checkout layout.")
    if stat.S_IFMT(info.st_mode) != kind:
        raise ValueError("The checkout path has an unexpected entry type.")
    return info


def _folder(path: Path) -> Path:
    absolute = Path(os.path.abspath(path))
    for directory in (*reversed(absolute.parents), absolute):
        _entry(directory, stat.S_IFDIR)
    # Normalize short Windows path aliases once the components have been checked.
    return absolute.resolve(strict=True)


def _parts(relative: str) -> tuple[str, ...]:
    if not isinstance(relative, str) or not relative or "\\" in relative or "\0" in relative:
        raise ValueError("Use a relative checkout path.")
    path = PurePosixPath(relative)
    if (
        path.is_absolute()
        or path.as_posix() != relative
        or any(part.casefold() in BUILD_DIRECTORIES for part in path.parts[:-1])
        or any(
            part == ".."
            or PureWindowsPath(part).drive
            or (os.name == "nt" and (":" in part or part.endswith((".", " "))))
            or part.startswith(".")
            or part.casefold() in SKIP_DIRECTORIES
            for part in path.parts
        )
    ):
        raise ValueError("Use a relative checkout path.")
    return path.parts


def _read(path: Path, limit: int) -> str:
    _entry(path, stat.S_IFREG)
    with path.open("rb") as source:
        data = source.read(limit + 1)
    if len(data) > limit:
        raise ValueError("Checkout metadata exceeds the supported size.")
    return data.decode("utf-8")


def _contained_directory(root: Path, path: Path) -> Path:
    absolute = Path(os.path.abspath(path))
    try:
        relative = absolute.relative_to(root)
    except ValueError:
        raise ValueError("The Git directory is outside the selected folder.") from None
    current = root
    for part in relative.parts:
        current /= part
        _entry(current, stat.S_IFDIR)
    return current


def _git_directory(root: Path, marker: Path, marker_info: os.stat_result) -> Path:
    if stat.S_ISDIR(marker_info.st_mode):
        _entry(marker, stat.S_IFDIR)
        return marker
    pointer = _read(marker, 16 * 1024).strip()
    if not pointer.startswith("gitdir: "):
        raise ValueError("The checkout has an invalid Git directory pointer.")
    return _contained_directory(root, marker.parent / pointer.removeprefix("gitdir: "))


def _origin(config: str) -> str:
    in_origin = False
    for line in config.splitlines():
        line = line.strip()
        if line.startswith("["):
            in_origin = bool(re.fullmatch(r'\[(?i:remote)\s+"origin"\s*\]\s*(?:[;#].*)?', line))
        elif in_origin:
            match = re.fullmatch(r"(?i:url)\s*=\s*(.*)", line)
            if match:
                # Git writes quoted values when needed and supports comments outside quotes.
                value = re.match(r'^("(?:[^"\\]|\\.)*"|[^#;]*)', match[1])[1].strip()
                if value.startswith('"') and value.endswith('"'):
                    return value[1:-1].replace(r'\"', '"').replace(r'\\', '\\')
                return value
    return ""


SCP_REMOTE = re.compile(r"(?:(?P<user>[^/\\@:\s]+)@)?(?P<host>\[[^\]]+\]|[^/\\:\s]+):(?P<path>[^:].*)")


def _remote_evidence(remote: str, legacy: bool = False) -> tuple[str, str]:
    """Hash an origin without exposing local paths or HTTP authentication."""
    if not remote:
        return "", ""
    if "://" in remote:
        url = urlsplit(remote)
        if url.scheme == "file" or not url.hostname:
            return "", remote
        host = url.hostname
        port = url.port
        if not legacy:
            if url.scheme == "ssh":
                return _ssh_origin(url.username, host, port, url.path, url.query, url.fragment), ""
            if ":" in host:
                host = f"[{host}]"
            if url.query or url.fragment:
                return "", remote
        authority = host if port is None else f"{host}:{port}"
        canonical = f"{url.scheme}://{authority}{url.path}"
    else:
        scp = SCP_REMOTE.fullmatch(remote)
        if not scp or (os.name == "nt" and PureWindowsPath(remote).drive):
            # File origins depend on the filesystem and can name unrelated repositories
            # even when two machines or checkouts use the same spelling.
            return "", remote
        if not legacy:
            host = scp["host"].removeprefix("[").removesuffix("]").lower()
            return _ssh_origin(scp["user"], host, None, scp["path"]), ""
        canonical = f"ssh://{scp['host'].lower()}/{scp['path'].lstrip('/')}"
        canonical = canonical.split("?", 1)[0].split("#", 1)[0]
    canonical = canonical.rstrip("/").removesuffix(".git")
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest(), ""


def _ssh_origin(user, host, port, path, query="", fragment=""):
    # SCP paths without a leading slash resolve relative to the SSH user's
    # home. Keep those distinct from absolute paths and from other accounts.
    target = ("ssh", user, host, port, path, query, fragment)
    return hashlib.sha256(json.dumps(target).encode("utf-8")).hexdigest()


def _fingerprint(info: os.stat_result) -> tuple[int, int, int]:
    created = getattr(info, "st_birthtime_ns", 0)
    if not created and os.name == "nt":
        created = info.st_ctime_ns  # Creation time in Python 3.11 on Windows.
    return info.st_dev, info.st_ino, created


def _inspect(root: Path, checkout: Path, directory: os.stat_result, final_path: Path | None = None) -> dict:
    marker = checkout / ".git"
    marker_info = marker.lstat()
    gitdir = _git_directory(root, marker, marker_info)
    git_info = _entry(gitdir, stat.S_IFDIR)
    head = _read(gitdir / "HEAD", 16 * 1024).strip()
    if not re.fullmatch(r"(?:ref: refs/[^\r\n]+|[0-9a-f]{40}|[0-9a-f]{64})", head):
        raise ValueError("The checkout has an invalid Git HEAD.")
    try:
        common_pointer = _read(gitdir / "commondir", 16 * 1024).strip()
    except FileNotFoundError:
        common = gitdir
    else:
        if not common_pointer:
            raise ValueError("The checkout has an empty Git common directory pointer.")
        common = _contained_directory(root, gitdir / common_pointer)
    common_info = _entry(common, stat.S_IFDIR)
    _entry(common / "objects", stat.S_IFDIR)
    config_path = common / "config"
    config_info = _entry(config_path, stat.S_IFREG)
    origin = _origin(_read(config_path, 1024 * 1024))
    remote, local_origin = _remote_evidence(origin)
    legacy_remote, legacy_local = _remote_evidence(origin, legacy=True)
    git_fingerprint = _fingerprint(git_info)
    location = final_path or checkout
    identity = (
        os.path.normcase(os.fspath(location)),
        _fingerprint(directory),
        _fingerprint(marker_info),
        marker_info.st_mtime_ns if stat.S_ISREG(marker_info.st_mode) else 0,
        git_fingerprint,
        _fingerprint(common_info),
        # Config persists across commits. Its timestamp helps distinguish replacement
        # on filesystems where a fresh init can recycle the same inode.
        config_info.st_mtime_ns if not git_fingerprint[2] else 0,
        remote,
        local_origin,
    )
    evidence = {
        "identity": hashlib.sha256(repr(identity).encode("utf-8")).hexdigest(),
        # Worktrees have distinct checkout identities but share Git storage.
        # This grouping key is private, even when no network origin exists.
        "repository": remote or hashlib.sha256(repr((
            os.path.normcase(str(common)), _fingerprint(common_info)
        )).encode("utf-8")).hexdigest(),
        "remote": remote,
        "name": location.name,
    }
    if (legacy_remote, legacy_local) != (remote, local_origin):
        evidence["legacy"] = {
            "identity": hashlib.sha256(repr(identity[:-2] + (legacy_remote, legacy_local))
                                       .encode("utf-8")).hexdigest(),
            "repository": legacy_remote,
            "remote": legacy_remote,
            "name": location.name,
        }
    return evidence


def inspect_checkout(folder: Path, relative: str) -> dict:
    """Read fresh evidence about one known checkout without traversing siblings."""
    parts = _parts(relative)
    try:
        root = _folder(folder)
        checkout = root.joinpath(*parts)
        directory = _entry(root, stat.S_IFDIR)
        current = root
        for part in parts:
            current /= part
            directory = _entry(current, stat.S_IFDIR)
        return _inspect(root, checkout, directory)
    except (OSError, ValueError, TypeError):
        raise ValueError("The selected checkout is unavailable or outside the discovery boundary.") from None


def inspect_path(path: Path, final_path: Path | None = None) -> dict:
    """Inspect a named checkout or project a staged clone at its approved final path."""
    try:
        if final_path is not None:
            checkout = _folder(path)
            _entry(checkout / ".git", stat.S_IFDIR)
            return _inspect(checkout, checkout, checkout.stat(), final_path)
        root = _folder(path.parent)
        checkout = root / path.name
        return _inspect(root, checkout, _entry(checkout, stat.S_IFDIR))
    except (OSError, ValueError, TypeError):
        raise ValueError("The supplied checkout is unavailable or has unsupported Git metadata.") from None


def _file_dependencies(manifest: Path) -> list[str]:
    try:
        package = json.loads(_read(manifest, 1024 * 1024))
    except (OSError, ValueError, RecursionError):
        return []
    if not isinstance(package, dict):
        return []
    targets = []
    for field in DEPENDENCY_FIELDS:
        dependencies = package.get(field)
        if not isinstance(dependencies, dict):
            continue
        for value in dependencies.values():
            if isinstance(value, str) and value.startswith("file:"):
                relative = value.removeprefix("file:")
                if relative and not Path(relative).is_absolute() and not PureWindowsPath(relative).drive:
                    targets.append(relative)
    return targets


def discover(folder: Path, home: Path) -> tuple[dict[str, dict], dict[str, list[str]]]:
    """Return checkout evidence and proposed product links indexed by POSIX path."""
    try:
        root = _folder(folder)
        excluded_home = Path(os.path.abspath(home))
    except (OSError, ValueError, TypeError):
        raise ValueError("Choose an accessible folder for local checkout discovery.") from None
    try:
        excluded_home = _folder(excluded_home)
    except (OSError, ValueError):
        pass
    if root == excluded_home:
        raise ValueError("Choose a discovery folder other than the Home Repo.")

    candidates = {}
    pending = [(root, True)]
    while pending:
        directory, descend = pending.pop()
        try:
            directory_info = _entry(directory, stat.S_IFDIR)
        except (OSError, ValueError):
            continue
        # Use the platform's name lookup to find Git metadata, including .GIT on
        # case-insensitive filesystems. In build dirs this is the only probe.
        try:
            evidence = _inspect(root, directory, directory_info)
        except (OSError, ValueError):
            pass
        else:
            candidates[directory.relative_to(root).as_posix()] = evidence
        if not descend:
            continue
        children = []
        try:
            with os.scandir(directory) as entries:
                for entry in entries:
                    name = entry.name.casefold()
                    if entry.name.startswith(".") or name in SKIP_DIRECTORIES:
                        continue
                    try:
                        is_directory = entry.is_dir(follow_symlinks=False)
                    except OSError:
                        continue
                    if is_directory:
                        child = directory / entry.name
                        if child != excluded_home:
                            children.append((child, name not in BUILD_DIRECTORIES))
        except OSError:
            continue
        # Use the listing only to find candidates. Each directory is checked
        # afresh before inspection, and a failed listing contributes no children.
        pending.extend(children)

    return dict(sorted(candidates.items())), _propose(root, candidates)


def _propose(root: Path, candidates: dict[str, dict]) -> dict[str, list[str]]:
    paths = {key: PurePosixPath(key) for key in sorted(candidates)}
    eligible = {
        key: path for key, path in paths.items()
        if not any(part.casefold() in WORKSPACE_DIRECTORIES for part in path.parts)
    }
    siblings = Counter(path.parent for path in eligible.values())
    selection = {}
    for key, path in eligible.items():
        parent = path.parent
        label = candidates[key]["name"]
        if parent.parts and parent.name.casefold() not in COLLECTION_DIRECTORIES:
            if siblings[parent] > 1 or path.name.casefold() in COMPONENT_DIRECTORIES:
                label = parent.name
        selection[key] = [label]

    usages = {}
    for key, labels in selection.items():
        checkout = root / paths[key]
        for target in _file_dependencies(checkout / "package.json"):
            target_path = Path(os.path.abspath(checkout / target))
            if not target_path.is_relative_to(root):
                continue
            target_key = target_path.relative_to(root).as_posix()
            if target_key in selection and target_key != key:
                usages.setdefault(target_key, set()).update(labels)
    for key, labels in usages.items():
        if len(labels) > 1:
            selection[key] = sorted(labels, key=str.casefold)
    return selection
