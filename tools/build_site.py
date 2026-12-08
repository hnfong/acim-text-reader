#!/usr/bin/env python3
"""Assemble the static site in site/.

- copies vendored browser libs from node_modules into site/vendor/
- copies build/md/<variant>/*.md into site/data/<variant>/

Run after tools/build.py (or via tools/run-all.sh).
The site is pure static files: serve with any HTTP server, e.g.
    cd site && python3 -m http.server 8000
"""

import json
import pathlib
import shutil
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
SITE = ROOT / "site"
NM = SITE / "node_modules"

VENDOR = {
    NM / "diff/dist/diff.min.js": "diff.min.js",
    NM / "diff/LICENSE": "LICENSE.diff",
    NM / "marked/lib/marked.umd.js": "marked.umd.js",
    NM / "marked/LICENSE.md": "LICENSE.marked",
}


def write_attribution_json() -> None:
    """site/data/attribution.json — work attribution, the legal-status
    note (copied programmatically from the cached source), source
    provenance, and library credits."""
    sys.path.insert(0, str(ROOT / "tools"))
    import attribution as A

    variants = {}
    for name, key in [("wikisource", "wikisource-acim.json"),
                      ("sparkly", "cmi-acim-6c7d3f3.tar.gz")]:
        variants[name] = {"source_file": key,
                          **A.source_provenance(key)}
    doc = {
        "work": A.WORK_ATTRIBUTION,
        "underlying_work_legal": {
            **A.wikisource_talk_info(),
            "talk_page": A.source_provenance("wikisource-talk-acim.json"),
        },
        "sparkly_license": A.cmi_license_text().strip(),
        "variants": variants,
        "libraries": [
            {"name": "marked", "desc": "Markdown parser",
             "license": "MIT",
             "license_file": "vendor/LICENSE.marked",
             "homepage": "https://marked.js.org"},
            {"name": "jsdiff (diff)", "desc": "Diff algorithm library",
             "license": "BSD-3-Clause",
             "license_file": "vendor/LICENSE.diff",
             "homepage": "https://github.com/kpdecker/jsdiff"},
        ],
        "generated_note": ("All book text on this page is generated "
                           "programmatically from the cited sources; "
                           "quoted legal texts were copied "
                           "programmatically from the cached source "
                           "files, never hand-transcribed."),
    }
    out = SITE / "data" / "attribution.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(doc, indent=1, ensure_ascii=False) + "\n")
    print("data: attribution.json")


def main() -> int:
    vendor = SITE / "vendor"
    vendor.mkdir(exist_ok=True)
    for src, dst in VENDOR.items():
        if not src.exists():
            print(f"missing {src} — run `npm install` in site/",
                  file=sys.stderr)
            return 1
        shutil.copyfile(src, vendor / dst)
        print(f"vendor: {dst}")

    data = SITE / "data"
    md = ROOT / "build" / "md"
    if not md.exists():
        print("build/md missing — run tools/build.py first",
              file=sys.stderr)
        return 1
    if data.exists():
        shutil.rmtree(data)
    for variant_dir in sorted(md.iterdir()):
        if not variant_dir.is_dir():
            continue
        dest = data / variant_dir.name
        dest.mkdir(parents=True)
        for f in sorted(variant_dir.glob("*.md")):
            shutil.copyfile(f, dest / f.name)
        print(f"data: {variant_dir.name} "
              f"({len(list(dest.glob('*.md')))} files)")
    write_attribution_json()
    return 0


if __name__ == "__main__":
    sys.exit(main())