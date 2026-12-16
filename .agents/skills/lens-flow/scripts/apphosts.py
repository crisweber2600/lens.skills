"""Discover and propose optional Home Repo Aspire AppHosts without running source code."""

import json
from itertools import chain
import re
import tempfile
import uuid
from pathlib import PurePosixPath, Path
from xml.etree import ElementTree

from registration import digest, encode, local, read_map, replace_private, require, store, unique_fields
from wiki_git import public_path


MANIFEST = "lens-apphost.json"
PROJECT_EXTENSIONS = (".csproj", ".fsproj", ".vbproj")
NAME = re.compile(r"[a-z][a-z0-9]*(?:-[a-z0-9]+)*\Z")
DOS_NAME = re.compile(r"(?:con|prn|aux|nul|com[1-9]|lpt[1-9])\Z")
LAUNCH_KINDS = {"node", "python", "go", "java", "rust", "executable", "container"}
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
LEGACY_PROGRAM = """using System.Text.Json;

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
PROGRAM = """using System.Text.Json;

var manifest = Path.Combine(AppContext.BaseDirectory, "lens-apphost.json");
using var settings = JsonDocument.Parse(File.ReadAllText(manifest));
var builder = DistributedApplication.CreateBuilder(args);
var consumers = new Dictionary<string, IResourceBuilder<IResourceWithEnvironment>>();
var projects = new Dictionary<string, IResourceBuilder<ProjectResource>>();
var endpoints = new Dictionary<string, EndpointReference>();

foreach (var service in settings.RootElement.GetProperty("services").EnumerateObject())
{
    var spec = service.Value;
    var variable = spec.GetProperty("environment").GetString()!;
    var checkout = Environment.GetEnvironmentVariable(variable);
    if (string.IsNullOrEmpty(checkout) || !Path.IsPathFullyQualified(checkout))
        throw new InvalidOperationException($"Set {variable} to the absolute root of the trusted service checkout.");

    var path = Path.Combine(checkout, spec.GetProperty("path").GetString()!);
    if (!File.Exists(path))
        throw new InvalidOperationException($"The source for '{service.Name}' is missing under {variable}.");

    if (!spec.TryGetProperty("kind", out var kind))
    {
        var project = builder.AddProject(service.Name, path);
        consumers.Add(service.Name, project);
        projects.Add(service.Name, project);
        continue;
    }

    var launch = spec.GetProperty("launch");
    var cwd = launch.TryGetProperty("cwd", out var directory)
        ? Path.GetFullPath(directory.GetString()!, checkout)
        : Path.GetDirectoryName(path)!;
    int? targetPort = launch.TryGetProperty("targetPort", out var port) ? port.GetInt32() : null;

    if (kind.GetString() == "container")
    {
        var resource = builder.AddDockerfile(service.Name, cwd, Path.GetRelativePath(cwd, path));
        if (targetPort is not null)
        {
            resource.WithHttpEndpoint(targetPort: targetPort);
            endpoints.Add(service.Name, resource.GetEndpoint("http"));
        }
        consumers.Add(service.Name, resource);
        continue;
    }

    var command = launch.GetProperty("executable").GetString()!;
    var arguments = launch.GetProperty("args").EnumerateArray().Select(arg => arg.GetString()!).ToArray();
    var executable = builder.AddExecutable(service.Name, command, cwd, arguments);
    var portEnv = launch.TryGetProperty("portEnv", out var env) ? env.GetString() : null;
    if (targetPort is not null || portEnv is not null)
    {
        executable.WithHttpEndpoint(targetPort: targetPort, env: portEnv);
        endpoints.Add(service.Name, executable.GetEndpoint("http"));
    }
    consumers.Add(service.Name, executable);
}

foreach (var consumer in settings.RootElement.GetProperty("references").EnumerateObject())
{
    foreach (var dependency in consumer.Value.EnumerateArray())
    {
        var name = dependency.GetString()!;
        if (projects.TryGetValue(name, out var project))
            consumers[consumer.Name].WithReference(project);
        else
            consumers[consumer.Name].WithReference(endpoints[name]);
    }
}

builder.Build().Run();
"""
SCAFFOLD = {
    "AppHost.csproj": PROJECT.encode(),
    "Program.cs": PROGRAM.encode(),
    ".gitignore": b"bin/\nobj/\n.aspire/\n",
}


def discover(checkouts):
    from polyglot import is_workload, lookups, manifest_kind, needs_aspire

    services = []
    existing = []
    workloads = []
    for repository, checkout in sorted(checkouts.items()):
        projects, manifests = {}, {}
        for path in checkout.paths:
            filename = path.rpartition("/")[2].casefold()
            script = filename.startswith("apphost.") and filename.endswith((".cs", ".ts", ".mts", ".go"))
            if script or filename.endswith(PROJECT_EXTENSIONS):
                projects[path] = script
            if kind := manifest_kind(filename):
                manifests[path] = kind
        checkout.prefetch(chain(projects, manifests))
        for path, script in sorted(projects.items()):
            candidate = {"repository": repository, "path": path}
            if script:
                source = checkout.blob_text(path) or ""
                if re.search(r"DistributedApplication\.CreateBuilder|createBuilder|aspire\.CreateBuilder", source):
                    existing.append(candidate)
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
        for path, kind in sorted(manifests.items()):
            if is_workload(path, kind, checkout):
                workloads.append(dict(repository=repository, path=path, kind=kind))
    services.extend(workloads)
    return {"services": services, "existing": existing, "lookups": lookups(services, checkouts),
            "applicable": any(needs_aspire(item, checkouts) for item in existing + services)}


def is_name(value):
    return isinstance(value, str) and len(value) <= 63 and NAME.fullmatch(value)


def environment(repository):
    return "LENS_ASPIRE_REPO_" + digest(repository.encode())[:20].upper()


def working_directory(service):
    return service["launch"].get("cwd", PurePosixPath(service["path"]).parent.as_posix())


def validate_launch(service):
    kind = service["kind"]
    launch = service["launch"]
    require(isinstance(kind, str) and kind in LAUNCH_KINDS and isinstance(launch, dict),
            "Provide a supported Aspire service kind and explicit launch settings.")
    fields = {"cwd", "targetPort"}
    if kind != "container":
        fields |= {"executable", "args", "portEnv"}
        command = launch.get("executable")
        args = launch.get("args")
        require(isinstance(command, str) and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.+-]*", command),
                "Use an executable name from PATH without a shell command or local path.")
        require(isinstance(args, list) and all(isinstance(arg, str) and (not arg or arg.isprintable())
                and "\\" not in arg and not re.search(r"(?:^|=)(?:[A-Za-z]:)?/", arg) for arg in args),
                "Provide a portable argument array without local absolute paths.")
    require(launch.keys() <= fields, "Unsupported Aspire launch field for this service kind.")
    cwd = working_directory(service)
    require(cwd == "." or public_path(cwd), "Use a repository-relative working directory.")
    if kind == "container":
        require(cwd == "." or cwd in {parent.as_posix() for parent in PurePosixPath(service["path"]).parents},
                "The Dockerfile must be within the chosen build context.")
    if "targetPort" in launch:
        port = launch["targetPort"]
        require(type(port) is int and 1 <= port <= 65535, "Use an HTTP target port between 1 and 65535.")
    if "portEnv" in launch:
        env = launch["portEnv"]
        require(isinstance(env, str) and re.fullmatch(r"[A-Z_][A-Z0-9_]*", env),
                "Use a portable uppercase port environment variable name.")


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
        require(is_name(key) and isinstance(service, dict)
                and service.keys() in (fields, fields | {"kind", "launch"}),
                "Each Aspire resource needs a lowercase name, a registered repository and a source path.")
        repo = service["repository"]
        path = service["path"]
        require(isinstance(repo, str) and repo and repo.isprintable() and public_path(path),
                "Use a registered repository ID and a repository-relative source path.")
        if "kind" in service:
            validate_launch(service)
        else:
            require(path.casefold().endswith(PROJECT_EXTENSIONS), "Select a .NET service project file.")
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
        for dependency in {item for dependencies in references.values() for item in dependencies}:
            service = services[dependency]
            require("kind" not in service or {"targetPort", "portEnv"} & service["launch"].keys(),
                    "Provide an HTTP endpoint for each referenced non-.NET service.")


def current(target, product=None):
    if not local(target).exists():
        return None, None
    require(target.is_dir(), "This AppHost location is already in use.")
    path = local(target / MANIFEST)
    require(path.is_file(), "This AppHost has no Lens manifest. Preserve it and review its existing wiring.")
    raw = path.read_bytes()
    manifest = json.loads(raw, object_pairs_hook=unique_fields)
    if product is not None and isinstance(manifest, dict) and manifest.get("product") != product:
        return None, None
    validate(manifest, manifest=True)
    require(manifest["name"] == target.name, "The Lens manifest does not match this AppHost folder.")
    for name, expected in SCAFFOLD.items():
        path = local(target / name)
        content = path.read_bytes().replace(b"\r\n", b"\n") if path.is_file() else None
        if (name == "Program.cs" and content == LEGACY_PROGRAM.encode()
            and all("kind" not in service for service in manifest["services"].values())):
            continue
        require(content == expected,
                "This AppHost contains existing or edited files. Preserve it and review its existing wiring.")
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


def native_host_present(home):
    """Unassigned native hosts require review before creating a second host."""
    root = local(home / "aspire")
    folders = [home]
    if root.is_dir():
        folders.append(root)
        for entry in root.iterdir():
            if entry.is_dir() and not (local(entry) / MANIFEST).exists():
                folders.append(entry)
    markers = {"aspire.config.json", "apphost.cs", "apphost.go", "apphost.mts", "apphost.ts",
               "apphost.csproj"}
    return any(entry.name.casefold() in markers or entry.name.casefold().endswith(".apphost.csproj")
               for folder in folders for entry in folder.iterdir())


def wiring_workflow(home, product, candidates, checkouts, members):
    """Prepare the product's local skill handoff. Only the harness can run a skill."""
    from aspire_setup import aspireify_available
    from polyglot import is_application_path

    workflow = {"product": product, "managed": [],
                "unavailable": sorted(members.keys() - checkouts.keys())}
    try:
        hosts = managed(home, product)
        native = not hosts and candidates["applicable"] and native_host_present(home)
    except (OSError, ValueError, RuntimeError, KeyError, TypeError):
        return dict(workflow, action="inspect", reason="Preserve the existing AppHost and review its files before wiring.")
    if hosts:
        return dict(workflow, action="extend", managed=[host["name"] for host in hosts])
    if not candidates["applicable"]:
        return dict(workflow, action="inspect" if candidates["services"] or workflow["unavailable"] else "skip")
    existing = native or any(is_application_path(host) for host in candidates["existing"])
    action = "review-existing" if existing else "wire"
    return dict(workflow, action=action, skill="aspireify", path=".agents/skills/aspireify/SKILL.md",
                available=aspireify_available(home))


def evidence(manifest, checkouts, candidates, members):
    observed = {(entry["repository"], entry["path"], entry.get("kind")) for entry in candidates["services"]}
    services = manifest["services"].values()
    identifiers = {(entry["repository"], entry["path"], entry.get("kind")) for entry in services}
    require(identifiers <= observed, "Choose service projects found on the local working trunk in the registered repositories.")
    for entry in services:
        if "kind" in entry:
            directory = working_directory(entry)
            require(directory == "." or any(path.startswith(directory + "/")
                                             for path in checkouts[entry["repository"]].paths),
                    "Choose a working directory found on the service repository's local working trunk.")
    repositories = sorted({item["repository"] for item in services})
    return {
        "source": {repo: checkouts[repo].revision for repo in repositories},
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
        if "kind" in service:
            require(local(checkout.root / working_directory(service)).is_dir(),
                    "Restore the selected working directory in its trusted local checkout before running the AppHost.")
        bindings[service["environment"]] = str(checkout.root)
    return bindings


def publish(target, manifest, previous):
    if previous:
        program = local(target / "Program.cs")
        if (any("kind" in service for service in manifest["services"].values())
            and program.read_bytes().replace(b"\r\n", b"\n") == LEGACY_PROGRAM.encode()):
            # Install the backward-compatible entry point before publishing its first polyglot manifest.
            with tempfile.TemporaryDirectory(prefix=".lens-apphost-", dir=target.parent) as folder:
                stage = Path(folder) / "Program.cs"
                stage.write_bytes(SCAFFOLD["Program.cs"])
                replace_private(stage, program)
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
