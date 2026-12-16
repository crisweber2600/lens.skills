"""Read-only Git discovery for the Home Repo wiki."""

import collections
import re
import subprocess
from pathlib import Path, PurePosixPath

from inventory import DEFAULT_TRUNK, LocalGit, _folder, inspect_checkout, inspect_path


REVISION = re.compile(r"(?:[a-f0-9]{40}|[a-f0-9]{64})\Z")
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
    if not isinstance(path, str) or not path or "\\" in path or any(ord(c) < 32 for c in path):
        return False
    parts = PurePosixPath(path).parts
    return (
        bool(parts) and PurePosixPath(path).as_posix() == path
        and all(part not in {"/", ".", ".."} and ":" not in part for part in parts)
        and all(part.casefold() not in {
            ".git", ".lens", "node_modules", "vendor", ".venv", "__pycache__",
        } and not part.casefold().startswith(".env") for part in parts)
    )


class Checkout(LocalGit):
    def __init__(self, root, trunk=DEFAULT_TRUNK):
        super().__init__(root)
        self.trunk = trunk
        self.revision = self.trunk_revision(trunk)
        self._blobs = {}
        self._texts = {}
        self.paths = self._tree(self.revision)
        self._trees = {self.revision: self.paths}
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

    def _tree(self, revision):
        tree = self.run("ls-tree", "-rzl", "--full-tree", revision)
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
                    if revision == self.revision and int(size) <= 512 * 1024:
                        self._blobs[path] = oid.decode("ascii")
        return paths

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
        if revision not in self._trees:
            try:
                self._trees[revision] = self._tree(revision)
            except ValueError:
                self._trees[revision] = {}
        return all(path in self._trees[revision] for path in paths)


def source_groups(paths):
    directories, extensions = collections.Counter(), collections.Counter()
    entrypoints, architecture, migrations = [], [], []
    for path in paths:
        item = PurePosixPath(path)
        name = item.name.casefold()
        directories[item.parts[0] + "/" if len(item.parts) > 1 else "(repository root)"] += 1
        if item.suffix:
            extensions[item.suffix.lower()] += 1
        if name in ARCHITECTURE_NAMES or name.endswith((".csproj", ".sln", ".slnx")) or (
            len(item.parts) > 1 and item.parts[0] in {"docs", "adr", "architecture"}
            and ("adr" in item.parts or "architecture" in name or "design" in name)
        ):
            architecture.append(path)
        if (name in {"program.cs", "manage.py", "__main__.py", "main.go", "main.rs"}
            or item.stem in {"main", "server", "app", "index"} and item.suffix in {
                ".py", ".ts", ".tsx", ".js", ".jsx", ".java", ".rb",
            }):
            entrypoints.append(path)
        if name in MIGRATION_NAMES or "/skills/" in f"/{path}/" and name == "skill.md":
            migrations.append(path)
    return directories, extensions, entrypoints, architecture, migrations

