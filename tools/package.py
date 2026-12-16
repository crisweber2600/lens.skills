"""Build the portable Lens skills from their explicit file lists."""

import errno
import os
import shutil
import sys
from pathlib import Path
from tempfile import NamedTemporaryFile, TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

root = Path(__file__).resolve().parents[1]
skills = root / ".agents/skills"
flow = skills / "lens-flow"
validator = flow / "scripts/bundle.py"
if not validator.is_file() or validator.resolve() != validator:
    raise SystemExit("Missing or linked Lens file: lens-flow/scripts/bundle.py")
sys.dont_write_bytecode = True
sys.path.insert(0, str(validator.parent))
from bundle import check_package

ACCESS_ERROR = "Cannot preserve Lens ZIP permissions. Build in a fresh checkout."


def windows_access(path):
    """Read the owner, group and discretionary ACL without changing the file."""
    import ctypes

    query = ctypes.WinDLL("advapi32", use_last_error=True).GetFileSecurityW
    owner_group_dacl = 0x1 | 0x2 | 0x4
    size = ctypes.c_ulong()
    query(str(path), owner_group_dacl, None, 0, ctypes.byref(size))
    data = ctypes.create_string_buffer(size.value)
    if not query(str(path), owner_group_dacl, data, size, ctypes.byref(size)):
        raise ctypes.WinError(ctypes.get_last_error())
    return data.raw


def prepare_windows_file(archive, staged):
    previous = windows_access(archive)
    staged.touch()
    if windows_access(staged) == previous:
        return
    # Older ZIPs inherited permissions directly from dist. Move an empty file
    # with that inheritance into the private stage before writing any bytes.
    with NamedTemporaryFile(dir=archive.parent, delete=False) as empty:
        inherited = Path(empty.name)
    try:
        inherited.replace(staged)
    finally:
        inherited.unlink(missing_ok=True)
    if windows_access(staged) != previous:
        raise SystemExit(ACCESS_ERROR)


def linux_acl(path):
    try:
        return os.getxattr(path, "system.posix_acl_access")
    except OSError as exc:
        if exc.errno not in (errno.ENODATA, errno.ENOTSUP):
            raise
        return None


def match_access(archive, staged):
    if os.name == "nt":
        return windows_access(archive) == windows_access(staged)
    old, new = archive.stat(), staged.stat()
    if (new.st_uid, new.st_gid) != (old.st_uid, old.st_gid):
        os.chown(staged, old.st_uid, old.st_gid)
    staged.chmod(old.st_mode & 0o777)
    new = staged.stat()
    if (new.st_uid, new.st_gid, new.st_mode & 0o777) != (old.st_uid, old.st_gid, old.st_mode & 0o777):
        return False
    return not sys.platform.startswith("linux") or linux_acl(archive) == linux_acl(staged)


contents = check_package()
archive = root / "dist/lens-flow.zip"
if archive.parent.resolve() != archive.parent or archive.is_symlink() or archive.resolve() != archive:
    raise SystemExit("Choose an unlinked dist directory and Lens ZIP.")
archive.parent.mkdir(exist_ok=True)
with TemporaryDirectory(dir=archive.parent) as stage:
    staged = Path(stage) / archive.name
    if os.name == "nt" and archive.is_file():
        try:
            prepare_windows_file(archive, staged)
        except OSError as exc:
            raise SystemExit(f"{ACCESS_ERROR} {exc}") from exc
    with ZipFile(staged, "w") as package:
        for skill, files in contents.items():
            for name in files:
                source = skills / skill / name
                # Checkout timestamps and host permissions are not part of the skill payload.
                entry = ZipInfo(f".agents/skills/{skill}/{name}", date_time=(2000, 1, 1, 0, 0, 0))
                entry.create_system = 3
                entry.external_attr = 0o100644 << 16
                entry.compress_type = ZIP_DEFLATED
                entry.file_size = source.stat().st_size
                with source.open("rb") as data, package.open(entry, "w") as member:
                    shutil.copyfileobj(data, member, length=64 * 1024)
    if archive.exists():
        if not archive.is_file() or not os.access(archive, os.W_OK):
            raise SystemExit("The existing Lens ZIP must be a writable file.")
        try:
            if not match_access(archive, staged):
                raise SystemExit(ACCESS_ERROR)
        except OSError as exc:
            raise SystemExit(f"{ACCESS_ERROR} {exc}") from exc
    staged.replace(archive)
print(f"{archive} ({sum(map(len, contents.values()))} files)")
