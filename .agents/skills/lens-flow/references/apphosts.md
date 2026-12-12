# Aspire AppHosts in the Home Repo

Set up a local-development AppHost when a product has services that should run together. Run Setup Lens `apphost-candidates` from the Home Repo. It looks for .NET Web and Worker projects, Node.js, Python, Go, Java, Rust, containers and other executable workloads on the registered checkouts' local `main`. Confirm how the group should run and which services consume which endpoints. Bring detected existing AppHosts into that discussion. Their startup configuration, resources and dependencies need a separate migration plan.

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
