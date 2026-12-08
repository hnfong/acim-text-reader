#!/usr/bin/env python3
"""Attribution helpers shared by build.py and build_site.py.

Legal texts (the Wikisource talk-page note on the work's public-domain
status, and the sparkly repo's MIT license) are extracted
PROGRAMMATICALLY from the cached source files — never transcribed by
hand, to avoid mis-transcription.
"""

import html
import json
import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parent.parent
RAW = ROOT / "sources" / "raw"
TALK_JSON = RAW / "wikisource-talk-acim.json"
CMITARBALL = RAW / "cmi-acim-6c7d3f3.tar.gz"

WORK_ATTRIBUTION = {
    "title": "A Course in Miracles",
    "claimed_author": "Jesus Christ (as dictated to the scribe)",
    "scribe": "Helen Schucman",
    "assistant_typist": "William Thetford (Thetford assisted with typing)",
    "scope_note": ("This project reproduces the three main volumes "
                   "(Text, Workbook for Students, Manual for Teachers) "
                   "plus Preface and Clarification of Terms."),
}


def wikisource_talk_info() -> dict:
    """Parse the {{textinfo}} block of the cached Wikisource talk page
    (edition, source, public-domain proof note). All text is copied
    programmatically from the cached API response."""
    import json as _json
    doc = _json.loads(TALK_JSON.read_text())
    page = next(iter(doc["query"]["pages"].values()))
    wt = page["revisions"][0]["slots"]["main"]["*"]

    def field(name):
        m = re.search(r"\|\s*" + name + r"\s*=\s*(.*?)(?=\n\||\n\n|\Z)",
                      wt, re.S)
        if not m:
            return ""
        val = m.group(1).strip()
        # strip small/wiki markup for readability
        val = re.sub(r"<small>(.*?)</small>", r"\1", val, flags=re.S)
        val = val.replace("''", "")
        val = re.sub(r"\[\[([^|\]]*\|)?([^\]]*)\]\]", r"\2", val)
        val = re.sub(r"\[(?:https?://)([^\s\]]+)\s+([^\]]+)\]", r"\2 (\1)",
                     val)
        val = re.sub(r"\[(https?://[^\s\]]+)\]", r"\1", val)
        val = html.unescape(val)
        return re.sub(r"\s*\n\s*", " ", val).strip()

    return {"edition": field("edition"), "source": field("source"),
            "notes": field("notes")}


def cmi_license_text() -> str:
    """Full text of the cmi-acim (Sparkly Edition) repo LICENSE file,
    copied programmatically from the cached tarball."""
    import tarfile
    with tarfile.open(CMITARBALL) as tf:
        for m in tf.getmembers():
            if m.name.endswith("/LICENSE"):
                return tf.extractfile(m).read().decode("utf-8")
    raise RuntimeError("LICENSE not found in cmi-acim tarball")


def source_provenance(variant_source_key: str) -> dict:
    """{url, sha256, fetched_at} for a cached source file."""
    manifest = json.loads((ROOT / "sources/manifest.json").read_text())
    ent = manifest["files"][variant_source_key]
    return {"url": ent["url"], "sha256": ent["sha256"],
            "fetched_at": ent["fetched_at"]}