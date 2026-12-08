#!/usr/bin/env python3
"""Hash-cached source fetcher for the ACIM book project.

Every source file is stored under sources/raw/<key> and recorded in
sources/manifest.json with its sha256, origin URL, fetch time and size.
Re-running with an existing manifest entry and --verify only checks hashes.
Sources are NEVER edited afterwards; the build pipeline reads them read-only.

Usage:
    python3 tools/fetch.py            # fetch/download everything in sources.json
    python3 tools/fetch.py --verify   # re-verify hashes of cached sources
"""

import argparse
import datetime
import hashlib
import json
import pathlib
import sys
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parent.parent
SOURCES_DIR = ROOT / "sources"
RAW_DIR = SOURCES_DIR / "raw"
MANIFEST = SOURCES_DIR / "manifest.json"
SPECS = SOURCES_DIR / "sources.json"

UA = ("acim-book-research/1.0 (https://example.invalid/acim-book; "
      "contact: agent@pi.local) python-urllib")


def sha256(path: pathlib.Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 16), b""):
            h.update(chunk)
    return h.hexdigest()


def load_manifest() -> dict:
    if MANIFEST.exists():
        return json.loads(MANIFEST.read_text())
    return {"files": {}}


def save_manifest(manifest: dict) -> None:
    MANIFEST.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n")


def fetch(url: str, dest: pathlib.Path) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".tmp")
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=120) as resp:
        data = resp.read()
    tmp.write_bytes(data)
    tmp.replace(dest)


def fetch_wikisource_export(prefix: str, dest: pathlib.Path) -> None:
    """Bulk-export all Wikisource pages under `prefix` (title + wikitext)
    into a single JSON file, via the MediaWiki API (50 titles per batch).
    Polite: compliant UA, >=2s between requests, exponential-backoff retry."""
    import time
    import urllib.parse

    api = "https://en.wikisource.org/w/api.php"
    # Wikimedia robot policy: descriptive UA with contact, respect rate limits
    ws_ua = ("acim-book-research/1.0 (https://example.invalid/acim-book; "
             "contact: agent@pi.local) python-urllib")
    last = [0.0]

    def get(params: dict) -> dict:
        url = api + "?" + urllib.parse.urlencode(params)
        for attempt in range(6):
            wait = 2.5 - (time.monotonic() - last[0])
            if wait > 0:
                time.sleep(wait)
            req = urllib.request.Request(url, headers={"User-Agent": ws_ua})
            try:
                with urllib.request.urlopen(req, timeout=120) as resp:
                    last[0] = time.monotonic()
                    return json.loads(resp.read())
            except urllib.error.HTTPError as e:
                last[0] = time.monotonic()
                if e.code in (429, 503) and attempt < 5:
                    delay = 10 * (2 ** attempt)
                    print(f"    HTTP {e.code}, retrying in {delay}s", flush=True)
                    time.sleep(delay)
                    continue
                raise
        raise RuntimeError("unreachable")

    # 1. enumerate page titles under the prefix
    titles = []
    cont = {}
    while True:
        params = {"action": "query", "list": "allpages",
                  "apprefix": prefix, "aplimit": "500", "format": "json"}
        params.update(cont)
        data = get(params)
        titles += [p["title"] for p in data["query"]["allpages"]]
        if "continue" not in data:
            break
        cont = data["continue"]

    # 2. fetch wikitext in batches of 50
    pages = {}
    for i in range(0, len(titles), 50):
        batch = titles[i:i + 50]
        params = {"action": "query", "prop": "revisions", "rvprop": "content",
                  "rvslots": "main", "format": "json", "indexpageids": "1",
                  "titles": "|".join(batch)}
        data = get(params)
        for pid, page in data["query"]["pages"].items():
            if "revisions" not in page:
                continue
            rev = page["revisions"][0]
            pages[page["title"]] = {
                "wikitext": rev["slots"]["main"]["*"],
                "lastrevid": rev.get("revid"),
            }

    doc = {"prefix": prefix, "fetched_at":
           datetime.datetime.now(datetime.UTC).isoformat(timespec="seconds"),
           "pages": pages}
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".tmp")
    tmp.write_text(json.dumps(doc, indent=1, ensure_ascii=False))
    tmp.replace(dest)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--verify", action="store_true",
                    help="only verify hashes of already-cached sources")
    ap.add_argument("--only", help="fetch only keys containing this substring")
    args = ap.parse_args()

    if not SPECS.exists():
        print(f"error: {SPECS} missing — this file holds the source "
              "URLs; restore it before fetching", file=sys.stderr)
        return 1
    specs = json.loads(SPECS.read_text())
    manifest = load_manifest()
    last_fetch = [0.0]
    changed = False
    errors = []

    for spec in specs:
        key, url = spec["key"], spec["url"]
        if args.only and args.only not in key:
            continue
        dest = RAW_DIR / key
        entry = manifest["files"].get(key)

        if args.verify:
            if entry is None or not dest.exists():
                errors.append(f"{key}: missing (not cached)")
                continue
            actual = sha256(dest)
            status = "OK" if actual == entry["sha256"] else "MISMATCH"
            if status != "OK":
                errors.append(f"{key}: {status} expected={entry['sha256']} actual={actual}")
            print(f"[{status}] {key} ({entry['size']} bytes)")
            continue

        if entry is not None and dest.exists():
            actual = sha256(dest)
            if actual == entry["sha256"]:
                print(f"[CACHED] {key}")
                continue
            print(f"[REFETCH] {key} (hash changed since last fetch!)")

        import time as _t
        if last_fetch[0] and _t.monotonic() - last_fetch[0] < 1.0:
            _t.sleep(1.0 - (_t.monotonic() - last_fetch[0]))
        print(f"[FETCH] {key} <- {spec.get('type', 'url')}")
        try:
            if spec.get("type") == "wikisource":
                fetch_wikisource_export(spec["prefix"], dest)
            else:
                fetch(url, dest)
        except Exception as e:  # noqa: BLE001
            errors.append(f"{key}: fetch failed: {e}")
            continue
        last_fetch[0] = _t.monotonic()
        manifest["files"][key] = {
            "url": url,
            "sha256": sha256(dest),
            "size": dest.stat().st_size,
            "fetched_at": datetime.datetime.now(datetime.UTC)
            .isoformat(timespec="seconds"),
        }
        changed = True

    if changed:
        save_manifest(manifest)
    if errors:
        print("\nERRORS:", file=sys.stderr)
        for e in errors:
            print("  " + e, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())