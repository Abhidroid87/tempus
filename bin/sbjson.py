#!/usr/bin/env python3
"""Read Supabase CLI v3 `--output-format json` output for `tempus supabase setup`.

CLI v3 prints a command's result object as-is on success, and
{"_tag": "Error", "error": {"code", "message"}} on failure (exit 1). The result's
shape differs per command and has moved between releases (bare list, {"projects": [...]},
{"data": [...]}, extra "target" keys), so instead of hard-coding one shape we look for
the first list of records that carries the fields we need.

usage: sbjson.py projects | org | ref | healthy REF | keys      (CLI JSON on stdin)
       sbjson.py usable KEY                                   (exit 0 if KEY is a real, unmasked key)
"""
from __future__ import annotations

import json
import sys


def load() -> object:
    raw = sys.stdin.read().strip()
    if not raw:
        sys.exit("supabase CLI printed nothing (not logged in? run: supabase login)")
    # Some versions emit one JSON document per line; the result is the last complete one.
    for line in reversed([raw, *raw.splitlines()]):
        try:
            doc = json.loads(line)
            break
        except json.JSONDecodeError:
            continue
    else:
        sys.exit(f"supabase CLI output is not JSON: {raw[:200]}")
    if isinstance(doc, dict) and doc.get("_tag") in ("Error", "Errors"):
        errs = doc.get("errors") or [doc.get("error", {})]
        sys.exit("supabase CLI error: " + "; ".join(f"{e.get('code')}: {e.get('message')}" for e in errs))
    return doc


def records(doc: object, *any_of: str) -> list[dict]:
    """First list of dicts (depth-first) where items have at least one of the given keys."""
    if isinstance(doc, list) and doc and all(isinstance(x, dict) for x in doc):
        if any(k in doc[0] for k in any_of):
            return doc
    if isinstance(doc, dict):
        if any(k in doc for k in any_of) and not any(isinstance(v, list) for v in doc.values()):
            return [doc]  # a single record (e.g. projects create)
        for v in doc.values():
            found = records(v, *any_of)
            if found:
                return found
    if isinstance(doc, list):
        for v in doc:
            found = records(v, *any_of)
            if found:
                return found
    return []


def usable(key: str) -> bool:
    """A real key is plain printable ASCII with no masking characters."""
    return bool(key) and key.isascii() and key.isprintable() and "*" not in key and " " not in key


def ref_of(p: dict) -> str:
    return str(p.get("ref") or p.get("project_ref") or p.get("id") or "")


def main() -> None:
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd == "usable":
        sys.exit(0 if len(sys.argv) > 2 and usable(sys.argv[2]) else 1)
    doc = load()
    if cmd == "projects":
        for p in records(doc, "ref", "id"):
            print("\t".join([ref_of(p), str(p.get("name", "")), str(p.get("region", "")), str(p.get("status", ""))]))
    elif cmd == "org":
        orgs = records(doc, "slug", "id")
        if not orgs:
            sys.exit("no Supabase organization found; create one at https://supabase.com/dashboard")
        print(orgs[0].get("id") or orgs[0].get("slug"))  # --org-id wants the id (the slug on newer orgs)
    elif cmd == "ref":
        found = records(doc, "ref", "id")
        if not found:
            sys.exit(f"could not find the new project's ref in: {json.dumps(doc)[:300]}")
        print(ref_of(found[0]))
    elif cmd == "healthy":
        want = sys.argv[2]
        project = next((p for p in records(doc, "ref", "id") if ref_of(p) == want), None)
        sys.exit(0 if project and str(project.get("status", "ACTIVE_HEALTHY")).upper() == "ACTIVE_HEALTHY" else 1)
    elif cmd == "keys":
        service, anon = [], []
        for k in records(doc, "api_key", "name"):
            kind, name, key = str(k.get("type") or "").lower(), str(k.get("name") or "").lower(), k.get("api_key") or ""
            # Secret keys come back MASKED from the CLI/management API ("sb_secret_abcde••••"):
            # a masked value is useless as a credential, so skip it and fall back to the legacy key.
            if not usable(key):
                continue
            if kind == "secret" or name == "service_role":
                service.append((kind == "secret", key))  # prefer the new sb_secret_ key
            elif kind == "publishable" or name == "anon":
                anon.append((kind == "publishable", key))
        print(max(service)[1] if service else "")
        print(max(anon)[1] if anon else "")
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main()
