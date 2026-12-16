"""Run one local discovery pass. This module never starts a scheduler."""

import argparse
from contextlib import contextmanager
import json
import os
from pathlib import Path
import sys

sys.dont_write_bytecode = True
from registration import local, private_dir, protect, read_map, require, store


@contextmanager
def exclusive(folder, filename="refresh.lock", *, wait=False):
    with local(folder / filename).open("a+b") as lock:
        if os.name == "nt":
            import msvcrt
            lock.seek(0)
            msvcrt.locking(lock.fileno(), msvcrt.LK_LOCK if wait else msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(lock.fileno(), fcntl.LOCK_EX | (0 if wait else fcntl.LOCK_NB))
        yield


def product_id(home, product=None):
    _, data = read_map(home / "lens-repositories.json")
    products = data["products"]
    if product:
        if product in products:
            return product
        matches = [key for key, label in products.items() if label.casefold() == product.casefold()]
        require(len(matches) == 1, "Choose a product registered in this Home Repo.")
        return matches[0]
    return next(iter(products)) if len(products) == 1 else None


def for_session(home, product):
    key = product_id(home, product)
    if not key:
        _, data = read_map(home / "lens-repositories.json")
        require(not data["products"], "This Home Repo covers several products. Select one with --product.")
    return key


def once(home, product=None, *, documents=None):
    import wiki
    require(local(home / "lens-repositories.json").is_file(), "Run Setup Lens in this Home Repo first.")
    state = private_dir(private_dir(home, ".lens"), ".refresh")
    protect(state)
    with exclusive(state):
        # Pending items are scoped to the product, never copied from a topic.
        selected = product_id(home, product) if product else None
        result = wiki.refresh(home, product=selected, documents=documents)
        pending = local(state / "pending.json")
        old = json.loads(pending.read_bytes()) if pending.exists() else {}
        new = dict(old) if selected else {}
        if selected:
            new.pop(selected, None)
        if result["findings"]:
            # Recheck the current map once before publishing the wiki's distinct, ordered findings.
            _, mapping = read_map(home / "lens-repositories.json")
            for finding in result["findings"]:
                key = finding["product"]
                require(key in mapping["products"] and (not selected or key == selected),
                        "Invalid wiki finding scope.")
                new.setdefault(key, []).append(finding)
        if new != old:
            store(pending, new)
        result["pending"] = new
        return result


def after_setup(home, response, *, documents=None):
    try:
        outcome = once(home, documents=documents)
        warnings = outcome["warnings"]
        pending = outcome.get("documentation", [])
        response["wiki"] = {"index": "wiki/README.md", "pending": pending,
                            "apphosts": outcome.get("apphosts", {}),
                            "status": "incomplete" if warnings else "indexed" if pending else "current"}
    except (ImportError, OSError, ValueError, KeyError, TypeError, RuntimeError) as error:
        if documents is not None:
            raise
        response["wiki"] = {"status": "incomplete"}
        warnings = [f"Save completed. Wiki refresh remains open. {error}"]
    if warnings:
        response["warnings"] = warnings
    return response


def session_refresh(home, folder, product=None):
    """Keep status usable offline. Never claim freshness when a provider fails."""
    if not (home / "lens-repositories.json").exists():
        require(not product, "Set up the Home Repo before choosing a product.")
        return
    binding = local(folder.resolve() / "product.json")
    if binding.exists():
        saved = json.loads(binding.read_bytes())
        require(saved["home"] == str(home) and saved["topic"] == folder.name,
                "This product binding belongs to another topic or location.")
        if product:
            require(product_id(home, product) == saved["product"], "This topic already belongs to a different product.")
        product = saved["product"]
    key = for_session(home, product)
    try:
        if key and not binding.exists():
            store(binding, {"product": key, "home": str(home), "topic": folder.name})
        result = once(home, key)
        for warning in result["warnings"]:
            print("Wiki:", warning, file=sys.stderr)
        for finding in result["pending"].get(key, []):
            print(f"Wiki {finding['kind']}: {finding['message']}", file=sys.stderr)
    except (ImportError, ValueError, OSError, KeyError, TypeError, RuntimeError) as error:
        print(f"Wiki refresh incomplete. {error}", file=sys.stderr)


def options(parser):
    parser.add_argument("--product", help="Registered product name or ID")
    parser.add_argument("--check-bindings", action="store_true",
                        help="Check local checkout identities and trunk commits without updating the wiki.")
    parser.add_argument("--unattended", action="store_true", help="Keep findings for the next relevant topic")
    parser.add_argument("--json", action="store_true")


def run(args):
    if args.check_bindings:
        import wiki
        try:
            result = wiki.check_bindings(Path.cwd(), args.product)
        except (OSError, RuntimeError):
            raise ValueError("Cannot read local setup. Review the Home Repo and registration map.") from None
    else:
        result = once(Path.cwd().resolve(), args.product)
        result.pop("pending")
        if args.unattended:
            result["findings"] = []
    if args.json:
        print(json.dumps(result, ensure_ascii=False))
    elif args.check_bindings:
        if not args.unattended:
            print(f"Local bindings · {result['checked']} checked · {len(result['unavailable'])} unavailable")
    elif not args.unattended:
        print(f"Wiki refresh · {len(result['changed'])} changed")
        for finding in result["findings"]:
            print(finding["message"])
    if not args.json:
        for warning in result["warnings"]:
            print(warning, file=sys.stderr)
    return 2 if result["warnings"] else 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    try:
        parser = argparse.ArgumentParser(description=__doc__)
        options(parser)
        sys.exit(run(parser.parse_args()))
    except (OSError, ValueError, KeyError, TypeError, RuntimeError, ImportError) as error:
        sys.exit(f"Lens refresh failed. {error}")
