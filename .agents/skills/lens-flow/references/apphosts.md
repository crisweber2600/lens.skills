# Aspire AppHosts in the Home Repo

Run Setup Lens `apphost-candidates --product PRODUCT` from the Home Repo. It reads that product's checkouts on each configured local working trunk. Review its `workflow`, the actual start commands, existing AppHosts and Aspire configuration in the Home Repo and source repositories. Check for missing checkouts before claiming full coverage.

## Use Aspireify for existing applications

Treat a working application being brought into Aspire as brownfield, including a single service and a new registration of an older project. Follow [Microsoft's Aspire skills](https://aspire.dev/get-started/aspire-skills/) from this Home Repo.

| Workflow action | What to do |
| --- | --- |
| `wire` | Invoke the local `$aspireify` skill for the application's first AppHost. Check for a custom Home Repo host first. |
| `review-existing` | Inspect resources in the detected host. Use Aspireify to finish a bare skeleton. Preserve wired hosts and propose any migration separately. |
| `extend` | Reuse the product's managed host. Compare existing services and references before proposing additions. |
| `inspect` or `skip` | Honor any `reason` first. Preserve and review an edited host before changing it. Confirm ambiguous runtimes from source. Use Aspireify for a confirmed application needing a host. Leave empty products, docs and standalone tools alone. |

Read `.agents/skills/aspireify/SKILL.md` from the selected Home Repo and its relevant wiring references. If `available` is false, retry `aspire-setup` unless deferred. Preserve existing edits and report a blocked skill. Use only the project-local copy. The Python helper discovers candidates and writes reviewed settings. The harness runs Aspireify.

1. **Scan and propose.** Trace actual service calls, Compose dependencies, port and environment variable names, health checks and OpenTelemetry for the selected product across its checkouts. Keep secret values private. Propose the resource graph, compatible integrations and any service changes. Prefer the existing launch and configuration conventions.
2. **Wire the approved graph.** For a Lens-managed host, use Aspireify's graph as input to the proposal below. The approved writer creates the C# skeleton and applies the graph together. Never run `aspire init` over that output. For a native host needing a skeleton, use the Home Repo's `aspire-init` workflow for `aspire init` in the approved Home Repo destination, then hand the skeleton straight back to Aspireify. Reuse an existing skeleton. Never initialize in the application checkout, overwrite an existing host or edit `.aspire/modules/`. Source edits, new packages and migrations need explicit scope.
3. **Validate.** Reopen the host and compare each resource and reference with the approved proposal. For a managed host, check the product wiki diagram and private bindings too. When authorized to run services, follow Aspireify's validation guidance, wait for readiness and check a real call and its telemetry. Otherwise state that runtime verification remains pending. Keep the installed skill for future products.

## Write a managed proposal

[Look up integrations](aspire-integrations.md) before choosing resources. Confirm each distinct service against the source. Matching files can describe the same workload. The built-in generator supports C# AppHosts with project, executable and Dockerfile resources. For an existing TypeScript host or a specialized integration, propose a separate reviewed native change under `aspire/`. Preserve the project's existing language and configuration when that best serves the product.

Show the intent, startup commands, ports, proposed service names and reference directions before approval. Submit settings to `apphost-propose -` on standard input.

```json
{
  "name": "local-dev",
  "product": "product-id",
  "services": {
    "api": {"repository": "api-repository-id", "path": "src/Api/Api.csproj"},
    "web": {
      "repository": "web-repository-id",
      "path": "web/package.json",
      "kind": "node",
      "launch": {"executable": "node", "args": ["server.js"], "portEnv": "PORT"}
    }
  },
  "references": {"web": ["api"]}
}
```

After the user explicitly approves that proposal, call `apphost-approve REVISION` with its returned revision. The resulting project is `aspire/local-dev/AppHost.csproj`. For a later addition, use the same host name and product ID and propose the additional resources. Existing service settings and reference lists carry forward. Supplying a consumer's reference list replaces that list. An empty list clears it.

Use the candidate's `kind` for non-.NET services. For Node.js, Python, Go, Java, Rust and other executable workloads, specify the runtime executable available on `PATH` and its arguments as an array. Use the service's approved local startup command. The working directory defaults to the candidate file's directory. Use a repository-relative `launch.cwd` when the command runs elsewhere in that checkout. Omit local machine paths, credentials and shell expressions from shared settings.

For HTTP workloads, set `launch.portEnv` when the service reads a port from the environment. Use `launch.targetPort` when the service listens on a fixed port. Each referenced non-.NET service needs one of these settings. For Dockerfiles, use `kind: "container"`, an optional repository-relative `launch.cwd` for the build context, and `launch.targetPort` for an HTTP listener inside the container. Container execution requires a compatible container runtime.

The generated C# host uses the .NET 10 SDK and Aspire 13.6.5 to orchestrate the selected languages. For an approved local development run, use `apphost-env local-dev` to resolve the names in `lens-apphost.json` to trusted checkout roots. Keep this output private since it contains local paths. Set the returned bindings in the launch process's environment. Use the absolute CLI path from `aspire.cli` on registration or `cli` from `aspire-setup`. A fresh installation leaves shell profiles alone, so the CLI might be absent from `PATH`. In PowerShell, run `& $cli run --apphost aspire/local-dev/AppHost.csproj` with that path in `$cli`. Install the selected workloads' runtimes and dependencies for that development environment. Setup Lens stops after writing or inspecting the AppHost and its configuration. Running the generated host executes the services in the selected worktrees.

Aspire exposes referenced service endpoints to their consumers. Consumers can read the injected endpoints or use [Aspire service discovery](https://aspire.dev/fundamentals/service-discovery/).
