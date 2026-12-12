"""Discover and propose optional Home Repo Aspire AppHosts without running source code."""

import json
import re
import tempfile
import uuid
from pathlib import PurePosixPath, Path
from xml.etree import ElementTree

from registration import digest, encode, local, read_map, require, store, unique_fields
from wiki_git import public_path


MANIFEST = "lens-apphost.json"
PROJECT_EXTENSIONS = (".csproj", ".fsproj", ".vbproj")
NAME = re.compile(r"[a-z][a-z0-9]*(?:-[a-z0-9]+)*\Z")
DOS_NAME = re.compile(r"(?:con|prn|aux|nul|com[1-9]|lpt[1-9])\Z")
PROJECT = """<Project Sdk="Microsoft.NET.Sdk">
  <Sdk Name="Aspire.AppHost.Sdk" Version="13.6.5" />
  <PropertyGroup>
    <OutputType>Exe</OutputType>
    <TargetFramework>net10.0</TargetFramework>
    <ImplicitUsings>enable</ImplicitUsings>
    <Nullable>enable</Nullable>
  </PropertyGroup>
  <ItemGroup>
    <PackageReference Include="Aspire.Hosting.AppHost" Version="13.6.5" />
    <None Update="lens-apphost.json" CopyToOutputDirectory="Always" />
  </ItemGroup>
</Project>
"""
PROGRAM = """using System.Text.Json;

var manifest = Path.Combine(AppContext.BaseDirectory, "lens-apphost.json");
using var settings = JsonDocument.Parse(File.ReadAllText(manifest));
var builder = DistributedApplication.CreateBuilder(args);
var services = new Dictionary<string, IResourceBuilder<ProjectResource>>();

foreach (var service in settings.RootElement.GetProperty("services").EnumerateObject())
{
    var variable = service.Value.GetProperty("environment").GetString()!;
    var checkout = Environment.GetEnvironmentVariable(variable);
    if (string.IsNullOrEmpty(checkout) || !Path.IsPathFullyQualified(checkout))
        throw new InvalidOperationException($"Set {variable} to the absolute root of the trusted service checkout.");

    var project = Path.Combine(checkout, service.Value.GetProperty("path").GetString()!);
    if (!File.Exists(project))
        throw new InvalidOperationException($"The project for '{service.Name}' is missing under {variable}.");

    services.Add(service.Name, builder.AddProject(service.Name, project));
}

foreach (var consumer in settings.RootElement.GetProperty("references").EnumerateObject())
    foreach (var dependency in consumer.Value.EnumerateArray())
        services[consumer.Name].WithReference(services[dependency.GetString()!]);

builder.Build().Run();
"""
SCAFFOLD = {
    "AppHost.csproj": PROJECT.encode(),
    "Program.cs": PROGRAM.encode(),
    ".gitignore": b"bin/\nobj/\n.aspire/\n",
}


def discover(checkouts):
    services = []
    existing = []
    for repository, checkout in sorted(checkouts.items()):
        for path in sorted(checkout.paths):
            filename = PurePosixPath(path).name.casefold()
            candidate = {"repository": repository, "path": path}
            if filename.startswith("apphost.") and filename.endswith((".cs", ".ts", ".mts", ".go")):
                source = checkout.blob_text(path) or ""
                if re.search(r"DistributedApplication\.CreateBuilder|createBuilder|aspire\.CreateBuilder", source):
                    existing.append(candidate)
                continue
            if not filename.endswith(PROJECT_EXTENSIONS):
                continue
            source = checkout.blob_text(path)
            if not source or "<!DOCTYPE" in source or "<!ENTITY" in source:
                continue
            try:
                project = ElementTree.fromstring(source)
            except ElementTree.ParseError:
                continue
            if project.tag != "Project":
                continue
            sdks = {project.get("Sdk", "").partition("/")[0]}
            sdks.update(item.get("Name", "") for item in project.findall("Sdk"))
            packages = {item.get("Include", "") for item in project.iter("PackageReference")}
            if ("Aspire.AppHost.Sdk" in sdks or "Aspire.Hosting.AppHost" in packages
                or any((item.text or "").strip().lower() == "true" for item in project.iter("IsAspireHost"))):
                existing.append(candidate)
            elif "Microsoft.NET.Sdk.Web" in sdks or "Microsoft.NET.Sdk.Worker" in sdks:
                services.append(candidate)
    return {"services": services, "existing": existing}


def is_name(value):
    return isinstance(value, str) and len(value) <= 63 and NAME.fullmatch(value)


def environment(repository):
    return "LENS_ASPIRE_REPO_" + digest(repository.encode())[:20].upper()


def validate(settings, manifest=False):
    require(isinstance(settings, dict)
            and settings.keys() <= {"name", "product", "services", "references", "version"},
            "Use name, product, services and references for the AppHost proposal.")
    if manifest:
        require(settings.get("version") == 1, "Unsupported Lens AppHost manifest.")
    else:
        require("version" not in settings, "Use name, product, services and references for the AppHost proposal.")
    name = settings.get("name")
    require(is_name(name) and not DOS_NAME.fullmatch(name), "Use a portable lowercase AppHost name.")
    product = settings.get("product")
    require(isinstance(product, str) and product and product.isprintable(), "Provide a registered product ID.")
    services = settings.get("services", {})
    references = settings.get("references", {})
    require(isinstance(services, dict) and isinstance(references, dict),
            "Use service and reference objects keyed by resource name.")
    fields = {"repository", "path", "environment"} if manifest else {"repository", "path"}
    for key, service in services.items():
        require(is_name(key) and isinstance(service, dict) and service.keys() == fields,
                "Each Aspire resource needs a lowercase name, a registered repository and a project path.")
        repo = service["repository"]
        path = service["path"]
        require(isinstance(repo, str) and repo and repo.isprintable() and public_path(path)
                and path.casefold().endswith(PROJECT_EXTENSIONS),
                "Use a registered repository ID and a repository-relative project path.")
        if manifest:
            require(service["environment"] == environment(repo), "Invalid Lens AppHost environment binding.")
    for consumer, dependencies in references.items():
        require(is_name(consumer) and isinstance(dependencies, list) and all(is_name(item) for item in dependencies)
                and consumer not in dependencies and len(set(dependencies)) == len(dependencies),
                "Provide a list of distinct dependency resource names for each consumer.")
    if manifest:
        require(services and all(name in services and services.keys() >= set(needs)
                                 for name, needs in references.items()),
                "Each reference must connect two selected Aspire resources.")


def current(target, product=None):
    if not local(target).exists():
        return None, None
    require(target.is_dir(), "This AppHost location is already in use.")
    path = local(target / MANIFEST)
    require(path.is_file(), "This AppHost has no Lens manifest. Preserve it and choose a different name.")
    raw = path.read_bytes()
    manifest = json.loads(raw, object_pairs_hook=unique_fields)
    if product is not None and isinstance(manifest, dict) and manifest.get("product") != product:
        return None, None
    validate(manifest, manifest=True)
    require(manifest["name"] == target.name, "The Lens manifest does not match this AppHost folder.")
    for name, expected in SCAFFOLD.items():
        path = local(target / name)
        require(path.is_file() and path.read_bytes().replace(b"\r\n", b"\n") == expected,
                "This AppHost contains existing or edited files. Preserve it and choose a different name.")
    return digest(raw), manifest


def proposed(settings, previous):
    require(not previous or settings["product"] == previous["product"],
            "This AppHost belongs to another product. Choose a different name.")
    services = dict(previous["services"]) if previous else {}
    for name, service in settings.get("services", {}).items():
        services[name] = dict(service, environment=environment(service["repository"]))
    references = dict(previous["references"]) if previous else {}
    references.update(settings.get("references", {}))
    manifest = {"version": 1, "name": settings["name"], "product": settings["product"],
                "services": services, "references": references}
    validate(manifest, manifest=True)
    require(len({(item["repository"], item["path"]) for item in services.values()}) == len(services),
            "Select each project under a single resource name.")
    return manifest


def memberships(map_path, product):
    fingerprint, mapping = read_map(map_path)
    require(product in mapping["products"], "Choose a registered product for the AppHost.")
    return fingerprint, {entry["id"] for entry in mapping["repositories"] if product in entry["products"]}


def check_product(map_path, manifest):
    fingerprint, members = memberships(map_path, manifest["product"])
    require(all(service["repository"] in members for service in manifest["services"].values()),
            "Choose service repositories registered to this product.")
    return fingerprint, members


def managed(home, product):
    """Return the verified Lens AppHost manifests for one product."""
    root = local(home / "aspire")
    if not root.exists():
        return []
    require(root.is_dir(), "The Aspire AppHost location is already in use.")
    hosts = []
    for target in sorted(root.iterdir()):
        if not is_name(target.name) or not target.is_dir() or not (target / MANIFEST).exists():
            continue
        _, manifest = current(target, product)
        if manifest is not None:
            check_product(home / "lens-repositories.json", manifest)
            hosts.append(manifest)
    return hosts


def evidence(manifest, checkouts, candidates, members):
    observed = {(entry["repository"], entry["path"]) for entry in candidates["services"]}
    pairs = {(entry["repository"], entry["path"]) for entry in manifest["services"].values()}
    require(pairs <= observed, "Choose service projects found on local main in the registered repositories.")
    repositories = sorted({repository for repository, _ in pairs})
    return {
        "source": {repo: checkouts[repo].main for repo in repositories},
        "existing": [item for item in candidates["existing"] if item["repository"] in members],
    }


def environment_for(home, name, checkouts):
    """Resolve only local process bindings for a verified managed AppHost."""
    require(is_name(name) and not DOS_NAME.fullmatch(name), "Use a portable lowercase AppHost name.")
    _, manifest = current(local(home / "aspire" / name))
    require(manifest is not None, "No verified Lens AppHost with this name.")
    _, members = check_product(home / "lens-repositories.json", manifest)
    selected = {service["repository"] for service in manifest["services"].values()}
    scoped = {repo: checkout for repo, checkout in checkouts.items() if repo in selected}
    evidence(manifest, scoped, discover(scoped), members)
    bindings = {}
    for service in manifest["services"].values():
        checkout = scoped[service["repository"]]
        require(local(checkout.root / service["path"]).is_file(),
                "Restore the selected service project in its trusted local checkout before running the AppHost.")
        bindings[service["environment"]] = str(checkout.root)
    return bindings


def publish(target, manifest, previous):
    if previous:
        store(target / MANIFEST, manifest)
        return
    local(target.parent).mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".lens-apphost-", dir=target.parent) as folder:
        stage = Path(folder) / target.name
        stage.mkdir()
        for name, data in SCAFFOLD.items():
            (stage / name).write_bytes(data)
        store(stage / MANIFEST, manifest)
        require(not local(target).exists(), "An AppHost appeared after approval. Preserve the current folder.")
        stage.rename(target)


def run_apphosts(manager, action, checkouts, settings=None, revision=None):
    """Run within the setup writer lock."""
    candidates = discover(checkouts)
    if action == "apphost-candidates":
        return candidates
    state = local(manager.folder / "apphost.json")
    if action == "apphost-propose":
        validate(settings)
        relative = f"aspire/{settings['name']}"
        target = local(manager.home / relative)
        baseline, previous = current(target)
        manifest = proposed(settings, previous)
        fingerprint, members = check_product(manager.map_path, manifest)
        draft = {"context": manager.context, "nonce": uuid.uuid4().hex, "baseline": baseline,
                 "map": fingerprint,
                 "manifest": manifest, "evidence": evidence(manifest, checkouts, candidates, members)}
        token = digest(encode(draft))
        store(state, draft)
        return {"status": "pending", "directory": relative, "revision": token,
                "proposal": manifest, "evidence": draft["evidence"]}

    require(action == "apphost-approve" and state.is_file(), "No AppHost proposal in this setup context.")
    draft = json.loads(state.read_bytes(), object_pairs_hook=unique_fields)
    require(manager.context == draft["context"] and digest(encode(draft)) == revision,
            "Stale Aspire AppHost approval. Review a fresh proposal.")
    manifest = draft["manifest"]
    validate(manifest, manifest=True)
    fingerprint, members = check_product(manager.map_path, manifest)
    relative = f"aspire/{manifest['name']}"
    target = local(manager.home / relative)
    baseline, previous = current(target)
    require(draft["map"] == fingerprint and draft["evidence"] == evidence(manifest, checkouts, candidates, members),
            "The AppHost or service evidence changed. Review a fresh proposal.")
    if previous != manifest:
        require(draft["baseline"] == baseline,
                "The AppHost or service evidence changed. Review a fresh proposal.")
        publish(target, manifest, previous)
    require(current(target)[1] == manifest, "The AppHost does not match the approved proposal.")
    return {"status": "saved", "directory": relative, "revision": revision, "apphost": manifest}
