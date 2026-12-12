# Aspire AppHosts in the Home Repo

Set up a local-development AppHost when a product has services that should run together. Run Setup Lens `apphost-candidates` from the Home Repo. Candidates are SDK-style .NET Web and Worker projects found on the registered checkouts' local `main`. A committed project is evidence for a proposal. Confirm how the group should run and which services consume which endpoints. Bring detected existing AppHosts into that discussion. Their startup configuration, resources and dependencies need a separate migration plan.

Show the intent and the proposed service names and reference directions before approval. Submit settings to `apphost-propose -` on standard input.

```json
{
  "name": "local-dev",
  "product": "product-id",
  "services": {
    "api": {"repository": "api-repository-id", "path": "src/Api/Api.csproj"},
    "web": {"repository": "web-repository-id", "path": "src/Web/Web.csproj"}
  },
  "references": {"web": ["api"]}
}
```

After the user explicitly approves that proposal, call `apphost-approve REVISION` with its returned revision. The resulting project is `aspire/local-dev/AppHost.csproj`. For a later addition, use the same host name and product ID and propose the additional resources. Existing service settings and reference lists carry forward. Supplying a consumer's reference list replaces that list. An empty list clears it.

The generated host uses the .NET 10 SDK and Aspire 13.6.5. For an approved local development run, use `apphost-env local-dev` to resolve the names in `lens-apphost.json` to trusted checkout roots. Keep this output private since it contains local paths. Set the returned bindings in the environment of the process running `aspire run --apphost aspire/local-dev/AppHost.csproj`. Setup Lens stops after writing or inspecting the AppHost and its configuration. Running the generated host executes the services in the selected worktrees.

Aspire exposes referenced service endpoints to their consumers. Consumers can read the injected endpoints or use [Aspire service discovery](https://aspire.dev/fundamentals/service-discovery/).
