"""Read-only Git discovery for the Home Repo wiki."""

import collections
from io import BytesIO
from itertools import islice
import re
import subprocess
from pathlib import Path, PurePosixPath

from inventory import DEFAULT_TRUNK, LocalGit, _folder, inspect_checkout, inspect_path


REVISION = re.compile(r"(?:[a-f0-9]{40}|[a-f0-9]{64})\Z")
MAX_BLOB = 512 * 1024
BATCH_SIZE = 16  # At most 8 MiB of eligible blob bodies per cat-file process.
UNSAFE_PATH = re.compile(r"[\x00-\x1f\\:]")
EXCLUDED_COMPONENTS = {"", ".", "..", ".git", ".lens", "node_modules", "vendor", ".venv", "__pycache__"}
MIGRATION_NAMES = {"agents.md", "contributing.md", "claude.md", "copilot-instructions.md"}
ARCHITECTURE_NAMES = {
    "cargo.toml", "compose.yaml", "compose.yml", "dockerfile", "go.mod",
    "package.json", "pom.xml", "pyproject.toml", "requirements.txt", "gemfile",
    "build.gradle", "build.gradle.kts", "makefile", "architecture.md", "readme.md",
}


def discover_checkout(path, identity):
    if not isinstance(path, str) or not Path(path).is_absolute():
        raise ValueError("No usable local checkout binding.")
    checkout = _folder(Path(path))
    try:
        actual = inspect_path(checkout)
    except ValueError:
        # Scanned linked worktrees can share Git storage outside their parent.
        pass
    else:
        if identity in (actual["repository"], actual.get("legacy", {}).get("repository")):
            return checkout
        raise ValueError("The local checkout no longer matches its registered identity.")
    for anchor in checkout.parents:
        try:
            actual = inspect_checkout(anchor, checkout.relative_to(anchor).as_posix())
        except ValueError:
            continue
        if identity in (actual["repository"], actual.get("legacy", {}).get("repository")):
            return checkout
        break
    raise ValueError("The local checkout no longer matches its registered identity.")


def public_path(path):
    if not isinstance(path, str) or not path or UNSAFE_PATH.search(path):
        return False
    for part in path.split("/"):
        name = part.casefold()
        if name in EXCLUDED_COMPONENTS or name.startswith(".env"):
            return False
    return True


class Checkout(LocalGit):
    def __init__(self, root, trunk=DEFAULT_TRUNK):
        super().__init__(root)
        self.trunk = trunk
        self.revision = self.trunk_revision(trunk)
        self._blobs = {}
        self._texts = {}
        self.paths = self._trunk_paths()
        self._history = {}
        branches = self.run(
            "for-each-ref", "--no-merged=" + self.revision, "--format=%(refname)%09%(objectname)",
            "refs/heads", "refs/remotes",
        )
        self.branches = []
        for row in branches.decode("utf-8", errors="replace").splitlines():
            ref, _, sha = row.partition("\t")
            if REVISION.fullmatch(sha) and not ref.endswith("/HEAD"):
                self.branches.append((ref, sha))
        # trunk_revision already checked the exact ref and commit type for this snapshot.
        self._ancestors = {self.revision: True}

    def contains(self, revision):
        if revision not in self._ancestors:
            self._ancestors[revision] = (
                self.command("cat-file", "-t", revision).stdout.rstrip() == b"commit"
                and self.command("merge-base", "--is-ancestor", revision, self.revision).returncode == 0
            )
        return self._ancestors[revision]

    def _trunk_paths(self):
        tree = self.run("ls-tree", "-rzl", "--full-tree", self.revision)
        paths = {}
        for record in tree.split(b"\0"):
            if not record:
                continue
            metadata, raw_path = record.split(b"\t", maxsplit=1)
            mode, kind, oid, size = metadata.split()
            if kind == b"blob" and mode in {b"100644", b"100755"}:
                path = raw_path.decode("utf-8", errors="replace")
                if path.encode("utf-8") == raw_path and public_path(path):
                    paths[path] = mode
                    if int(size) <= MAX_BLOB:
                        self._blobs[path] = oid.decode("ascii")
        return paths

    def prefetch(self, paths):
        """Read candidate blobs in bounded batches. Any failed batch stays available to blob_text."""
        ids = dict.fromkeys(self._blobs[path] for path in paths if path in self._blobs)
        pending = (oid for oid in ids if oid not in self._texts)
        while batch := list(islice(pending, BATCH_SIZE)):
            if len(batch) == 1:
                return  # A single lazy read costs the same.
            request = "".join(oid + "\n" for oid in batch).encode("ascii")
            try:
                raw = self.run("cat-file", "--batch", input=request)
                self._texts.update(_batch_texts(raw, batch))
            except (OSError, ValueError, subprocess.TimeoutExpired):
                continue

    def blob_text(self, path):
        """Read small, tracked regular files at the captured working trunk, never the worktree."""
        oid = self._blobs.get(path)
        if oid:
            if oid in self._texts:
                return self._texts[oid]
            try:
                value = self.run("cat-file", "blob", oid).decode("utf-8-sig")
                self._texts[oid] = value
                return value
            except (OSError, ValueError, subprocess.TimeoutExpired):
                pass
        return None

    def has_paths(self, revision, paths):
        if not paths:
            return True
        if revision == self.revision:
            return all(path in self.paths for path in paths)
        if revision not in self._history:
            try:
                # Historical evidence needs exact membership only. Keep Git's raw names
                # private and validate just the cited paths, without looking up blob sizes.
                tree = self.run("ls-tree", "-rz", "--full-tree", revision)
                self._history[revision] = {
                    row.partition(b"\t")[2] for row in tree.split(b"\0")
                    if row.startswith((b"100644 blob ", b"100755 blob "))
                }
            except ValueError:
                self._history[revision] = set()
        try:
            return all(public_path(path) and path.encode("utf-8") in self._history[revision] for path in paths)
        except UnicodeEncodeError:
            return False


def _batch_texts(raw, expected):
    """Check all framing before publishing anything to the checkout's text cache."""
    stream = BytesIO(raw)
    texts = {}
    for oid in expected:
        name, kind, size = stream.readline().split()
        size = int(size)
        if name != oid.encode("ascii") or kind != b"blob" or not 0 <= size <= MAX_BLOB:
            raise ValueError("Unexpected Git object.")
        payload = stream.read(size)
        if len(payload) != size or stream.read(1) != b"\n":
            raise ValueError("Incomplete Git object.")
        try:
            texts[oid] = payload.decode("utf-8-sig")
        except UnicodeDecodeError:
            texts[oid] = None
    if stream.read(1):
        raise ValueError("Unexpected trailing Git output.")
    return texts


def filename_suffix(name):
    """Keep the running Python's suffix rules for names with edge dots."""
    if name.startswith(".") or name.endswith("."):
        return PurePosixPath(name).suffix
    dot = name.rfind(".")
    return name[dot:] if dot != -1 else ""


def source_groups(paths):
    """Group validated repository-relative Git paths."""
    directories, extensions = collections.Counter(), collections.Counter()
    entrypoints, architecture, migrations = [], [], []
    for path in paths:
        parts = path.split("/")
        filename = parts[-1]
        name = filename.casefold()
        suffix = filename_suffix(filename)
        directories[parts[0] + "/" if len(parts) > 1 else "(repository root)"] += 1
        if suffix:
            extensions[suffix.lower()] += 1
        if name in ARCHITECTURE_NAMES or name.endswith((".csproj", ".sln", ".slnx")) or (
            len(parts) > 1 and parts[0] in {"docs", "adr", "architecture"}
            and ("adr" in parts or "architecture" in name or "design" in name)
        ):
            architecture.append(path)
        if (name in {"program.cs", "manage.py", "__main__.py", "main.go", "main.rs"}
            or filename.removesuffix(suffix) in {"main", "server", "app", "index"} and suffix in {
                ".py", ".ts", ".tsx", ".js", ".jsx", ".java", ".rb",
            }):
            entrypoints.append(path)
        if name in MIGRATION_NAMES or "/skills/" in f"/{path}/" and name == "skill.md":
            migrations.append(path)
    return directories, extensions, entrypoints, architecture, migrations

