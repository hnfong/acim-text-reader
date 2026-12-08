#!/usr/bin/env python3
"""Cross-source alignment and diff for the normalized ACIM sources.

Reads build/normalized/<source>.json, maps every section of every source to
a canonical key, then compares sources pairwise at paragraph level.

Outputs:
  reports/diff-summary.json   machine-readable results
  reports/diff-report.md      human-readable summary

Canonical keys (tuples, serialized as strings):
  pref:i                  preface sections
  text:in                 text introduction
  text:C:S                text chapter C (1-31), section S ("in" or roman)
  wb:intro                workbook introduction
  wb:lesson:N             workbook lesson N (1-365)
  wb:review-intro:K       introduction to review K
  wb:intro-181-200        introduction to lessons 181-200
  wb:part2-intro          workbook part II introduction
  wb:clarq:K              clarification question K (1-14)
  wb:final-intro          final lessons introduction
  wb:epilogue             workbook epilogue
  man:intro / man:N / man:epilogue
  clar:intro / clar:N / clar:epilogue
"""

import difflib
import json
import pathlib
import re
import sys
import unicodedata

ROOT = pathlib.Path(__file__).resolve().parent.parent
NORM = ROOT / "build" / "normalized"
REPORTS = ROOT / "reports"

SOURCES = ["wikisource", "cmi-acim"]


# ------------------------------------------------------------ loose compare

QUOTE_MAP = str.maketrans({
    "\u2018": "'", "\u2019": "'", "\u201b": "'", "\u201a": "'",
    "\u201c": '"', "\u201d": '"', "\u201e": '"', "\u2032": "'",
    "\u2033": '"',
})
DASH_MAP = str.maketrans({
    "\u2010": "-", "\u2011": "-", "\u2012": "-", "\u2013": "-",
    "\u2014": "-", "\u2015": "-", "\u2212": "-",
})


def loose(s: str) -> str:
    """Fold typography: case, quotes, dashes, punctuation, whitespace.
    Also strips leading review-day idea refs like "(182) "."""
    s = unicodedata.normalize("NFKC", s)
    s = s.translate(QUOTE_MAP).translate(DASH_MAP)
    s = re.sub(r"^\(\d{1,3}\)\s*", "", s)
    s = s.casefold()
    s = re.sub(r"[^a-z0-9]+", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def strict(s: str) -> str:
    s = unicodedata.normalize("NFKC", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s


# ------------------------------------------------------------ key mapping

def _to_roman(n: int) -> str:
    vals = [(1000, "M"), (900, "CM"), (500, "D"), (400, "CD"), (100, "C"),
            (90, "XC"), (50, "L"), (40, "XL"), (10, "X"), (9, "IX"),
            (5, "V"), (4, "IV"), (1, "I")]
    out = ""
    for v, s in vals:
        while n >= v:
            out += s
            n -= v
    return out


ROMAN = {_to_roman(i): i for i in range(1, 25)}


def norm_roman(r: str):
    r = r.strip().upper()
    return ROMAN.get(r)


WS_SECTION_RE = re.compile(r"\|\s*section\s*=\s*([^\n|]*)")


def wikisource_section(page_wt: str) -> str:
    m = WS_SECTION_RE.search(page_wt)
    return m.group(1).strip() if m else ""


def key_wikisource(sec, page_wt):
    vol, k = sec["vol"], sec["key"]
    if vol == "text":
        if k == "T-in":
            return "text:in"
        m = re.fullmatch(r"T-(\d+)\.([A-Za-z]+)", k)
        if m:
            c, s = m.group(1), m.group(2)
            if s == "in":
                return f"text:{c}:in"
            r = norm_roman(s)
            return f"text:{c}:{s}" if r else None
        return None
    if vol == "workbook":
        sec_field = wikisource_section(page_wt)
        m = re.match(r"Lesson (\d+)", sec_field)
        if m:
            return f"wb:lesson:{m.group(1)}"
        if sec_field.startswith("Final Lessons 361-365"):
            return "wb:final-lessons:361-365"
        kl = k.lower()
        if kl == "introduction":
            return "wb:intro"
        m = re.match(r"(first|second|third|fourth|fifth|sixth) review", kl)
        if m:
            idx = ["first", "second", "third", "fourth", "fifth",
                   "sixth"].index(m.group(1)) + 1
            return f"wb:review-intro:{idx}"
        if "181" in kl and "200" in kl:
            return "wb:intro-181-200"
        if kl.startswith("introduction to workbook part ii"):
            return "wb:part2-intro"
        n = clarq_from_title(k)
        if n:
            return f"wb:clarq:{n}"
        if kl.startswith("final lessons"):
            return "wb:final-intro"
        if kl == "epilogue":
            return "wb:epilogue"
        return None
    if vol == "manual":
        if k.startswith("Clarification of Terms"):
            return None  # handled by clarification mapping
        if any(k.startswith(c) for c in
               ("Mind - Spirit", "The Ego - The Miracle",
                "Forgiveness - The Face of Christ",
                "True Perception - Knowledge", "Jesus - Christ",
                "The Holy Spirit")):
            return None
        sec_field = wikisource_section(page_wt)
        m = re.match(r"Section (\d+)", sec_field)
        if k == "Introduction" or sec_field == "Introduction":
            return "man:intro"
        if k == "Epilogue":
            # wikisource files the Clarification-of-Terms epilogue under
            # "Manual for Teachers/Epilogue"
            return "clar:epilogue"
        if m:
            return f"man:{m.group(1)}"
        m = re.match(r"(\d+)\.\s", k)
        if m:
            return f"man:{m.group(1)}"
        return None
    return None


# wikisource manual pages that are really Clarification of Terms
WS_CLAR_MAP = {
    "Clarification of Terms - Introduction": "clar:intro",
    "Mind - Spirit": "clar:1",
    "The Ego - The Miracle": "clar:2",
    "Forgiveness - The Face of Christ": "clar:3",
    "True Perception - Knowledge": "clar:4",
    "Jesus - Christ": "clar:5",
    "The Holy Spirit": "clar:6",
}

CLARQ_TITLES = [
    "what is forgiveness", "what is salvation", "what is the world",
    "what is sin", "what is the body", "what is the christ",
    "what is the holy spirit", "what is the real world",
    "what is the second coming", "what is the last judgment",
    "what is creation", "what is the ego", "what is a miracle",
    "what am i",
]


def clarq_from_title(title: str):
    t = re.sub(r"[^a-z0-9 ]", "", title.casefold()).strip()
    t = re.sub(r"^\d+\s*", "", t)
    for i, ct in enumerate(CLARQ_TITLES, 1):
        if t == ct or t.replace("last judgement", "last judgment") == \
                ct.replace("last judgment", "last judgment"):
            return i
    return None


def key_cmi(sec, path):
    vol, k = sec["vol"], sec["key"]
    path = sec.get("path") or path
    base = path.rsplit("/", 1)[-1]
    if vol == "preface":
        return "pref:cmi"  # single sparkly preface; not alignable
    if vol == "text":
        m = re.fullmatch(r"T(\d+)\.(\d+)", k)
        if m:
            c, s = m.group(1), int(m.group(2))
            return f"text:{c}:in" if s == 0 else f"text:{c}:{_to_roman(s)}"
        return None
    if vol == "workbook":
        if base == "Workbook Introduction" or \
                (base.endswith(".md") and sec["title"] == "Introduction"
                 and "review" not in sec["title"].casefold()):
            pass
        tl = sec["title"].casefold()
        m2 = re.search(r"review (i|ii|iii|iv|v|vi):", tl)
        if m2:  # review1.md..review6.md ("Review I: Lessons 1 - 50" etc.)
            idx = ["i", "ii", "iii", "iv", "v", "vi"].index(m2.group(1)) + 1
            return f"wb:review-intro:{idx}"
        m = re.fullmatch(r"l(\d{3})\.md", base)
        if m:
            # lNNN.md: numbered slot; review-day pages occupy slots too
            # (e.g. slots 141-150 = Review IV days)
            n = int(m.group(1))
            if n == 361:  # l361.md is the combined final-lessons page
                return "wb:final-lessons:361-365"
            return f"wb:lesson:{n}"
        if "181" in tl and "200" in tl and "review" in tl:
            return "wb:review-intro:6"
        if "181" in tl and "200" in tl:
            return "wb:intro-181-200"
        if base == "introp2.md":
            return "wb:part2-intro"
        if sec["title"] == "Introduction" and "review" not in tl:
            return "wb:intro"
        n = clarq_from_title(sec["title"])
        if n:
            return f"wb:clarq:{n}"
        if base == "final.md":
            return "wb:final-intro"
        if re.fullmatch(r"361 - 365", sec["title"]):
            return "wb:final-lessons:361-365"
        if base == "epilog.md":
            return "wb:epilogue"
        return None
    if vol == "manual":
        m = re.fullmatch(r"chap(\d{2})\.md", base)
        if m:
            n = int(m.group(1))
            if n == 1:
                return "man:intro"
            if n == 31:
                return "man:epilogue"
            return f"man:{n - 1}"
        return None
    return None


# ------------------------------------------------------------ loader

def load_aligned():
    """Return {source: {key: [paras]}} plus unmatched-section logs."""
    ws_pages = json.loads(
        (ROOT / "sources/raw/wikisource-acim.json").read_text())["pages"]
    # map wikisource normalized-section key -> page wikitext (for header)
    ws_wt_by_key = {}
    for title, page in ws_pages.items():
        ws_wt_by_key[title] = page["wikitext"]

    aligned = {}
    unmatched = {}
    for src in SOURCES:
        doc = json.loads((NORM / f"{src}.json").read_text())
        aligned[src] = {}
        unmatched[src] = []
        for sec in doc["sections"]:
            if not sec["paras"]:
                continue
            if src == "wikisource":
                # find source page wikitext by reconstructing title
                title = None
                for t in ws_pages:
                    if t.endswith("/" + sec["key"]) or t == "A Course in Miracles/" + sec["key"]:
                        title = t
                        break
                wt = ws_pages.get(title, {}).get("wikitext", "") if title else ""
                key = key_wikisource(sec, wt)
                if key is None and sec["vol"] == "manual":
                    key = WS_CLAR_MAP.get(sec["key"])
            else:  # cmi-acim
                key = key_cmi(sec, sec["key"])

            if key is None:
                unmatched[src].append({
                    "vol": sec["vol"], "key": sec["key"],
                    "title": sec["title"], "nparas": len(sec["paras"])})
                continue
            if key in aligned[src]:
                # merge duplicate keys (shouldn't normally happen)
                aligned[src][key] = aligned[src][key] + sec["paras"]
            else:
                aligned[src][key] = list(sec["paras"])

    return aligned, unmatched



# ------------------------------------------------------------ comparison

def compare_pair(a_key, a, b_key, b):
    """Compare two paragraph lists; return dict of results."""
    a_s = [strict(p) for p in a]
    b_s = [strict(p) for p in b]
    a_l = [loose(p) for p in a]
    b_l = [loose(p) for p in b]

    res = {"n_a": len(a), "n_b": len(b), "identical": 0, "typographic": 0,
           "changed": [], "only_a": [], "only_b": []}
    sm = difflib.SequenceMatcher(None, a_l, b_l, autojunk=False)
    for op, i1, i2, j1, j2 in sm.get_opcodes():
        if op == "equal":
            for i in range(i2 - i1):
                if a_s[i1 + i] == b_s[j1 + i]:
                    res["identical"] += 1
                else:
                    res["typographic"] += 1
        elif op == "replace":
            for i in range(i1, i2):
                for j in range(j1, j2):
                    pass
            # pair up positionally where counts match, else list all
            n = max(i2 - i1, j2 - j1)
            for t in range(n):
                pa = a_s[i1 + t] if i1 + t < i2 else None
                pb = b_s[j1 + t] if j1 + t < j2 else None
                if pa is not None and pb is not None:
                    res["changed"].append({"a": pa, "b": pb})
                elif pa is not None:
                    res["only_a"].append(pa)
                else:
                    res["only_b"].append(pb)
        elif op == "delete":
            res["only_a"].extend(a_s[i1:i2])
        elif op == "insert":
            res["only_b"].extend(b_s[j1:j2])
    return res


def main():
    aligned, unmatched = load_aligned()
    all_keys = sorted(set().union(*[set(a) for a in aligned.values()]))

    results = {}
    for key in all_keys:
        present = {s: aligned[s][key] for s in SOURCES if key in aligned[s]}
        if len(present) < 2:
            continue
        entry = {"sources": sorted(present)}
        names = sorted(present)
        for i in range(len(names)):
            for j in range(i + 1, len(names)):
                a, b = names[i], names[j]
                r = compare_pair(None, present[a], None, present[b])
                entry["|".join(sorted([a, b]))] = r
        results[key] = entry

    # ---- summary stats
    summary = {"keys": len(results), "pairs": {}, "unmatched": unmatched}
    for pair in ["cmi-acim|wikisource"]:
        tot = {"identical": 0, "typographic": 0, "changed": 0,
               "only_a": 0, "only_b": 0, "sections_clean": 0,
               "sections_compared": 0}
        for key, e in results.items():
            if pair not in e:
                continue
            r = e[pair]
            tot["sections_compared"] += 1
            if not r["changed"] and not r["only_a"] and not r["only_b"]:
                tot["sections_clean"] += 1
            tot["identical"] += r["identical"]
            tot["typographic"] += r["typographic"]
            tot["changed"] += len(r["changed"])
            tot["only_a"] += len(r["only_a"])
            tot["only_b"] += len(r["only_b"])
        summary["pairs"][pair] = tot

    REPORTS.mkdir(exist_ok=True)
    (REPORTS / "diff-summary.json").write_text(
        json.dumps({"summary": {k: v for k, v in summary.items()
                                if k != "unmatched"},
                    "unmatched": unmatched,
                    "results": results}, indent=1, ensure_ascii=False) + "\n")

    # ---- markdown report
    lines = ["# Cross-source diff report", ""]
    lines.append("Generated by tools/diffsources.py from "
                 "build/normalized/*.json (see JOURNAL.md for provenance).")
    lines.append("")
    lines.append("## Summary\n")
    lines.append("| pair | sections | clean | paras identical "
                 "| paras typographic-only | paras changed | only A | only B |")
    lines.append("|---|---|---|---|---|---|---|---|")
    for pair, t in summary["pairs"].items():
        lines.append(f"| {pair} | {t['sections_compared']} "
                     f"| {t['sections_clean']} | {t['identical']} "
                     f"| {t['typographic']} | {t['changed']} "
                     f"| {t['only_a']} | {t['only_b']} |")
    lines.append("")
    lines.append("## Sections with real text differences "
                 "(wikisource vs cmi-acim)\n")
    shown = 0
    for key in all_keys:
        e = results.get(key)
        if not e or "cmi-acim|wikisource" not in e:
            continue
        r = e["cmi-acim|wikisource"]
        if not r["changed"] and not r["only_a"] and not r["only_b"]:
            continue
        lines.append(f"### {key}")
        for c in r["changed"][:6]:
            lines.append(f"- A: {c['a'][:200]}")
            lines.append(f"- B: {c['b'][:200]}")
        for p in r["only_a"][:4]:
            lines.append(f"- only wikisource: {p[:200]}")
        for p in r["only_b"][:4]:
            lines.append(f"- only cmi-acim: {p[:200]}")
        lines.append("")
        shown += 1
        if shown >= 40:
            lines.append("... (truncated; see diff-summary.json)")
            break
    (REPORTS / "diff-report.md").write_text("\n".join(lines) + "\n")

    print(json.dumps(summary["pairs"], indent=1))
    print("unmatched sections per source:",
          {s: len(u) for s, u in unmatched.items()})


if __name__ == "__main__":
    main()