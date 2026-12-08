#!/usr/bin/env python3
"""Generate markdown book variants from normalized sources + patches.

Variants (build/md/<variant>/):
  wikisource/   (source: wikisource)
  sparkly/      Sparkly Edition (source: cmi-acim)

Each variant gets:
  README.md         index + table of contents + provenance
  00-preface.md     (if present)
  01-text.md
  02-workbook.md
  03-manual.md
  04-clarification-of-terms.md

Subjective judgments (typo fixes etc.) live in patches/<source>.json and
are applied here — sources and this script are never hand-edited per page.

Patch file format:
  {"patches": [
     {"id": "fix-001",
      "scope": "wb:lesson:141" | "text:1:*" | null (all),
      "find": "<regex>", "replace": "<replacement>",
      "reason": "why this change is justified"}]}
Unmatched patches are reported as errors (stale patch detection).
"""

import json
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
NORM = ROOT / "build" / "normalized"
PATCHES = ROOT / "patches"
OUT = ROOT / "build" / "md"

VARIANTS = {
    "wikisource": {"source": "wikisource",
                   "label": "A Course in Miracles (Wikisource transcription)"},
    "sparkly": {"source": "cmi-acim",
                "label": "A Course in Miracles (Sparkly Edition)"},
}

VOLUME_FILES = {
    "preface": "00-preface.md",
    "text": "01-text.md",
    "workbook": "02-workbook.md",
    "manual": "03-manual.md",
    "clarification": "04-clarification-of-terms.md",
}

VOLUME_TITLES = {
    "preface": "Preface",
    "text": "Text",
    "workbook": "Workbook for Students",
    "manual": "Manual for Teachers",
    "clarification": "Clarification of Terms",
}


# ------------------------------------------------------------ canonical order

def roman_to_int(r):
    vals = [("CM", 900), ("CD", 400), ("XC", 90), ("XL", 40),
            ("IX", 9), ("IV", 4), ("M", 1000), ("D", 500), ("C", 100),
            ("L", 50), ("X", 10), ("V", 5), ("I", 1)]
    n = 0
    for s, v in vals:
        while r.startswith(s):
            n += v
            r = r[len(s):]
    return n


def canonical_order(keys):
    """Order canonical keys into book order. `keys` is the set of keys
    present (in the reference source)."""
    order = []
    # preface ("pref:cmi" = non-alignable Sparkly preface; goes last)
    order += sorted((k for k in keys if k.startswith("pref:")
                     and k.split(":")[1].isdigit()),
                    key=lambda k: int(k.split(":")[1]))
    order += [k for k in keys if k.startswith("pref:")
              and not k.split(":")[1].isdigit()]
    # text
    if "text:in" in keys:
        order.append("text:in")
    chapters = sorted({int(k.split(":")[1]) for k in keys
                       if k.startswith("text:") and k != "text:in"})
    for c in chapters:
        if f"text:{c}:in" in keys:
            order.append(f"text:{c}:in")
        order += sorted((k for k in keys if k.startswith(f"text:{c}:")
                         and k.split(":")[2] != "in"),
                        key=lambda k: roman_to_int(k.split(":")[2]))
    # workbook
    def wb(k):
        return keys.index(k) if k in keys else None

    def add(k):
        if k in keys:
            order.append(k)

    add("wb:intro")
    # review intros precede these slots
    review_slot = {1: 51, 2: 61, 3: 111, 4: 141, 5: 171, 6: 201}
    for n in range(1, 361):
        for k, slot in review_slot.items():
            if slot == n:
                add(f"wb:review-intro:{k}")
        if n == 181:
            add("wb:intro-181-200")
        add(f"wb:lesson:{n}")
    add("wb:part2-intro")
    for n in range(1, 15):
        add(f"wb:clarq:{n}")
    add("wb:final-intro")
    add("wb:final-lessons:361-365")
    add("wb:epilogue")
    # manual
    add("man:intro")
    for n in range(1, 30):
        add(f"man:{n}")
    add("man:epilogue")
    # clarification
    add("clar:intro")
    for n in range(1, 7):
        add(f"clar:{n}")
    add("clar:epilogue")
    # anything not covered (shouldn't happen; 0-unmatched invariant)
    covered = set(order)
    order += sorted(k for k in keys if k not in covered and
                    not k.startswith("pref:"))
    return order


# ------------------------------------------------------------ headings

def heading_for(key, ref_titles):
    """Human-readable heading for a canonical key, using reference-source
    titles (ref_titles: key -> (title, subtitle))."""
    title, subtitle = ref_titles.get(key, (None, None))
    if key == "text:in":
        return "Introduction", None
    if key.startswith("text:"):
        _, c, s = key.split(":")
        chap = ref_titles.get(f"text:{c}:head", (None, None))[1]
        head = f"Chapter {c}" + (f": {chap}" if chap else "")
        return head, (subtitle if s != "in" else None)
    if key.startswith("pref:"):
        if not key.split(":")[1].isdigit():
            return "Preface (Sparkly Edition)", None
        i = int(key.split(":")[1])
        return ({0: "Preface", 1: "How It Came", 2: "What It Is",
                 3: "What It Says"}.get(i, f"Part {i}"), None)
    if key == "wb:intro":
        return "Introduction", None
    if key.startswith("wb:lesson:"):
        n = key.split(":")[2]
        return f"Lesson {n}", subtitle if subtitle else None
    if key.startswith("wb:review-intro:"):
        k = key.split(":")[2]
        return f"Review {['I','II','III','IV','V','VI'][int(k)-1]} — Introduction", None
    if key == "wb:intro-181-200":
        return "Introduction to Lessons 181-200", None
    if key == "wb:part2-intro":
        return "Part II — Introduction", None
    if key.startswith("wb:clarq:"):
        return ref_titles.get(key, (f"Clarification Question {key.split(':')[-1]}",))[0], None
    if key == "wb:final-intro":
        return "Final Lessons — Introduction", None
    if key == "wb:final-lessons:361-365":
        return "Lessons 361-365", None
    if key == "wb:epilogue":
        return "Epilogue", None
    if key == "man:intro":
        return "Introduction", None
    if key.startswith("man:"):
        n = key.split(":")[1]
        t = ref_titles.get(key, (f"Lesson {n}",))[0]
        return f"{n}. {t}" if t and not t[0].isdigit() else t or f"Lesson {n}", None
    if key == "man:epilogue":
        return "Epilogue", None
    if key == "clar:intro":
        return "Introduction", None
    if key.startswith("clar:"):
        n = key.split(":")[1]
        return ref_titles.get(key, (f"Lesson {n}",))[0], None
    if key == "clar:epilogue":
        return "Epilogue", None
    return key, None


# ------------------------------------------------------------ patches

def load_patches(source):
    p = PATCHES / f"{source}.json"
    if not p.exists():
        return []
    return json.loads(p.read_text())["patches"]


def scope_re(scope):
    if scope is None:
        return None
    return re.compile("^" + scope.replace("*", ".*") + "$")


def apply_patches(paras, patches, key, stats):
    out = []
    for para in paras:
        t = para
        for pt in patches:
            sr = scope_re(pt.get("scope"))
            if sr and not sr.match(key):
                continue
            new, n = re.subn(pt["find"], pt["replace"], t)
            if n:
                stats[pt["id"]] = stats.get(pt["id"], 0) + n
                t = new
        out.append(t)
    return out


# ------------------------------------------------------------ attribution

VARIANT_SOURCE_NOTES = {
    "wikisource": ("This variant is generated from the English Wikisource "
                   "community transcription of A Course in Miracles "
                   "(https://en.wikisource.org/wiki/A_Course_in_Miracles), "
                   "cached as `sources/raw/wikisource-acim.json`. The "
                   "transcription is treated by the Wikisource project as "
                   "freely available; see the legal-status note below for "
                   "the underlying work."),
    "sparkly": ("This variant is generated from the 'Sparkly Edition' "
                "markdown maintained at "
                "https://github.com/Christ-Mind-Teachings/cmi-acim "
                "(repo licensed MIT — the license covers their markup, "
                "not the underlying work; see the license text below)."),
}


def chapter_titles():
    """{chapter_number: title}, extracted programmatically from the
    cached Wikisource export's page-header fields (never hand-
    transcribed)."""
    pages = json.loads(
        (ROOT / "sources/raw/wikisource-acim.json").read_text())["pages"]
    out = {}
    for title, page in pages.items():
        m = re.match(r"A Course in Miracles/Text/Chapter (\d+)$", title)
        if not m:
            continue
        fm = re.search(r"\|\s*section\s*=\s*([^\n|]*)", page["wikitext"])
        if fm and fm.group(1).strip():
            out[int(m.group(1))] = fm.group(1).strip()
    return out


def write_attribution(outdir: pathlib.Path, variant: str, src: str):
    import attribution as A
    lines = ["# Attribution and licensing", ""]
    lines.append(f"**Work:** {A.WORK_ATTRIBUTION['title']}  ")
    lines.append(f"**Claimed author:** {A.WORK_ATTRIBUTION['claimed_author']}  ")
    lines.append(f"**Scribe:** {A.WORK_ATTRIBUTION['scribe']}  ")
    lines.append("")
    lines.append(A.WORK_ATTRIBUTION["scope_note"])
    lines.append("")
    lines.append("## This variant")
    lines.append("")
    lines.append(VARIANT_SOURCE_NOTES[variant])
    lines.append("")

    # legal status of the underlying work (per the Wikisource talk page)
    talk = A.wikisource_talk_info()
    talk_prov = A.source_provenance("wikisource-talk-acim.json")
    lines += ["## Legal status of the underlying work", "",
              "Per the Wikisource project page's talk page:", "",
              f"- **Edition transcribed:** {talk['edition']}",
              f"- **Source cited:** {talk['source']}",
              f"- **Public-domain proof note:** {talk['notes']}", "",
              f"Talk page cached from {talk_prov['url']} "
              f"(sha256 `{talk_prov['sha256'][:16]}…`).", ""]

    # Sparkly Edition repo license (verbatim, from the cached tarball)
    if variant == "sparkly":
        lines += ["## Sparkly Edition repository license (verbatim)", "",
                  "The repository markup is MIT-licensed (the underlying "
                  "work is not covered by this license):", "", "```",
                  A.cmi_license_text().strip(), "```", ""]

    lines.append("*All quoted legal texts above were copied "
                 "programmatically from the cached source files by "
                 "`tools/attribution.py`; they are never "
                 "hand-transcribed.*")
    lines.append("")
    (outdir / "ATTRIBUTION.md").write_text("\n".join(lines))


# ------------------------------------------------------------ rendering

def render_paragraph(p):
    # escape leading markdown-significant characters
    p = re.sub(r"^([#>*+\-]|\d+[.)])", r"\\\1", p)
    return p


def build_variant(name):
    cfg = VARIANTS[name]
    src = cfg["source"]
    doc = json.loads((NORM / f"{src}.json").read_text())

    # map canonical key -> list of sections (document order)
    sys.path.insert(0, str(ROOT / "tools"))
    import diffsources as D
    aligned = {}
    for sec in doc["sections"]:
        if not sec["paras"]:
            continue
        if src == "wikisource":
            # reuse wikisource keying from diffsources
            ws_pages = json.loads(
                (ROOT / "sources/raw/wikisource-acim.json").read_text()
            )["pages"]
            title = None
            for t in ws_pages:
                if t.endswith("/" + sec["key"]) or \
                        t == "A Course in Miracles/" + sec["key"]:
                    title = t
                    break
            wt = ws_pages.get(title, {}).get("wikitext", "") if title else ""
            k = D.key_wikisource(sec, wt)
            if k is None and sec["vol"] == "manual":
                k = D.WS_CLAR_MAP.get(sec["key"])
        else:  # cmi-acim
            k = D.key_cmi(sec, sec["key"])
        if k is None:
            continue
        aligned.setdefault(k, []).append(sec)

    # reference titles for headings: chapter titles come from the cached
    # Wikisource export's header fields; section/lesson titles come from
    # the variant's own document
    ref_aligned = {}
    for c, chap_title in chapter_titles().items():
        ref_aligned[f"text:{c}:head"] = (f"Chapter {c}", chap_title)
    for k, secs in aligned.items():
        if k in ref_aligned:
            continue
        s0 = secs[0]
        title, subtitle = s0["title"], s0["subtitle"]
        if k.startswith("text:") and not k.endswith(":in"):
            # text sections: only the subtitle is used for ### headings
            if not subtitle and title and not title.lower().startswith(
                    "chapter"):
                subtitle = title
            title = None
        ref_aligned[k] = (title, subtitle)

    order = canonical_order(list(aligned.keys()))
    patches = load_patches(src)
    stats = {}

    outdir = OUT / name
    outdir.mkdir(parents=True, exist_ok=True)

    vol_sections = {v: [] for v in VOLUME_FILES}
    toc = {v: [] for v in VOLUME_FILES}

    def key_volume(key):
        if key.startswith("pref:"):
            return "preface"
        if key.startswith("text:"):
            return "text"
        if key.startswith("wb:"):
            return "workbook"
        if key.startswith("man:"):
            return "manual"
        if key.startswith("clar:"):
            return "clarification"
        return secs0_vol(key)

    def secs0_vol(key):
        return aligned[key][0]["vol"]

    last_chap = None
    for key in order:
        secs = aligned[key]
        vol = key_volume(key)
        head, sub = heading_for(key, ref_aligned)
        paras = []
        for s in secs:
            paras += s["paras"]
        paras = apply_patches(paras, patches, key, stats)
        lines = []
        toc_label = head
        if vol == "text" and head and head.startswith("Chapter "):
            c = head.split(":")[0]
            if c == last_chap:
                if sub:
                    lines.append(f"### {sub}")
                    lines.append("")
                    toc_label = sub
            else:
                last_chap = c
                lines.append(f"## {head}")
                lines.append("")
                if sub:
                    # first section of chapter: keep its own heading too
                    lines.append(f"### {sub}")
                    lines.append("")
        else:
            last_chap = None
            lines.append(f"## {head}")
            if sub:
                lines.append(f"*{sub}*")
                lines.append("")
            lines.append("")
        idea = key.startswith("wb:lesson:") or \
            key == "wb:final-lessons:361-365"
        paras = [p for p in paras if p.strip()]  # post-patch empties
        for i, p in enumerate(paras):
            if idea and i == 0:
                # the day's idea is set apart
                lines.append(f"**{render_paragraph(p)}**")
            else:
                lines.append(render_paragraph(p))
            lines.append("")
        if not paras:
            lines.append("*(no text in this source)*")
            lines.append("")
        vol_sections[vol].append((key, "\n".join(lines)))
        toc[vol].append((key, toc_label or key))

    # write volume files
    for vol, fname in VOLUME_FILES.items():
        if not vol_sections[vol]:
            continue
        parts = [f"# {VOLUME_TITLES[vol]}", ""]
        for _, body in vol_sections[vol]:
            parts.append(body)
        (outdir / fname).write_text("\n".join(parts))

    # attribution file (legal texts copied programmatically from the
    # cached sources — see tools/attribution.py)
    write_attribution(outdir, name, src)

    # README with TOC + provenance
    manifest = json.loads((ROOT / "sources/manifest.json").read_text())
    ent = manifest["files"].get(
        {"wikisource": "wikisource-acim.json",
         "cmi-acim": "cmi-acim-6c7d3f3.tar.gz"}[src], {})
    readme = [f"# {cfg['label']}", "",
              "See [ATTRIBUTION.md](ATTRIBUTION.md) for licensing and "
              "attribution information.", "",
              f"Generated by `tools/build.py` from source `{src}`.",
              f"Source fetch: {ent.get('url', '?')} "
              f"(sha256 {ent.get('sha256', '?')[:16]}…)", "",
              "This file is generated — do not edit. Edit `patches/"
              f"{src}.json` and rerun `python3 tools/build.py`.", ""]
    for vol, fname in VOLUME_FILES.items():
        if not toc[vol]:
            continue
        readme.append(f"## [{VOLUME_TITLES[vol]}]({fname})")
        readme.append("")
        for key, head in toc[vol]:
            readme.append(f"- [{head}](#{re.sub(r'[^a-z0-9 -]', '', head.lower()).replace(' ', '-')})")
        readme.append("")
    (outdir / "README.md").write_text("\n".join(readme))

    # patch stats
    applied = {pid: stats.get(pid, 0) for pid in
               [p["id"] for p in patches]}
    unused = [pid for pid, n in applied.items() if n == 0]
    print(f"[{name}] sections={len(order)} patches_applied="
          f"{sum(applied.values())} unused_patches={unused}")
    return unused


def main():
    all_unused = {}
    for name in VARIANTS:
        u = build_variant(name)
        if u:
            all_unused[name] = u
    if all_unused:
        print("WARNING: unused patches (stale?):", all_unused,
              file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())