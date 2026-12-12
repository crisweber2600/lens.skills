"""Build the portable Lens skills from their explicit file lists."""

import sys
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

root = Path(__file__).resolve().parents[1]
skills = root / ".agents/skills"
flow = skills / "lens-flow"
validator = flow / "scripts/bundle.py"
if not validator.is_file() or validator.resolve() != validator:
    raise SystemExit("Missing or linked Lens file: lens-flow/scripts/bundle.py")
sys.dont_write_bytecode = True
sys.path.insert(0, str(validator.parent))
from bundle import check_setup_install

flow_files, setup_files = check_setup_install()
archive = root / "dist/lens-flow.zip"
archive.parent.mkdir(exist_ok=True)
with ZipFile(archive, "w", compression=ZIP_DEFLATED) as package:
    for skill, files in (("lens-flow", flow_files), ("setup-lens", setup_files)):
        for name in files:
            package.write(skills / skill / name, f".agents/skills/{skill}/{name}")
print(f"{archive} ({len(flow_files) + len(setup_files)} files)")
