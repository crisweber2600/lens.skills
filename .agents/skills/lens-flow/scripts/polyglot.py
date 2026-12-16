"""Find workload evidence on the local working trunk. Never execute package scripts or infer trust."""

import json
from pathlib import PurePosixPath
import re
import tomllib


DEPENDENCIES = {
    "redis": r"redis|ioredis",
    "postgres": r"postgres(?:ql)?|pg|npgsql|psycopg\d?|asyncpg|pgx",
    "mysql": r"mysql\d?|mysqlclient|mysqlconnector",
    "mongodb": r"mongodb|pymongo|mongoose",
    "rabbitmq": r"rabbitmq|amqplib|pika",
    "kafka": r"kafka|kafkajs",
    "sqlserver": r"sqlclient|mssql|sqlserver",
}

WEB = {
    "node": r"(?:^|\s)(?:vite|next (?:dev|start)|nuxt|react-scripts start|nest start|ng serve|"
            r"webpack serve|svelte-kit dev)(?:\s|$)",
    "python": r"\b(?:fastapi|starlette|flask|django|uvicorn|gunicorn|streamlit|quart|litestar|sanic|"
              r"tornado|http\.server|aiohttp\.web|grpc\.server)\b|from\s+aiohttp\s+import\s+web\b",
    "go": r"\b(?:ListenAndServe(?:TLS)?|gin-gonic|gofiber|grpc\.NewServer|http\.Serve|http\.Server)\b",
    "java": r"spring-boot-starter-(?:web|webflux)|quarkus|micronaut|io\.ktor",
    "rust": r"\b(?:axum|actix-web|rocket|warp|tonic|poem)\b",
    "container": r"(?m)^\s*EXPOSE\s+\d",
    "executable": r"\b(?:laravel|symfony|rails|sinatra|puma|phoenix|plug_cowboy|deno serve)\b",
}


def _node_launches(source):
    try:
        package = json.loads(source)
    except (ValueError, RecursionError):
        return []
    scripts = package.get("scripts") if isinstance(package, dict) else None
    return [scripts[k] for k in ("start", "dev", "serve", "start:dev", "preview")
            if isinstance(scripts, dict) and isinstance(scripts.get(k), str) and scripts[k].strip()]


def is_application_path(service):
    path = PurePosixPath(service["path"])
    return not any(part.casefold() in {"docs", "examples", "samples", "fixtures", "test", "tests"}
                   for part in path.parts)


def needs_aspire(service, checkouts):
    """CLI tools and static documentation can have launch scripts too."""
    if not is_application_path(service):
        return False
    if "kind" not in service:
        return True  # Web, Worker or existing AppHost.
    path = PurePosixPath(service["path"])
    checkout = checkouts[service["repository"]]
    source = checkout.blob_text(str(path)) or ""
    if service["kind"] == "node":
        if re.search(r"\b(?:docusaurus|vitepress|vuepress|starlight)\b", source, re.I):
            return False
        for command in _node_launches(source) or ["node server.js"]:
            if re.search(WEB["node"], command, re.I):
                return True
            for script in re.findall(r"(?:^|\s)(?:\./)?([\w./-]+\.[cm]?[jt]s)(?:\s|$)", command):
                code = checkout.blob_text(str(path.parent / script)) or ""
                if re.search(r"\b(?:listen|createServer|Deno\.serve|Bun\.serve)\s*\(", code):
                    return True
        return False
    return bool(re.search(WEB[service["kind"]], source, re.I))


def lookups(services, checkouts):
    """Return public search terms only. Never use arbitrary package or service names."""
    suggestions = []
    for service in services:
        repository = service["repository"]
        name = runtime(service)
        query = {"node": "javascript", "container": "docker"}.get(name, name)
        terms = set() if name == "dotnet" else {query}
        source = checkouts[repository].blob_text(service["path"]) or ""
        for term, pattern in DEPENDENCIES.items():
            if re.search(rf"\b(?:{pattern})\b", source, re.I):
                terms.add(term)
        if terms:
            suggestions.append({"repository": repository, "path": service["path"], "queries": sorted(terms)})
    return suggestions


def manifest_kind(name):
    """Restrict content reads to files used by workload discovery."""
    if name.endswith((".dockerignore", ".containerignore")):
        return
    if name in {"dockerfile", "containerfile"} or name.startswith(("dockerfile.", "containerfile.")):
        return "container"
    if name == "package.json":
        return "node"
    if name in {"pyproject.toml", "requirements.txt", "pipfile", "manage.py", "app.py", "main.py", "server.py"}:
        return "python"
    if name == "main.go":
        return "go"
    if name in {"pom.xml", "build.gradle", "build.gradle.kts"}:
        return "java"
    if name == "cargo.toml":
        return "rust"
    if name in {"deno.json", "deno.jsonc", "composer.json", "mix.exs", "gemfile", "config.ru"}:
        return "executable"


def is_workload(path, kind, checkout):
    item = PurePosixPath(path)
    name = item.name.casefold()
    source = checkout.blob_text(path) or ""
    if kind == "node":
        return bool(_node_launches(source)) or str(item.with_name("server.js")) in checkout.paths
    if kind == "python":
        return bool(re.search(WEB["python"], source, re.I) or re.search(r"\b(?:aiohttp|grpcio)\b", source)
                    or name == "pyproject.toml" and re.search(r"(?m)^\s*\[(?:project|tool\.poetry)\.scripts\]", source))
    if kind == "go":
        return bool(re.search(r"(?m)^\s*package\s+main\b", source) and re.search(r"\bfunc\s+main\s*\(", source))
    if kind == "java":
        return bool(re.search(r"(?i)spring[.-]boot|quarkus|micronaut|mainclass|io\.ktor|\bapplication\b", source))
    if kind == "rust":
        try:
            manifest = tomllib.loads(source)
        except (ValueError, RecursionError):
            return False
        return bool(manifest.get("bin")) or str(item.parent / "src/main.rs") in checkout.paths
    if kind == "executable":
        return name == "config.ru" or bool(re.search(
            r'(?i)\b(laravel|symfony|rails|sinatra|puma|phoenix|plug_cowboy|serve|dev|start)\b', source))
    return kind == "container"


def runtime(service):
    """Label candidates for a human review and for public integration searches."""
    kind = service.get("kind", "dotnet")
    if kind == "executable":
        name = PurePosixPath(service["path"]).name.casefold()
        return {"composer.json": "php", "gemfile": "ruby", "config.ru": "ruby", "mix.exs": "elixir",
                "deno.json": "deno", "deno.jsonc": "deno"}.get(name, kind)
    return kind
