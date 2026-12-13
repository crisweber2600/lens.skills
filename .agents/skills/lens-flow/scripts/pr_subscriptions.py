"""Plan, install and verify PR worker subscriptions in an approved repository scope."""

import os
import re
import uuid
from urllib.parse import urlsplit

import pr_setup
from pr_providers import GUID, Provider, ProviderError, _field, _identity
from registration import digest, encode, local, require, store

GITHUB_EVENTS = ("pull_request", "push", "check_run")
ADO_GIT_EVENTS = ("git.pullrequest.created", "git.pullrequest.updated", "git.push")
ADO_VERSION = "1.0-preview.1"
ADO_CONSUMER = {"publisherId": "tfs", "consumerId": "webHooks", "consumerActionId": "httpRequest"}
REJECTED = {"Provider returned HTTP " + code for code in ("400", "401", "403", "404", "422")}


def endpoint_for(value, key):
    error = "Use a canonical HTTPS URL ending in /lens/<repository ID>, with no credentials, query or fragment."
    require(isinstance(value, str) and value.isascii() and len(value) <= 2048, error)
    try:
        parts = urlsplit(value)
        port = parts.port
    except ValueError:
        raise ValueError(error) from None
    host = parts.hostname or ""
    labels = host.split(".")
    require(
        len(labels) >= 2 and all(re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", label)
                                 for label in labels)
        and (port is None or 0 < port <= 65535)
        and value == "https://" + host + (f":{port}" if port not in (None, 443) else "") + "/lens/" + key,
        error,
    )
    return value


def credential(install):
    admin = os.environ.get("LENS_HOOK_ADMIN_TOKEN", "")
    review = os.environ.get("LENS_REVIEW_TOKEN", "")
    secret = os.environ.get("LENS_WEBHOOK_SECRET", "")
    require(re.fullmatch(r"[!-~]+", admin) and admin not in (review, secret),
            "Set a separate LENS_HOOK_ADMIN_TOKEN for provider subscription access.")
    if install:
        require(re.fullmatch(r"[!-~]{32,256}", secret) and secret != review,
                "Set a distinct 32–256 character LENS_WEBHOOK_SECRET using visible ASCII.")
    return admin, secret


class Subscriptions:
    def __init__(self, config, endpoint, token):
        self.client = Provider(config, token)
        self.endpoint = endpoint
        if self.client.github:
            self.path = self.client.repo_path + "/hooks"
            actual = _identity(_field(self.client._get(self.client.repo_path), "full_name"))
            require(actual == self.client.repository.casefold(), "GitHub returned a different repository.")
            self.expected = {"repository": {
                "name": "web", "active": True, "events": list(GITHUB_EVENTS),
                "config": {"url": endpoint, "content_type": "json", "insecure_ssl": "0"},
            }}
        else:
            self.path = self.client.org_path + "/_apis/hooks/subscriptions"
            self.expected = self.ado_specs()

    def ado_specs(self):
        repo = self.client._get(self.client.repo_path)
        repo_id = _identity(_field(repo, "id"))
        project = _identity(_field(repo, "project", "id"))
        _, project_name, repo_name = self.client.repository.casefold().split("/")
        require(
            re.fullmatch(GUID, repo_id) and re.fullmatch(GUID, project)
            and repo_name in (repo_id, _identity(_field(repo, "name")))
            and project_name in (project, _identity(_field(repo, "project", "name"))),
            "Azure DevOps returned a different project or repository.",
        )
        filters = {kind: {"repository": repo_id} for kind in ADO_GIT_EVENTS}
        names = set()
        definitions = self.client.project_path + "/_apis/build/definitions"
        for check in self.client.checks:
            definition = self.client._get(f"{definitions}/{check}")
            name = _field(definition, "name")
            require(
                _identity(_field(definition, "id")) == check
                and _identity(_field(definition, "project", "id")) == project
                and _identity(_field(definition, "repository", "id")) == repo_id
                and _field(definition, "repository", "type") == "TfsGit"
                and isinstance(name, str) and name.strip() and name == name.strip(),
                "Azure DevOps build definition does not match the approved repository.",
            )
            rows = self.client._rows(definitions, {"name": name})
            matches = [_identity(row.get("id")) for row in rows if _identity(row.get("name")) == name.casefold()]
            require(matches == [check] and name.casefold() not in names,
                    "Azure DevOps build definition name is ambiguous in the project.")
            names.add(name.casefold())
            filters[f"build.complete:{check}"] = {"definitionName": name}
        return {
            key: {
                **ADO_CONSUMER,
                "eventType": key.split(":")[0],
                "resourceVersion": ADO_VERSION,
                "status": "enabled",
                "publisherInputs": {"projectId": project, **inputs},
                "consumerInputs": {"url": self.endpoint, "basicAuthUsername": "lens", "resourceDetailsToSend": ""},
            }
            for key, inputs in filters.items()
        }

    def id_of(self, record):
        value = _field(record, "id")
        if self.client.github:
            require(type(value) is int and value > 0, "GitHub returned an invalid webhook ID.")
            return value
        value = _identity(value)
        require(re.fullmatch(GUID, value), "Azure DevOps returned an invalid subscription ID.")
        return value

    def matches(self, record, spec):
        if self.client.github:
            events = record.get("events")
            return (
                record.get("name") == "web" and record.get("active") is True
                and isinstance(events, list) and all(isinstance(event, str) for event in events)
                and sorted(events) == sorted(GITHUB_EVENTS)
                and _field(record, "config", "url") == self.endpoint
                and _field(record, "config", "content_type") == "json"
                and str(_field(record, "config", "insecure_ssl")) == "0"
            )
        inputs = record.get("publisherInputs")
        if not isinstance(inputs, dict):
            return False
        filters = {k: v for k, v in inputs.items() if k not in {"hostId", "tfsSubscriptionId"} and v != ""}
        return (
            all(record.get(k) == v for k, v in ADO_CONSUMER.items())
            and record.get("eventType") == spec["eventType"]
            and record.get("resourceVersion") == ADO_VERSION
            and record.get("status", "enabled") == "enabled"
            and filters == spec["publisherInputs"]
            and _field(record, "consumerInputs", "url") == self.endpoint
            and _field(record, "consumerInputs", "basicAuthUsername") == "lens"
            and _field(record, "consumerInputs", "resourceDetailsToSend") in (None, "")
        )

    def discover(self):
        found = {}
        field = "config" if self.client.github else "consumerInputs"
        query = {} if self.client.github else ADO_CONSUMER
        endpoint = urlsplit(self.endpoint)
        for row in self.client._rows(self.path, query):
            url = _field(row, field, "url")
            try:
                candidate = urlsplit(url) if isinstance(url, str) else None
                same_route = (candidate is not None and candidate.scheme == endpoint.scheme
                              and candidate.hostname == endpoint.hostname
                              and (candidate.port or 443) == (endpoint.port or 443)
                              and candidate.path == endpoint.path)
            except ValueError:
                same_route = False
            if not same_route:
                continue
            key_matches = [key for key, spec in self.expected.items() if self.matches(row, spec)]
            require(len(key_matches) == 1 and key_matches[0] not in found,
                    "The endpoint already has a conflicting or duplicate provider subscription.")
            key = key_matches[0]
            identifier = self.id_of(row)
            readback = self.client._get(f"{self.path}/{identifier}")
            require(self.id_of(readback) == identifier and self.matches(readback, self.expected[key]),
                    "Provider subscription changed or failed readback.")
            found[key] = identifier
        return found

    def create(self, key, secret):
        spec = self.expected[key]
        if self.client.github:
            body = {**spec, "config": {**spec["config"], "secret": secret}}
        else:
            body = {**spec, "consumerInputs": {**spec["consumerInputs"], "basicAuthPassword": secret}}
        return self.id_of(self.client._write(self.path, "POST", body))


def result(plan, status, subscriptions=None):
    data = {
        "status": status, "revision": plan["revision"], "profileRevision": plan["profileRevision"],
        "repository": plan["id"], "target": plan["target"], "provider": plan["provider"],
        "endpoint": plan["endpoint"], "events": plan["events"], "delivery": "test-required",
    }
    if plan["provider"] == "ado":
        data["buildDefinitions"] = plan["buildDefinitions"]
    if subscriptions is not None:
        data["subscriptions"] = subscriptions
    return data


def configure(manager, args):
    key = args.repository
    profile = pr_setup.current(manager, key)
    config = profile["config"]
    github = config["provider"] == "github"
    folder = pr_setup.directory(manager, key)
    pending = local(folder / "hook-plan.json")
    active = local(folder / "hook-consent.json")
    intent = {
        "context": manager.context, "id": key, "profileRevision": profile["revision"],
        "provider": config["provider"], "target": config["repository"],
        "events": list(GITHUB_EVENTS if github else (*ADO_GIT_EVENTS, "build.complete")),
        "buildDefinitions": [] if github else config["checks"],
    }
    if args.action == "pr-hook-plan":
        endpoint = endpoint_for(args.endpoint, key)
        if active.exists():
            require(pr_setup.read(active)["plan"]["endpoint"] == endpoint,
                    "An installation used a different endpoint. Reconcile it with the provider before migrating.")
        body = dict(intent, endpoint=endpoint, nonce=uuid.uuid4().hex)
        plan = dict(body, revision=digest(encode(body)))
        store(pending, plan)
        return result(plan, "pending")

    install = args.action == "pr-hook-install"
    require(install or args.action == "pr-hook-verify", "Unknown subscription action.")
    source = pending if install else active
    require(source.is_file(), "Plan and explicitly install the provider subscriptions first.")
    state = pr_setup.read(active) if active.exists() else None
    plan = pr_setup.read(pending) if install else state["plan"]
    body = dict(intent, endpoint=endpoint_for(plan["endpoint"], key), nonce=plan["nonce"])
    require(dict(body, revision=digest(encode(body))) == plan,
            "The subscription proposal or approved PR profile has changed. Create a new plan.")
    if install:
        require(args.revision == plan["revision"], "Use the exact revision from the subscription proposal.")
    if state:
        require(state["plan"]["endpoint"] == plan["endpoint"], "An installation used a different endpoint.")
    token, secret = credential(install)
    try:
        return reconcile(config, plan, state, active, token, secret, install)
    except ProviderError as error:
        raise ValueError(str(error)) from None


def reconcile(config, plan, state, active, token, secret, install):
    hooks = Subscriptions(config, plan["endpoint"], token)
    scope = digest(encode(hooks.expected))
    journal = {} if state is None else state["journal"]
    require(state is None or state["scope"] == scope,
            "Provider subscription scope changed. Check the existing hooks before proceeding.")
    found = hooks.discover()
    for key, identifier in journal.items():
        require(key in found and identifier in (None, found[key]),
                "An earlier subscription is missing, changed or awaiting readback. Inspect provider history before retrying.")
    if not install:
        require(found.keys() == hooks.expected.keys(), "Provider subscriptions are incomplete. Retry installation.")
        return result(plan, "verified", found)

    state = dict(plan=plan, scope=scope, journal=found.copy())
    store(active, state)
    for key in (key for key in hooks.expected if key not in found):
        state["journal"][key] = None
        store(active, state)
        try:
            state["journal"][key] = hooks.create(key, secret)
        except ProviderError as error:
            if str(error) in REJECTED:
                del state["journal"][key]
                store(active, state)
            raise
        store(active, state)
    confirmed = hooks.discover()
    require(confirmed == state["journal"], "Provider subscriptions did not read back. Inspect provider history before retrying.")
    return result(plan, "configured", confirmed)
