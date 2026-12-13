"""Authenticated, event-driven PR review. Run on the trusted side of an HTTPS proxy."""
import argparse
import base64
import hashlib
import hmac
from http.client import HTTPConnection, HTTPException
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import re
import secrets
import sqlite3
import subprocess
import sys
import threading
from contextlib import closing

sys.dont_write_bytecode = True
from bundle import check_install
from pr_providers import Provider, ProviderError
from pr_review import assess, confirmed
from pr_setup import current, directory, read
from registration import Registration, digest, local, locked, require, store, unique_fields

MAX_SIZE = 2 * 1024 * 1024


def number(value):
    require(type(value) is int and 0 < value <= 2147483647, "Invalid pull request number.")
    return value


def route(config, headers, body, secret):
    """Use the payload only for routing. Always read current state from the provider."""
    require(0 < len(body) <= MAX_SIZE and len(secret) >= 32, "Invalid request size or missing secret.")
    github = config["provider"] == "github"
    if github:
        signature = "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
        require(hmac.compare_digest(headers.get("X-Hub-Signature-256", ""), signature), "Bad signature.")
    else:
        expected = "Basic " + base64.b64encode(("lens:" + secret).encode()).decode()
        require(hmac.compare_digest(headers.get("Authorization", ""), expected), "Bad authorization.")
    event = json.loads(body, object_pairs_hook=unique_fields)
    repo = config["repository"].casefold()
    if github:
        kind = headers.get("X-GitHub-Event")
        delivery = headers["X-GitHub-Delivery"]
        require(event["repository"]["full_name"].casefold() == repo, "Wrong repository.")
        if kind == "ping":
            return None
        if kind == "pull_request":
            if event["action"] not in {"opened", "reopened", "synchronize", "edited", "ready_for_review",
                                       "converted_to_draft", "auto_merge_enabled", "auto_merge_disabled"}:
                return None
            pr = number(event["number"])
        elif kind == "push" and event["ref"].startswith("refs/heads/"):
            pr = None
        elif kind == "check_run" and event["action"] == "completed":
            check = event["check_run"]
            if f'{check["name"]}@{check["app"]["id"]}' not in config["checks"]:
                return None
            pr = None
        else:
            return None
    else:
        kind, resource, delivery = event["eventType"], event["resource"], event["id"]
        _, project_name, repository_name = repo.split("/")
        def matches(entity, expected):
            return any(str(entity.get(field, "")).casefold() == expected for field in ("name", "id"))
        if kind == "build.complete":
            if str(resource["definition"]["id"]) not in config["checks"]:
                return None
            project = resource.get("project") or resource["definition"].get("project")
            if project:
                require(matches(project, project_name), "Wrong project.")
            pr = None
        elif kind in {"git.pullrequest.created", "git.pullrequest.updated", "git.push"}:
            source = resource["repository"]
            require(matches(source["project"], project_name) and matches(source, repository_name),
                    "Wrong project or repository.")
            pr = None if kind == "git.push" else number(resource["pullRequestId"])
        else:
            return None
    require(re.fullmatch("[a-zA-Z0-9-]{1,128}", delivery), "Missing delivery ID.")
    return delivery, digest(body), pr


def queue(folder):
    db = sqlite3.connect(local(folder / "events.db"), timeout=10)
    db.execute("""CREATE TABLE IF NOT EXISTS events(
        delivery TEXT PRIMARY KEY, body TEXT, pr INTEGER, state TEXT, result TEXT)""")
    return db


def enqueue(folder, event):
    if event is None:
        return "ignored"
    delivery, checksum, pr = event
    with closing(queue(folder)) as db, db:
        created = db.execute("INSERT OR IGNORE INTO events VALUES(?,?,?,'pending',NULL)",
                             (delivery, checksum, pr)).rowcount
        prior = db.execute("SELECT body FROM events WHERE delivery=?", (delivery,)).fetchone()
        require(prior[0] == checksum, "Delivery ID reused with different contents.")
        return "queued" if created else "duplicate"


def drain(manager, key, profile, client, retry=False):
    folder = directory(manager, key)
    with closing(queue(folder)) as db:
        if retry:
            with db:
                db.execute("UPDATE events SET state='pending' WHERE state='failed'")
        while True:
            row = db.execute("SELECT delivery,pr FROM events WHERE state='pending' ORDER BY rowid LIMIT 1").fetchone()
            if not row:
                return
            event, pr = row
            results = []
            failed = False
            try:
                prs = [pr] if pr else list(dict.fromkeys(client.open_prs()))
                for item in prs:
                    try:
                        results.append(assess(manager, key, profile, client, number(item), retry=retry))
                    except (ValueError, KeyError, AttributeError, TypeError, OSError, ProviderError,
                            subprocess.SubprocessError) as exc:
                        failed = True
                        results.append({"number": item, "state": "failed", "error": type(exc).__name__})
            except (ValueError, OSError, ProviderError, KeyError, TypeError, AttributeError) as exc:
                failed = True
                results.append({"state": "failed", "error": type(exc).__name__})
            with db:
                db.execute("UPDATE events SET state=?,result=? WHERE delivery=?",
                           ("failed" if failed else "processed", json.dumps(results), event))
            print(json.dumps({"delivery": event, "results": results}), flush=True)


def signature(token, body):
    return hmac.new(token.encode(), body, hashlib.sha256).hexdigest()


def verify_live(folder, profile, pr, merge):
    """The required merge job calls the running trusted worker on every attempt."""
    listener = read(folder / "listener.json")
    require(listener["profile"] == profile["revision"], "Restart the worker under the current profile.")
    token = listener["token"]
    nonce = secrets.token_hex(32)
    body = json.dumps(dict(pr=pr, merge=merge, nonce=nonce)).encode()
    conn = HTTPConnection("127.0.0.1", listener["port"], timeout=90)
    try:
        conn.request("POST", "/_verify", body, {"X-Lens-Verify": signature(token, body)})
        response = conn.getresponse()
        data = response.read(65536)
        require(response.status == 200 and
                hmac.compare_digest(response.getheader("X-Lens-Readback", ""), signature(token, data)),
                "Current worker could not confirm this exact approval.")
        reply = json.loads(data, object_pairs_hook=unique_fields)
        require(reply["nonce"] == nonce and reply["result"]["pair"]["merge"] == merge
                and reply["result"]["number"] == pr, "Stale worker response.")
        return reply["result"]
    finally:
        conn.close()


def serve(manager, key, profile, client, port, secret):
    require(len(secret) >= 32, "Provide a separate webhook secret of at least 32 characters.")
    folder = directory(manager, key)
    wake = threading.Event()
    stop = threading.Event()
    token = secrets.token_hex(32)

    class Receiver(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            try:
                require(self.path in ("/lens/" + key, "/_verify"), "Wrong route.")
                require(not self.headers.get("Transfer-Encoding") and
                        len(self.headers.get_all("Content-Length", [])) == 1, "Expected a single length.")
                size = int(self.headers["Content-Length"])
                require(0 < size <= MAX_SIZE, "Invalid size.")
                body = self.rfile.read(size)
                require(len(body) == size, "Incomplete event.")
                if self.path == "/_verify":
                    require(hmac.compare_digest(self.headers.get("X-Lens-Verify", ""), signature(token, body)),
                            "Unauthorized verifier.")
                    request = json.loads(body, object_pairs_hook=unique_fields)
                    require(profile == current(manager, key), "Worker profile is stale.")
                    result = confirmed(manager, key, client, number(request["pr"]), request["merge"])
                    require(profile == current(manager, key), "Worker profile is stale.")
                    data = json.dumps(dict(result=result, nonce=request["nonce"])).encode()
                    self.send_response(200)
                    self.send_header("X-Lens-Readback", signature(token, data))
                    self.end_headers()
                    self.wfile.write(data)
                    return
                event = route(profile["config"], self.headers, body, secret)
                try:
                    active = current(manager, key) == profile
                except (ValueError, OSError, TypeError, KeyError):
                    active = False
                if not active:
                    self.send_response(503)
                    self.end_headers()
                    return
                if enqueue(folder, event) == "queued":
                    wake.set()
                self.send_response(202)
            except (ValueError, TypeError, AttributeError, KeyError, RecursionError):
                self.send_response(400)
            except (OSError, sqlite3.Error, ProviderError):
                self.send_response(503)
            self.end_headers()

    def process():
        try:
            while not stop.is_set():
                wake.wait()
                wake.clear()
                if not stop.is_set():
                    drain(manager, key, profile, client)
        finally:
            server.shutdown()

    with ThreadingHTTPServer(("127.0.0.1", port), Receiver) as server:
        store(folder / "listener.json", dict(profile=profile["revision"], port=server.server_port, token=token))
        worker = threading.Thread(target=process, daemon=True)
        wake.set()
        worker.start()
        print(json.dumps({"listening": server.server_port, "endpoint": "/lens/" + key}), flush=True)
        try:
            server.serve_forever()
        finally:
            stop.set()
            wake.set()


def main():
    check_install()
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--topic", default="setup")
    cli.add_argument("action", choices=["serve", "retry", "inspect", "verify"])
    cli.add_argument("repository")
    cli.add_argument("--port", type=int, default=8765)
    cli.add_argument("--pr", type=int)
    cli.add_argument("--merge")
    args = cli.parse_args()
    home = Path.cwd().resolve()
    with locked(home, args.topic):
        manager = Registration(home, args.topic)
        key = args.repository
        folder = directory(manager, key)
        if args.action != "inspect":
            profile = current(manager, key)
    if args.action == "inspect":
        with closing(queue(folder)) as db:
            for delivery, state, result in db.execute(
                    "SELECT delivery,state,result FROM events ORDER BY rowid DESC LIMIT 30"):
                print(json.dumps({"delivery": delivery, "state": state, "results": json.loads(result or "[]")}))
        return
    if args.action == "verify":
        require(args.merge and re.fullmatch(r"[0-9a-f]{40}", args.merge), "Supply the full expected merge SHA.")
        result = verify_live(folder, profile, number(args.pr), args.merge)
        require(profile == current(manager, key), "PR configuration changed during verification.")
        print(json.dumps(result))
        return
    client = Provider(profile["config"], os.environ.get("LENS_REVIEW_TOKEN"))
    # A separate lock leaves setup and delivery readback available during long checks.
    with closing(sqlite3.connect(local(folder / "worker.lock"), timeout=0)) as mutex:
        mutex.execute("BEGIN EXCLUSIVE")
        require(current(manager, key) == profile, "Profile changed during startup.")
        if args.action == "retry":
            drain(manager, key, profile, client, retry=True)
        else:
            secret = os.environ.get("LENS_WEBHOOK_SECRET", "")
            require(secret != os.environ.get("LENS_REVIEW_TOKEN"), "Separate webhook and reviewer credentials.")
            serve(manager, key, profile, client, args.port, secret)


if __name__ == "__main__":
    try:
        main()
    except (ValueError, KeyError, AttributeError, TypeError, ProviderError, HTTPException, OSError, sqlite3.Error) as exc:
        sys.exit(f"Lens PR worker: {exc}")
