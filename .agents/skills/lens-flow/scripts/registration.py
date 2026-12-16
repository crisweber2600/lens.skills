"""Local setup storage. Only a complete map can become visible to readers."""

import hashlib
import json
import os
import re
import stat
import subprocess
import tempfile
import time
import uuid
from contextlib import contextmanager, suppress
from pathlib import Path

import remotes
from inventory import DEFAULT_TRUNK, LocalGit, inspect_path, valid_trunk


DEVIN_GUIDANCE = "For Devin, Lens adds instructions to AGENTS.md and leaves project hooks unchanged."


def require(condition, message):
    if not condition:
        raise ValueError(message)


def require_harness(draft, harness):
    expected = draft.get("harness", "codex")
    require(expected == harness, f"This draft uses the {expected} harness. Retry with --harness {expected}.")


def digest(value):
    return hashlib.sha256(value).hexdigest()


def unique_fields(pairs):
    fields = dict(pairs)
    require(len(fields) == len(pairs), "Duplicate field in setup data.")
    return fields


def encode(value):
    return (json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode("utf-8")


def local(path):
    """Do not follow a linked state directory or write through a shared file."""
    require(path.resolve() == path and not path.is_symlink(), "Linked setup path.")
    if path.exists():
        info = path.lstat()
        require(not (getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT),
                "Linked setup path.")
        require(stat.S_ISDIR(info.st_mode) or (stat.S_ISREG(info.st_mode) and info.st_nlink == 1),
                "Expected a local setup file.")
    return path


def replace_private(temporary, path):
    """Tolerate a briefly busy Windows file without removing the previous version."""
    for delay in (0.01, 0.03, 0.09, 0.27, None):
        local(path)
        try:
            os.replace(temporary, path)
            return
        except PermissionError as error:
            if delay is None or getattr(error, "winerror", None) not in (5, 32, 33):
                raise
            time.sleep(delay)


def store(path, data):
    local(path)
    handle, name = tempfile.mkstemp(dir=path.parent)
    temporary = Path(name)
    try:
        with os.fdopen(handle, "wb") as stream:
            stream.write(encode(data))
            stream.flush()
            os.fsync(stream.fileno())
        replace_private(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def private_dir(parent, name):
    path = local(parent / name)
    path.mkdir(exist_ok=True, mode=0o700)
    return path


def protect(directory):
    # A Home Repo may already have unrelated ignore rules in .lens/.
    ignore = local(directory / ".gitignore")
    try:
        with ignore.open("x", encoding="utf-8") as handle:
            handle.write("*\n")
    except FileExistsError:
        require(ignore.read_bytes().strip() == b"*", "Private setup directory has conflicting ignore rules.")


@contextmanager
def locked(home, topic):
    """Serialize Lens writers across users and topics, including crash recovery."""
    require(re.fullmatch("[a-z0-9]+(-[a-z0-9]+)*", topic), "Use a lowercase topic slug.")
    root = private_dir(home, ".lens")
    shared = private_dir(root, ".setup")
    drafts = private_dir(private_dir(root, topic), "setup")
    if (home / ".git").exists():
        result = subprocess.run(["git", "--no-optional-locks", "ls-files", "-z", "--",
                                 ".lens/.setup/", f".lens/{topic}/setup/"],
                                capture_output=True, cwd=home, timeout=15)
        require(not result.returncode and not result.stdout,
                "Cannot keep setup data private. Check the Git index for tracked setup files.")
    protect(shared)
    protect(drafts)
    with local(shared / "writer.lock").open("a+b") as lock:
        if os.name == "nt":
            import msvcrt
            lock.seek(0)
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield


def read_map(path):
    if not local(path).exists():
        return None, {"version": 1, "revision": "", "products": {}, "repositories": []}
    raw = path.read_bytes()
    data = json.loads(raw, object_pairs_hook=unique_fields)
    invalid = "Invalid Home Repo map. Preserve it and resolve the conflict."
    require(isinstance(data, dict) and data.keys() == {"version", "revision", "products", "repositories"}
            and data["version"] == 1 and isinstance(data["revision"], str) and data["revision"]
            and isinstance(data["products"], dict) and isinstance(data["repositories"], list), invalid)
    products = data["products"]
    require(all(key and isinstance(label, str) and label for key, label in products.items()), invalid)
    require(len({label.casefold() for label in products.values()}) == len(products), invalid)
    seen = set()
    for entry in data["repositories"]:
        fields = {"id", "name", "products"}
        require(isinstance(entry, dict) and entry.keys() in (fields, fields | {"trunk"})
                and isinstance(entry["id"], str) and entry["id"] and entry["id"] not in seen
                and isinstance(entry["name"], str) and entry["name"]
                and isinstance(entry["products"], list)
                and all(isinstance(key, str) and key in products for key in entry["products"])
                and len(set(entry["products"])) == len(entry["products"])
                and valid_trunk(entry.get("trunk", DEFAULT_TRUNK)), invalid)
        seen.add(entry["id"])
    return digest(raw), data


def staged_clone(path, receipt):
    name = receipt["staging"]
    require(re.fullmatch(r"\.lens-clone-[a-z0-9_]+", name), "Invalid clone staging receipt.")
    checkout = path.parent / name / "checkout"
    try:
        evidence = inspect_path(checkout, final_path=path)
    except ValueError:
        raise ValueError("The clone destination changed and the staged checkout is unavailable.") from None
    require(evidence == receipt["evidence"] and remotes.clone_content(checkout) == receipt["content"],
            "The staged checkout changed. Preserve its contents.")
    remotes.clean_clone(checkout)
    return checkout


def check_inputs(draft, home, allow_uninstalled=False):
    planned = draft.get("clones", {})
    installed = draft.get("write", {}).get("installed", {})
    for relative in draft["selection"]:
        if relative in planned:
            if allow_uninstalled and not os.path.lexists(relative):
                path = Path(relative)
                remotes.check_destination(path, planned[relative]["parent"], home)
                if relative in installed:
                    staged_clone(path, installed[relative])
                continue
            require(relative in installed, "The clone destination changed. Preserve its contents.")
            path = Path(relative)
            remotes.check_clone_location(path, home)
            expected = installed[relative]["evidence"]
        else:
            expected = draft["candidates"][relative]
        actual = remotes.checkout_evidence(draft, relative)
        require(actual == expected or (
            "sources" not in draft and actual.get("legacy") == expected
        ),
                "The checkout changed after discovery. Review a fresh setup.")
        check_trunk(draft, relative, checkout_path(draft, relative))
        if relative in installed:
            require(remotes.clone_content(Path(relative)) == installed[relative]["content"],
                    "The cloned checkout changed before verification. Preserve its contents.")
            remotes.clean_clone(Path(relative))


def checkout_path(draft, key):
    return Path(key) if "sources" in draft else Path(draft["folder"]) / key


def check_trunk(draft, key, path):
    choice = draft.get("trunks", {}).get(key, {})
    cloning = key in draft.get("clones", {})
    explicit = choice.get("verify", False)
    if cloning or explicit:
        branch = choice.get("branch", DEFAULT_TRUNK)
        try:
            git = LocalGit(path)
            if cloning and not explicit and not git.run("for-each-ref", "--count=1"):
                if git.run("symbolic-ref", "HEAD").rstrip() == ("refs/heads/" + branch).encode():
                    return  # A genuinely empty clone may have an unborn approved trunk.
            git.trunk_revision(branch)
        except (OSError, ValueError, subprocess.TimeoutExpired):
            raise ValueError(f"The selected working trunk {branch} is unavailable in {key}.") from None


def registered_id(candidate, bindings, by_id):
    for version in (candidate, candidate.get("legacy")):
        if version:
            identifier = bindings.get(version["repository"], {}).get("id") or version["remote"]
            if identifier in by_id:
                return identifier
    return candidate["remote"] or bindings.get(candidate["repository"], {}).get("id")


def registration(draft, data, bindings):
    """Extend existing registrations without removing other products' links."""
    labels = {name.casefold(): key for key, name in data["products"].items()}
    by_id = {item["id"]: item for item in data["repositories"]}
    chosen = {}
    for relative, products in draft["selection"].items():
        candidate = draft["candidates"][relative]
        repository = candidate["repository"]
        repo_id = registered_id(candidate, bindings, by_id) or uuid.uuid4().hex
        require(repo_id not in chosen, "Multiple checkouts match one repository. Choose a single path.")
        path = relative if "sources" in draft else str(Path(draft["folder"]) / relative)
        chosen[repo_id] = {"repository": repository, "path": path}
        if repo_id not in by_id:
            by_id[repo_id] = {"id": repo_id, "name": candidate["name"], "products": []}
            data["repositories"].append(by_id[repo_id])
        trunk = draft.get("trunks", {}).get(relative, {}).get("branch")
        if trunk and (trunk != DEFAULT_TRUNK or "trunk" in by_id[repo_id]):
            by_id[repo_id]["trunk"] = trunk
        links = by_id[repo_id]["products"]
        for product in products:
            label = product.casefold()
            if label not in labels:
                labels[label] = uuid.uuid4().hex
                data["products"][labels[label]] = product
            if labels[label] not in links:
                links.append(labels[label])
    data["revision"] = uuid.uuid4().hex
    return {"target": data, "chosen": chosen}


def stage_map(path, target):
    """Resume only a byte-exact prefix of this approval's private staged map."""
    expected = encode(target)
    prefix = path.read_bytes() if local(path).exists() else b""
    require(expected.startswith(prefix), "Interrupted write differs from the approved content.")
    with path.open("ab") as stream:
        for line in expected[len(prefix):].splitlines(keepends=True):
            stream.write(line)
        stream.flush()
        os.fsync(stream.fileno())
    require(path.read_bytes() == expected, "Staged map changed. Preserve it for review.")


def move_new(source, destination):
    """Install a complete file without ever overwriting a competing writer."""
    if os.name == "nt":
        os.rename(source, destination)  # Fails on an existing Windows destination.
    else:
        os.link(source, destination)
        source.unlink()


def publish(stage, path, base, previous):
    # Some editors ignore writer.lock. Claim the exact predecessor, check the
    # bytes actually claimed, then install only into the still-empty slot.
    if base is not None and not local(previous).exists():
        require(read_map(path)[0] == base, "Stale map. Preserve the newer edit.")
        os.rename(path, previous)
    try:
        if base is not None:
            require(digest(previous.read_bytes()) == base, "Stale map. Preserve the newer edit.")
        move_new(stage, path)
    except Exception:
        if previous.exists() and not path.exists():
            move_new(previous, path)
        raise


def finish_move(source, destination, expected):
    # A POSIX process can die after link() but before unlink(). Only release
    # the private name if both links identify this exact approved write.
    if source.is_file() and destination.is_file() and source.samefile(destination):
        require(not source.is_symlink() and not destination.is_symlink()
                and source.stat().st_nlink == 2 and digest(source.read_bytes()) == expected,
                "Cannot confirm ownership of an interrupted publication.")
        source.unlink()


class Registration:
    def __init__(self, home, topic):
        self.home = home
        actor = digest(encode([str(Path.home().resolve()), getattr(os, "getuid", lambda: None)()]))
        self.context = digest(encode([str(home), actor, topic]))
        self.map_path = home / "lens-repositories.json"
        root = home / ".lens"
        self.folder = private_dir(private_dir(private_dir(root, topic), "setup"), actor)
        # Use an extended spelling only for I/O inside the validated private actor directory.
        if os.name == "nt" and self.folder.is_absolute() and re.fullmatch("[A-Za-z]:", self.folder.drive):
            self.folder = Path("\\\\?\\" + str(self.folder))
        self.state = self.folder / "draft.json"
        self.bindings = root / ".setup" / (actor + ".json")

    def load(self):
        require(local(self.state).exists(), "No draft for this context. A foreign approval is stale.")
        draft = json.loads(self.state.read_bytes(), object_pairs_hook=unique_fields)
        require(draft["context"] == self.context, "Stale setup context.")
        require(draft["revision"] == revision(draft), "Stale or modified setup draft.")
        if draft["status"] in ("saving", "saved"):
            require(draft["proof"] == digest(encode([draft["revision"], draft["write"]])),
                    "Cannot confirm the interrupted write. Preserve the current map.")
        return draft

    def predecessor(self, draft):
        return local(self.bindings.parent / (draft["revision"] + ".previous"))

    def base(self):
        current, data = read_map(self.map_path)
        require(current is not None or not any(self.bindings.parent.glob("*.previous")),
                "A map update was interrupted. Resume its original setup before starting another.")
        return current, data

    def save(self, draft):
        draft["context"] = self.context
        draft["nonce"] = uuid.uuid4().hex
        draft["revision"] = revision(draft)
        store(self.state, draft)

    def locations(self):
        if not local(self.bindings).exists():
            return {}
        return json.loads(self.bindings.read_bytes(), object_pairs_hook=unique_fields)

    def prepare_trunks(self, draft):
        current, data = self.base()
        require(draft["base"] == current, "Stale map. Review the changed selection first.")
        bindings = self.locations()
        members = {item["id"]: item for item in data["repositories"]}
        choices = draft.setdefault("trunks", {})
        for key in draft["selection"]:
            if key in choices:
                continue
            candidate = draft["candidates"][key]
            repo = members.get(registered_id(candidate, bindings, members))
            branches, suggested = [], None
            cloning = key in draft.get("clones", {})
            if not cloning:
                try:
                    branches, suggested = LocalGit(checkout_path(draft, key)).branch_options()
                except (OSError, ValueError, subprocess.TimeoutExpired):
                    pass
            branch = repo.get("trunk", DEFAULT_TRUNK) if repo is not None else suggested
            if branch is None and (cloning or not branches):
                branch = DEFAULT_TRUNK
            choices[key] = {
                "branch": branch, "suggested": suggested, "available": branches,
                "verify": branch in branches or branch not in (None, DEFAULT_TRUNK),
            }

    def trunk_options(self, draft):
        return {key: {field: choice[field] for field in ("branch", "suggested", "available")}
                for key, choice in draft.get("trunks", {}).items() if key in draft["selection"]}

    def set_trunk(self, draft, key, branch):
        require(key in draft["selection"], "Choose a repository in this setup selection.")
        require(valid_trunk(branch), "Use a literal local Git branch name for the working trunk.")
        self.prepare_trunks(draft)
        choice = draft["trunks"][key]
        choice.update(branch=branch, verify=True)
        if key not in draft.get("clones", {}):
            check_trunk(draft, key, checkout_path(draft, key))
        self.save(draft)

    def restart(self, draft):
        require(draft["status"] == "saving", "There is no interrupted approval to supersede.")
        previous = self.predecessor(draft)
        if not local(self.map_path).exists() and previous.exists():
            stage = self.folder / (draft["revision"] + ".part")
            require(local(stage).exists() and digest(previous.read_bytes()) == draft["base"],
                    "Cannot confirm the original map. Preserve the interrupted update.")
            move_new(previous, self.map_path)
        store(self.folder / (draft["revision"] + ".superseded"), draft)
        draft["status"] = "superseded"
        store(self.state, draft)

    def approve(self, draft):
        require(all(draft.get("trunks", {}).get(key, {}).get("branch", DEFAULT_TRUNK)
                    for key in draft["selection"]), "Choose a working trunk for each selected repository.")
        check_inputs(draft, self.home, allow_uninstalled=True)
        base, current = self.base()
        require(base == draft["base"], "Stale map. Review the changed selection first.")
        draft["write"] = registration(draft, current, self.locations())
        draft["status"] = "saving"
        self.save_write(draft)
        self.resume(draft)

    def save_write(self, draft):
        draft["proof"] = digest(encode([draft["revision"], draft["write"]]))
        store(self.state, draft)

    def assert_clone_approval(self, draft):
        require(self.load() == draft, "Stale draft. Review the new selection.")
        require(self.base()[0] == draft["base"], "Stale map. Preserve the newer edit.")
        check_inputs(draft, self.home, allow_uninstalled=True)

    def materialize(self, draft):
        for key, details in draft.get("clones", {}).items():
            if key not in draft["selection"]:
                continue
            path = Path(key)
            if os.path.lexists(path):
                # An earlier attempt is only reusable if its installed identity
                # matches the receipt written before the move.
                check_inputs(draft, self.home, allow_uninstalled=True)
                continue
            self.assert_clone_approval(draft)
            receipts = draft["write"].get("installed", {})
            if key in receipts:
                checkout = staged_clone(path, receipts[key])
                remotes.install_clone(checkout, path)
                with suppress(OSError):
                    checkout.parent.rmdir()
                continue
            with tempfile.TemporaryDirectory(prefix=".lens-clone-", dir=path.parent) as staging:
                checkout = Path(staging) / "checkout"
                choice = draft.get("trunks", {}).get(key, {})
                if choice.get("verify"):
                    remotes.clone(details["url"], checkout, branch=choice["branch"])
                else:
                    remotes.clone(details["url"], checkout)
                check_trunk(draft, key, checkout)
                evidence = inspect_path(checkout, final_path=path)
                require(evidence["remote"] == draft["candidates"][key]["remote"],
                        "The cloned checkout does not match the approved Git URL.")
                remotes.clean_clone(checkout)
                content = remotes.clone_content(checkout)
                self.assert_clone_approval(draft)
                draft["write"].setdefault("installed", {})[key] = {
                    "evidence": evidence, "staging": checkout.parent.name, "content": content,
                }
                self.save_write(draft)
                remotes.install_clone(checkout, path)

    def resume(self, draft):
        require(draft["status"] in ("saving", "saved"), "This selection has no active approval.")
        target = draft["write"]["target"]
        stage = self.folder / (draft["revision"] + ".part")
        previous = self.predecessor(draft)
        expected = digest(encode(target))
        if draft["status"] == "saving" and not draft.get("publishing"):
            self.materialize(draft)
        check_inputs(draft, self.home)
        if draft["status"] == "saving":
            finish_move(stage, self.map_path, expected)
        current, _ = read_map(self.map_path)
        if current != expected:
            require(not draft.get("publishing") or stage.exists(),
                    "Stale map. Preserve the newer edit.")
            if current is None and draft["base"] is None:
                self.base()
            claimed = (current is None and local(previous).exists() and local(stage).exists()
                       and digest(previous.read_bytes()) == draft["base"])
            require(draft["status"] == "saving" and (current == draft["base"] or claimed),
                    "Stale map. Preserve the newer edit.")
            stage_map(stage, target)
            check_inputs(draft, self.home)
            require(self.load() == draft, "Stale draft. Review the new selection.")
            draft["publishing"] = True
            store(self.state, draft)
            publish(stage, self.map_path, draft["base"], previous)
        self.verify(draft)
        if draft["status"] == "saving":
            locations = self.locations()
            for key, item in draft["write"]["chosen"].items():
                for identity in list(locations):
                    if identity != item["repository"] and locations[identity]["id"] == key:
                        del locations[identity]
                locations[item["repository"]] = {"id": key, "path": item["path"]}
            store(self.bindings, locations)
            draft["status"] = "saved"
            store(self.state, draft)
            if previous.exists() and digest(previous.read_bytes()) == draft["base"]:
                previous.unlink()
        self.verify(draft)

    def verify(self, draft):
        require("write" in draft, "This selection has not been approved.")
        check_inputs(draft, self.home)
        _, data = read_map(self.map_path)
        require(data == draft["write"]["target"], "Saved map differs from the approved result.")
        if draft["status"] == "saved":
            locations = self.locations()
            for key, item in draft["write"]["chosen"].items():
                require(locations.get(item["repository"]) == {"id": key, "path": item["path"]},
                        "The local checkout binding changed.")


def revision(draft):
    fields = ("context", "nonce", "folder", "candidates", "selection", "base", "clarified")
    if "sources" in draft:
        fields += ("sources", "roots", "clones")
    if "trunks" in draft:
        fields += ("trunks",)
    if "harness" in draft:
        fields += ("harness",)
    return digest(encode([draft[field] for field in fields]))
