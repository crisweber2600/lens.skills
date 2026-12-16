"""Build the portable Lens skills from their explicit file lists."""

import os
import shutil
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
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

contents = check_package()
archive = root / "dist/lens-flow.zip"
if archive.parent.resolve() != archive.parent or archive.is_symlink() or archive.resolve() != archive:
    raise SystemExit("Choose an unlinked dist directory and Lens ZIP.")
archive.parent.mkdir(exist_ok=True)
with TemporaryDirectory(dir=archive.parent) as stage:
    staged = Path(stage) / archive.name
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
        # Replacement creates a new inode. Keep a private build private.
        if os.name == "posix":
            staged.chmod(archive.stat().st_mode & 0o777)
    staged.replace(archive)
print(f"{archive} ({sum(map(len, contents.values()))} files)")
