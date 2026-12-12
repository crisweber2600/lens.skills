"""Read-only Aspire hosting integration discovery."""

import json
import os
from pathlib import Path
import re
import subprocess

from aspire_setup import find_cli


GALLERY = "https://aspire.dev/integrations/gallery/"
DOCS = "https://aspire.dev"
RUNTIMES = (
    (
        ("javascript", "node", "node.js", "nodejs", "typescript", "js", "ts", "vite", "next.js", "nextjs"),
        "Aspire.Hosting.JavaScript",
        "/integrations/frameworks/javascript/",
        "Choose the resource API for the existing Node.js entry point, package script, Vite app, or Next.js app.",
    ),
    (
        ("python", "fastapi", "uvicorn", "django", "flask"),
        "Aspire.Hosting.Python",
        "/integrations/frameworks/python/",
        "Choose the existing Python script, module, executable, or ASGI entry point and check its package manager.",
    ),
    (
        ("go", "golang"),
        "Aspire.Hosting.Go",
        "/integrations/frameworks/go/go-get-started/",
        "Use the Go toolchain and the repository's existing module and package entry point.",
    ),
    (
        ("java", "jvm", "spring boot", "quarkus", "maven", "gradle"),
        "Aspire.Hosting.Java",
        "/integrations/frameworks/java/java-get-started/",
        "Check preview compatibility for the repository's Maven or Gradle wrapper, JAR, or container image.",
    ),
    (
        ("rust", "cargo"),
        "Aspire.Hosting.Rust",
        "/integrations/frameworks/rust/",
        "Check preview compatibility for the Cargo app and whether it needs Community Toolkit Bacon support.",
    ),
    (
        ("php", "laravel", "symfony"),
        None,
        "/app-host/executable-resources/",
        "Use the repository's existing local launch command, Dockerfile, or container image for the PHP workload.",
    ),
)


def runtime_for(term):
    if term:
        name = term.casefold().strip()
        for runtime in RUNTIMES:
            aliases, package, _, _ = runtime
            if name in aliases or (package and name == package.casefold()):
                return runtime
    return None


def cli_search(cli, term, apphost, cwd):
    if not cli:
        return [], "cli-missing"

    def run(args, timeout):
        return subprocess.run(
            [str(cli), "integration", "search", *args],
            cwd=cwd, capture_output=True, text=True, encoding="utf-8", errors="replace",
            stdin=subprocess.DEVNULL, timeout=timeout, check=False,
        )

    # Windows may invoke batch shims through cmd.exe even when shell=False.
    # Guard the shell metacharacters in arguments passed to those shims.
    if os.name == "nt" and Path(cli).suffix.lower() in {".bat", ".cmd"}:
        if any(re.search(r'[&|<>^%!()"\r\n]', str(arg)) for arg in (cli, term, apphost)):
            return [], "unsupported-shim-arguments"

    try:
        help_result = run(["--help"], timeout=5)
        help_text = help_result.stdout
        if help_result.returncode or not all(
            flag in help_text for flag in ("--format", "--non-interactive")
        ):
            return [], "cli-search-unavailable"
        if apphost and "--apphost" not in help_text:
            return [], "cli-apphost-context-unavailable"
        args = ["--format", "Json", "--non-interactive"]
        if "--nologo" in help_text:
            args.append("--nologo")
        if apphost:
            args.extend(["--apphost", str(apphost)])
        result = run([*args, "--", term], timeout=15)
    except subprocess.TimeoutExpired:
        return [], "cli-timeout"
    except OSError:
        return [], "cli-unavailable"
    if result.returncode:
        return [], "cli-search-failed"

    # Some versions emit a progress line to stdout even in JSON mode.
    match = re.search(r"^\s*\[", result.stdout, re.MULTILINE)
    if not match:
        return [], "cli-invalid-response"
    try:
        data = json.loads(result.stdout[match.start():])
    except ValueError:
        return [], "cli-invalid-response"
    if not isinstance(data, list) or any(
        not isinstance(item, dict)
        or not isinstance(item.get("package"), str)
        or not re.fullmatch(r"[A-Za-z0-9_.-]+", item["package"])
        for item in data
    ):
        return [], "cli-invalid-response"
    return [
        {
            "name": item.get("name"),
            "package": item["package"],
            "version": item.get("version"),
            "package_url": f"https://www.nuget.org/packages/{item['package']}",
        }
        for item in data
    ], "ok"


def search(query, language=None, *, cli=None, apphost=None, cwd=None):
    """Search the CLI catalog and include separately labeled workload guidance."""
    query = query.strip()
    if not query or any(ord(character) < 32 for character in query):
        raise ValueError("Provide a non-empty, single-line Aspire integration query.")
    query_runtime = runtime_for(query)
    cli_query = query
    if query_runtime and query_runtime[1] and query.casefold() in query_runtime[0]:
        cli_query = query_runtime[0][0]
    matches, status = cli_search(cli or find_cli(exclude=cwd), cli_query, apphost, cwd)
    guidance = []
    language_runtime = runtime_for(language)
    for runtime in dict.fromkeys(runtime for runtime in (query_runtime, language_runtime) if runtime):
        aliases, package, docs, note = runtime
        guidance.append({
            "source": "bundled-docs",
            "workload": aliases[0],
            "package": package,
            "docs": DOCS + docs,
            "guidance": note,
        })
    return {
        "query": query,
        "language": language,
        "cli_query": cli_query,
        "source": "aspire integration search",
        "status": status,
        "matches": matches,
        "guidance": guidance,
        "gallery": GALLERY,
    }
