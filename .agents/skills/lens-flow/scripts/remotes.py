"""Validate setup sources and materialize explicitly approved Git URLs."""

import ctypes
import errno
import hashlib
import json
import os
import re
import stat
import subprocess
import sys
from pathlib import Path, PureWindowsPath
from urllib.parse import urlsplit

from inventory import _fingerprint, _folder, _remote_evidence, discover, inspect_checkout, inspect_path, valid_trunk


def git_url(value):
    """Accept transport URLs without embedded HTTPS credentials or URL options."""
    invalid = "Use a credential-free HTTPS or SSH Git URL without a query or fragment."
    if (not isinstance(value, str) or not value or not value.isascii()
            or any(char.isspace() or not char.isprintable() or char in "\\?#" for char in value)):
        raise ValueError(invalid)
    if "://" in value:
        try:
            url = urlsplit(value)
            host = url.hostname
            port = url.port
        except ValueError:
            raise ValueError(invalid) from None
        if (url.scheme not in ("https", "ssh") or not host or not url.path.strip("/")
                or not re.fullmatch(r"[a-zA-Z0-9.:-]+", host) or host.startswith("-")
                or port == 0 or url.password is not None
                or (url.username is not None and
                    (url.scheme != "ssh" or not re.fullmatch(r"[a-zA-Z0-9_][a-zA-Z0-9_.-]*", url.username)))
                or url.netloc.endswith(":")):
            raise ValueError(invalid)
    elif not re.fullmatch(r"(?:[a-zA-Z0-9_][a-zA-Z0-9_.-]*@)?"
                          r"(?:[a-zA-Z0-9][a-zA-Z0-9.-]*|\[[a-fA-F0-9:]+\]):[^:-].*",
                          value) or PureWindowsPath(value).drive:
        raise ValueError(invalid)
    return value, _remote_evidence(value)[0]


def source_path(value, home):
    if (not isinstance(value, str) or not value or not value.isprintable()
            or not Path(value).is_absolute() or ".." in Path(value).parts):
        raise ValueError("Use a full filesystem path without parent traversal.")
    path = Path(value)
    if os.name == "nt" and any(
        part.endswith((".", " ")) or ":" in part or PureWindowsPath(part).is_reserved()
        for part in path.parts[1:]
    ):
        raise ValueError("Use a normal Windows directory path without aliases or streams.")
    parent = _folder(path.parent)
    path = parent / path.name
    if path == home or any(part.casefold() in {".git", ".lens"} for part in path.parts):
        raise ValueError("Choose a repository outside the Home Repo's setup and Git state.")
    return path


def _known_path(candidates, path):
    key = str(path)
    if key in candidates:
        return key
    return next((prior for prior in candidates if Path(prior) == path), key)


def collect_sources(raw, home, bindings):
    """Create a private draft without network or filesystem changes to sources."""
    if not isinstance(raw, dict) or raw.keys() - {"paths", "folders", "remotes"}:
        raise ValueError("Supply a source object with paths, folders and remotes.")
    sources = {key: raw.get(key, []) for key in ("paths", "folders", "remotes")}
    if not all(isinstance(items, list) for items in sources.values()):
        raise ValueError("Source collections must be arrays.")
    specs = []
    destinations = {}
    for entry in sources["remotes"]:
        if not isinstance(entry, dict) or entry.keys() != {"url", "destination"}:
            raise ValueError("Each Git URL needs an explicit destination.")
        url, origin = git_url(entry["url"])
        path = source_path(entry["destination"], home)
        if destinations.setdefault(path, origin) != origin:
            raise ValueError("Different Git URLs cannot use the same destination.")
        specs.append((url, origin, path))

    candidates, selection, roots, clones = {}, {}, {}, {}

    def add(path, candidate, labels, root=None):
        if not str(path).isprintable():
            raise ValueError("Invalid characters in a checkout name.")
        key = _known_path(candidates, path)
        if key not in candidates:
            candidates[key] = candidate
            roots[key] = root
        if labels:
            selection[key] = labels

    folders, paths = [], []
    for value in sources["folders"]:
        root = _folder(source_path(value, home))
        folders.append(str(root))
        found, groups = discover(root, home)
        for relative, candidate in found.items():
            add(root / relative, candidate, groups.get(relative), [str(root), relative])
    for value in sources["paths"]:
        path = _folder(source_path(value, home))
        paths.append(str(path))
        if _known_path(candidates, path) not in candidates:
            candidate = inspect_path(path)
            add(path, candidate, [candidate["name"]])

    # Inspect all existing destinations before deciding if an empty one needs a clone.
    for _, origin, path in specs:
        if os.path.lexists(path):
            known = _known_path(candidates, path)
            try:
                candidate = candidates[known] if known in candidates else inspect_path(path)
            except ValueError:
                raise ValueError("An existing destination is not a matching checkout. Choose another path.") from None
            if candidate["remote"] != origin:
                raise ValueError("An approved destination must be vacant or already match its Git URL.")
            add(_folder(path), candidate, [candidate["name"]])
    for url, origin, path in specs:
        legacy = _remote_evidence(url, legacy=True)[0]
        binding = bindings.get(origin) or bindings.get(legacy, {})
        if binding.get("path"):
            try:
                existing = _folder(source_path(binding["path"], home))
                candidate = inspect_path(existing)
            except (ValueError, OSError):
                pass
            else:
                if candidate["remote"] == origin:
                    add(existing, candidate, [candidate["name"]])

        matches = [key for key, candidate in candidates.items()
                   if candidate["remote"] == origin and key not in clones]
        if matches:
            for key in matches:
                selection.setdefault(key, [candidates[key]["name"]])
            continue
        key = _known_path(candidates, path)
        if key in candidates:
            continue
        if path in home.parents or path == path.parent or path.name.startswith("."):
            raise ValueError("Choose a new checkout directory with an existing parent.")
        check_clone_location(path, home)
        fingerprint = list(_fingerprint(path.parent.stat()))
        add(path, {"repository": origin, "remote": origin, "name": path.name}, [path.name])
        clones[key] = {"url": url, "parent": fingerprint}

    normalized = {"folders": folders, "paths": paths,
                  "remotes": [{"url": url, "destination": str(path)} for url, _, path in specs]}
    return {"folder": "", "sources": normalized, "candidates": candidates, "selection": selection,
            "roots": roots, "clones": clones}


def checkout_evidence(draft, key):
    root = draft.get("roots", {}).get(key)
    if root:
        return inspect_checkout(Path(root[0]), root[1])
    if "sources" in draft:
        return inspect_path(Path(key))
    return inspect_checkout(Path(draft["folder"]), key)


def check_clone_location(path, home):
    if any(parent != home and os.path.lexists(parent / ".git") for parent in path.parents):
        raise ValueError("Choose a clone destination outside existing source checkouts.")


def check_destination(path, fingerprint, home):
    parent = _folder(path.parent)
    if list(_fingerprint(parent.stat())) != fingerprint or os.path.lexists(path):
        raise ValueError("The clone destination changed. Review the current location.")
    check_clone_location(path, home)


def _git_environment():
    # Keep Git URL rewriting, templates, hooks and transport helpers out of the
    # approved operation. SSH may still use the user's normal agent and SSH config.
    env = {key: value for key, value in os.environ.items() if not key.upper().startswith("GIT_")}
    env.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1", GIT_OPTIONAL_LOCKS="0",
               GIT_ALLOW_PROTOCOL="https:ssh", GIT_TERMINAL_PROMPT="0")
    return env


def clone(url, destination, *, branch=None):
    if branch is not None and not valid_trunk(branch):
        raise ValueError("Use a literal local Git branch name for the working trunk.")
    options = ["--branch", branch] if branch else []
    try:
        result = subprocess.run(
            ["git", "-c", "http.followRedirects=false", "clone", "--quiet", "--template=", *options, "--",
             url, str(destination)], cwd=destination.parent, env=_git_environment(),
            capture_output=True, timeout=180,
        )
    except (OSError, subprocess.TimeoutExpired):
        raise ValueError("Git could not complete the approved clone. Check access and resume setup.") from None
    if result.returncode:
        raise ValueError("The approved Git clone failed. Check access and resume setup.")


def _tree_entries(path, root, skip=()):
    """Fingerprint checkout data without following symlinks or Windows junctions."""
    info = path.lstat()
    relative = path.relative_to(root).as_posix()
    if stat.S_ISLNK(info.st_mode):
        yield [relative, "link", os.readlink(path)]
    elif getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
        raise ValueError("The cloned checkout contains an unsupported linked entry.")
    elif stat.S_ISDIR(info.st_mode):
        yield [relative, "directory"]
        for child in sorted(path.iterdir()):
            if child.name not in skip:
                yield from _tree_entries(child, root)
    elif stat.S_ISREG(info.st_mode):
        with path.open("rb") as stream:
            yield [relative, "file", stat.S_IMODE(info.st_mode), hashlib.file_digest(stream, "sha256").hexdigest()]
    else:
        raise ValueError("The cloned checkout contains an unsupported file type.")


def clone_content(path):
    """Hash the actual checkout files and Git metadata needed to read its refs."""
    digest = hashlib.sha256()
    names = ("HEAD", "refs", "packed-refs", "config", "index", "shallow", "info", "objects/info")
    metadata = (path / ".git" / name for name in names)
    for entry in _tree_entries(path, path, skip=(".git",)):
        digest.update(json.dumps(entry).encode("utf-8") + b"\n")
    for item in metadata:
        if os.path.lexists(item):
            for entry in _tree_entries(item, path):
                digest.update(json.dumps(entry).encode("utf-8") + b"\n")
    return digest.hexdigest()


def clean_clone(path):
    env = dict(_git_environment(), GIT_ALLOW_PROTOCOL="", GIT_NO_LAZY_FETCH="1")
    try:
        status = subprocess.run(
            ["git", "-c", "core.fsmonitor=false", "status", "--porcelain=v1", "-z",
             "--untracked-files=all", "--ignored=matching"],
            cwd=path, env=env, capture_output=True, timeout=60,
        )
    except (OSError, subprocess.TimeoutExpired):
        raise ValueError("Could not verify the newly cloned checkout.") from None
    if status.returncode or status.stdout:
        raise ValueError("The newly cloned checkout is incomplete or has uncommitted changes.")


def install_clone(source, destination):
    """Move a complete clone to its destination without replacing any entry."""
    if os.name == "nt":
        os.rename(source, destination)
        return
    library = ctypes.CDLL(None, use_errno=True)
    if sys.platform.startswith("linux") and hasattr(library, "renameat2"):
        result = library.renameat2(-100, os.fsencode(source), -100, os.fsencode(destination), 1)
    elif sys.platform == "darwin" and hasattr(library, "renamex_np"):
        result = library.renamex_np(os.fsencode(source), os.fsencode(destination), 4)
    else:
        raise ValueError("This platform cannot install a clone without risking replacement.")
    if result != 0:
        error = ctypes.get_errno()
        if error in (errno.EEXIST, errno.ENOTEMPTY, errno.ENOTDIR, errno.EISDIR):
            raise ValueError("The clone destination changed. Preserve its contents.")
        raise OSError(error, os.strerror(error))
