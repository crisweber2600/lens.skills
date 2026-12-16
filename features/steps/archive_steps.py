import os
import shutil
import stat
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from behave import given, then, when

ROOT = Path(__file__).resolve().parents[2]
SKILL_DIR = ".agents/skills/lens-flow"
SETUP_DIR = ".agents/skills/setup-lens"
REFRESH_DIR = ".agents/skills/lens-refresh"
INVENTORY = "methods/files.txt"


@given("a copy of the Lens package sources with private notes and an unlisted file")
def package_sources(ctx):
    tmp = TemporaryDirectory(prefix="lens archive ")
    ctx.add_cleanup(tmp.cleanup)
    ctx.source = Path(tmp.name) / "source"
    ctx.skill = shutil.copytree(ROOT / SKILL_DIR, ctx.source / SKILL_DIR)
    setup = shutil.copytree(ROOT / SETUP_DIR, ctx.source / SETUP_DIR)
    shutil.copytree(ROOT / REFRESH_DIR, ctx.source / REFRESH_DIR)
    (ctx.source / "tools").mkdir()
    shutil.copyfile(ROOT / "tools/package.py", ctx.source / "tools/package.py")
    (ctx.source / ".lens").mkdir()
    (ctx.source / ".lens/secret").write_text("private", "utf-8")
    (ctx.skill / "unlisted.txt").write_text("extra", "utf-8")
    (setup / "unlisted.txt").write_text("extra", "utf-8")
    ctx.archive = ctx.source / "dist/lens-flow.zip"


@when("I build the Lens archive")
def build_archive(ctx):
    ctx.build = subprocess.run(
        [sys.executable, "tools/package.py"], cwd=ctx.source,
        capture_output=True, encoding="utf-8", timeout=30,
    )


@then("the archive contains exactly the Lens Flow inventory and both companion skills")
def archive_contents(ctx):
    assert ctx.build.returncode == 0, ctx.build.stdout + ctx.build.stderr
    entries = (ctx.skill / INVENTORY).read_text("utf-8").splitlines()
    expected = [f"{SKILL_DIR}/{name}" for name in [INVENTORY, *entries]]
    for skill in (SETUP_DIR, REFRESH_DIR):
        expected.extend([f"{skill}/SKILL.md", f"{skill}/agents/openai.yaml"])
    with ZipFile(ctx.archive) as archive:
        assert archive.namelist() == expected, archive.namelist()
        for name in expected:
            assert archive.read(name) == (ctx.source / name).read_bytes(), name


@given("a successful Lens archive build")
def remember_good_archive(ctx):
    build_archive(ctx)
    archive_contents(ctx)
    ctx.previous_archive = ctx.archive.read_bytes()


def archive_access(ctx):
    if os.name == "nt":
        # Compare the complete DACL listing, including the inherited ACE flags.
        return subprocess.run(
            ["icacls", str(ctx.archive)], capture_output=True, check=True, timeout=30,
        ).stdout
    metadata = ctx.archive.stat()
    return metadata.st_uid, metadata.st_gid, stat.S_IMODE(metadata.st_mode)


@given("a Lens archive written directly into dist with local access settings")
def directly_written_archive(ctx):
    remember_good_archive(ctx)
    staged_group = ctx.archive.stat().st_gid
    ctx.archive.unlink()
    ctx.archive.write_bytes(ctx.previous_archive)
    if os.name == "posix":
        groups = {os.getegid(), *os.getgroups()} - {staged_group}
        if groups:
            os.chown(ctx.archive, -1, min(groups))
        ctx.archive.chmod(0o640)
    ctx.previous_access = archive_access(ctx)


@then("the rebuilt archive has changed and retains the previous access settings")
def rebuilt_archive_access(ctx):
    assert ctx.archive.read_bytes() != ctx.previous_archive
    actual_access = archive_access(ctx)
    assert actual_access == ctx.previous_access, (ctx.previous_access, actual_access)
    assert_clean_dist(ctx)


@when("I change source modification dates, including one before 1980")
def change_source_dates(ctx):
    os.utime(ctx.skill / "scripts/flow.py", (157766400, 157766400))  # 1975 UTC
    os.utime(ctx.source / SETUP_DIR / "SKILL.md", (978307200, 978307200))  # 2001 UTC


@then("the archive is byte-for-byte identical to the previous build")
def unchanged_archive(ctx):
    assert ctx.archive.read_bytes() == ctx.previous_archive


@when("I change one packaged file")
def change_packaged_file(ctx):
    with (ctx.skill / "SKILL.md").open("ab") as payload:
        payload.write(b"\nArchive retry test.\n")


@when("I change one packaged file and interrupt the archive write")
def interrupt_archive_write(ctx):
    if os.name == "posix":
        ctx.archive.chmod(0o600)
    change_packaged_file(ctx)
    script = """
import runpy
from zipfile import ZipFile

open_member = ZipFile.open
writes = 0

def interrupt(self, name, mode="r", *args, **kwargs):
    global writes
    if mode == "w":
        writes += 1
        if writes == 4:
            raise OSError("injected archive write error")
    return open_member(self, name, mode, *args, **kwargs)

ZipFile.open = interrupt
runpy.run_path("tools/package.py", run_name="__main__")
"""
    ctx.build = subprocess.run(
        [sys.executable, "-B", "-c", script], cwd=ctx.source,
        capture_output=True, encoding="utf-8", timeout=30,
    )


@when("the rebuild cannot preserve the archive permissions")
def deny_archive_permissions(ctx):
    script = """
import os, runpy
from unittest.mock import patch

target = "ctypes.WinDLL" if os.name == "nt" else "os.chmod"
with patch(target, side_effect=PermissionError("injected permission error")):
    runpy.run_path("tools/package.py", run_name="__main__")
"""
    ctx.build = subprocess.run(
        [sys.executable, "-B", "-c", script], cwd=ctx.source,
        capture_output=True, encoding="utf-8", timeout=30,
    )


def assert_clean_dist(ctx):
    contents = list(ctx.archive.parent.iterdir())
    assert contents == [ctx.archive], contents


@then("the builder explains how to retry and keeps the previous archive intact")
def protected_archive(ctx):
    assert ctx.build.returncode != 0 and "injected permission error" in ctx.build.stderr, ctx.build
    assert "fresh checkout" in ctx.build.stderr and "Traceback" not in ctx.build.stderr, ctx.build
    unchanged_archive(ctx)
    assert_clean_dist(ctx)


@then("the injected write error leaves the previous archive intact and clears staging")
def preserved_archive(ctx):
    output = ctx.build.stdout + ctx.build.stderr
    assert ctx.build.returncode != 0 and "OSError: injected archive write error" in output, output
    unchanged_archive(ctx)
    assert_clean_dist(ctx)


@then("the retry publishes a different archive and clears staging")
def successful_archive_retry(ctx):
    assert ctx.archive.read_bytes() != ctx.previous_archive
    if os.name == "posix":
        assert ctx.archive.stat().st_mode & 0o777 == 0o600
    assert_clean_dist(ctx)


def extract_archive(ctx):
    assert ctx.build.returncode == 0, ctx.build.stdout + ctx.build.stderr
    ctx.project = ctx.source.parent / "host project"
    ctx.project.mkdir()
    with ZipFile(ctx.archive) as archive:
        archive.extractall(ctx.project)


@given("I build and extract the Lens archive")
def build_and_extract(ctx):
    build_archive(ctx)
    extract_archive(ctx)


@when("I remove {file} from the extracted skills")
def remove_extracted_file(ctx, file):
    ctx.missing = file
    (ctx.project / ".agents/skills" / file).unlink()


def setup_runtime_check(project):
    script = (
        "import sys; sys.path.insert(0, sys.argv[1]); "
        "from bundle import check_package; check_package()"
    )
    return subprocess.run(
        [sys.executable, "-IB", "-c", script, f"{SKILL_DIR}/scripts"], cwd=project,
        capture_output=True, encoding="utf-8", timeout=30,
    )


@then("the extracted setup installation passes its runtime bundle check")
def complete_runtime_install(ctx):
    extract_archive(ctx)
    result = setup_runtime_check(ctx.project)
    assert result.returncode == 0, result.stdout + result.stderr


@then("the extracted setup installation fails its runtime bundle check and names the missing file")
def incomplete_runtime_install(ctx):
    result = setup_runtime_check(ctx.project)
    output = result.stdout + result.stderr
    assert result.returncode != 0 and "ValueError:" in output and ctx.missing in output, output


@then("the extracted skill lists the local Grill with Docs methods without changing the host environment")
def installed_methods(ctx):
    project = ctx.project
    (project / "pyproject.toml").write_text(
        '[project]\nname = "host"\nversion = "1.0"\ndependencies = ["pyyaml<6"]\n', "utf-8",
    )
    profile = ctx.source.parent / "empty profile"
    profile.mkdir()
    env = dict(os.environ, HOME=str(profile), USERPROFILE=str(profile), CODEX_HOME=str(profile),
               BMAD_BRAINSTORMING_DIR=str(profile / "bmad"), PYTHONPATH="", PYTHONNOUSERSITE="1")
    env.pop("VIRTUAL_ENV", None)
    # Use the host Python outside the temporary Windows paths prepended by uv run.
    if os.name == "nt" and "UV_RUN_RECURSION_DEPTH" in env:
        paths = env["PATH"].split(os.pathsep)
        if sys.base_prefix in paths:
            host_path = os.pathsep.join(paths[paths.index(sys.base_prefix) + 1:])
            if shutil.which("python", path=host_path):
                env["PATH"] = host_path
    result = subprocess.run(
        ["uv", "run", "--no-project", "--python", "python", "--script", f"{SKILL_DIR}/scripts/flow.py", "methods"],
        cwd=project, env=env, capture_output=True, encoding="utf-8", timeout=90,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    paths = result.stdout.replace("\\", "/").splitlines()
    for method in ("grill-with-docs", "grilling", "domain-modeling"):
        path = f"methods/pocock/{method}/METHOD.md"
        assert path in paths and (project / SKILL_DIR / path).is_file(), paths
    for name in ("uv.lock", ".venv"):
        assert not (project / name).exists(), name


@when("I append {file} to the bundled file list")
def append_inventory_entry(ctx, file):
    ctx.missing = file
    with (ctx.skill / INVENTORY).open("a", encoding="utf-8") as manifest:
        manifest.write(f"{file}\n")


@when("I omit the setup helper from the bundled file list")
def omit_setup_helper(ctx):
    ctx.missing = "scripts/setup_lens.py"
    manifest = ctx.skill / INVENTORY
    entries = manifest.read_text("utf-8").splitlines()
    entries.remove(ctx.missing)
    manifest.write_text("\n".join(entries) + "\n", "utf-8")
    assert (ctx.skill / ctx.missing).is_file()


@then("packaging fails and names the invalid entry")
def incomplete_archive(ctx):
    assert_failed_build(ctx, "Invalid Lens inventory entry")


@then("packaging fails and names the omitted file")
def missing_archive_entry(ctx):
    assert_failed_build(ctx, "Missing Lens inventory entry")


def assert_failed_build(ctx, problem):
    output = ctx.build.stdout + ctx.build.stderr
    assert ctx.build.returncode != 0 and f"ValueError: {problem}: {ctx.missing}" in output, output
    assert not ctx.archive.exists()
