#!/usr/bin/env python3
"""Consensus verification of the reference source (Wikisource transcription).

For every paragraph of the reference source that has a counterpart section
in at least one other source, classify it:

  confirmed  — matches (loose comparison) at least one other source
  suspect    — matches NO other source  => candidate error/variant

Outputs reports/verification.md (human-readable suspect list) and
reports/verification.json (machine-readable).

"Loose" comparison folds case, quote/dash styles and punctuation, so this
flags only substantive word-level differences.
"""

import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

import diffsources as D  # noqa: E402

REF = "wikisource"
OTHERS = ["cmi-acim"]


def main():
    aligned, _ = D.load_aligned()
    ref = aligned[REF]
    suspects = []
    structural = []
    stats = {"confirmed": 0, "suspect": 0, "no_counterpart": 0,
             "structural_sections": 0, "granularity": 0}

    for key in sorted(ref):
        present_others = [o for o in OTHERS if key in aligned[o]]
        if not present_others:
            stats["no_counterpart"] += len(ref[key])
            continue
        # structural check: if NO other source is within 2x paragraph
        # count, the section structure differs (e.g. Wikisource splits
        # section IV of ch.19 into 9 top-level sections)
        # — compare per-source
        # and only flag sections where at least one source is
        # count-compatible.
        compatible = []
        for o in present_others:
            n_ref, n_o = len(ref[key]), len(aligned[o][key])
            if 0.5 * n_ref <= n_o <= 2.0 * n_ref + 5:
                compatible.append(o)
        if not compatible:
            structural.append({"key": key, "n_ref": len(ref[key]),
                               "n_other": {o: len(aligned[o][key])
                                           for o in present_others}})
            stats["structural_sections"] += 1
            continue
        others = [D.loose(p) for o in compatible
                  for p in aligned[o][key]]
        otherset = set(others)
        for p in ref[key]:
            lp = D.loose(p)
            if lp in otherset:
                stats["confirmed"] += 1
                continue
            # granularity check: is it contained in (or containing) any
            # counterpart paragraph? => paragraph split/merge artifact,
            # not a substantive difference
            gran = any(lp and (lp in o or o in lp) for o in otherset)
            if gran:
                stats["granularity"] += 1
            else:
                stats["suspect"] += 1
                suspects.append({"key": key, "text": p})

    out = {"stats": stats, "suspects": suspects, "structural": structural}
    (ROOT / "reports/verification.json").write_text(
        json.dumps(out, indent=1, ensure_ascii=False) + "\n")

    lines = ["# Verification report (reference: Wikisource transcription)", ""]
    lines.append("Method: every reference paragraph is checked against the "
                 "other sources with a loose comparator (case, quotes, "
                 "dashes, punctuation folded). Paragraphs matching no other "
                 "source are listed as *suspect* — candidate errors or "
                 "genuine edition variants; each needs human review before "
                 "any patch is written.")
    lines.append("")
    lines.append(f"- confirmed: {stats['confirmed']}")
    lines.append(f"- granularity artifacts (para split/merge, matched as "
                 f"substring): {stats['granularity']}")
    lines.append(f"- suspect (substantive, needs review): {stats['suspect']}")
    lines.append(f"- reference paragraphs with no counterpart section: "
                 f"{stats['no_counterpart']}")
    lines.append("")
    lines.append("")
    lines.append(f"- structurally divergent sections (paragraph counts "
                 f"incompatible, skipped): {len(structural)}")
    for s in structural:
        lines.append(f"  - {s['key']}: ref={s['n_ref']} "
                     f"others={s['n_other']}")
    lines.append("")
    lines.append("## Suspect paragraphs")
    cur = None
    for s in suspects:
        if s["key"] != cur:
            cur = s["key"]
            lines.append("")
            lines.append(f"### {cur}")
        lines.append(f"- {s['text']}")
    (ROOT / "reports/verification.md").write_text("\n".join(lines) + "\n")
    print(json.dumps(stats, indent=1))
    print(f"suspects written to reports/verification.md "
          f"({len(suspects)} items)")


if __name__ == "__main__":
    main()