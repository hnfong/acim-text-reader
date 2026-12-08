#!/usr/bin/env python3
"""Normalize all cached sources into a common intermediate JSON format.

Output: build/normalized/<source>.json

    {"source": str,
     "sections": [
       {"vol": "preface"|"text"|"workbook"|"manual"|"clarification",
        "order": int,             # position within volume
        "key": str,               # source-specific section key (anchor/title)
        "title": str,
        "subtitle": str|None,
        "paras": [str, ...],      # paragraph text, whitespace-normalized
        "refs": [str|None, ...]}  # canonical paragraph refs when available
     ]}

Text rules (applied identically to every source):
 - Unicode normalization NFKC, collapse whitespace, strip.
 - Leading paragraph numbering ("1 ", "T-1.I.1.", "W-pI.2.1.") stripped.
 - Quote/dash characters are NOT unified here (that is a build-time patch
   concern); diffs use a separate loose comparator.
"""

import html
import json
import pathlib
import re
import sys
import tarfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
RAW = ROOT / "sources" / "raw"
OUT = ROOT / "build" / "normalized"

# ---------------------------------------------------------------- utilities

def clean_text(s: str) -> str:
    """Whitespace-normalize a paragraph."""
    s = html.unescape(s)
    s = s.replace("\u00a0", " ").replace("\u200b", "")
    s = re.sub(r"\s+", " ", s).strip()
    return s


STRIP_NUM = re.compile(
    r"^(?:[TWMC]-(?:pI{0,2}\.?)?[A-Za-z0-9]+(?:\.[A-Za-z0-9]+)*\.?\s+"
    r"|\d{1,3}\s+)"  # T-1.I.1. / W-pI.2.1. / M-12.3 / C-1.1 / bare "12 "
)


def strip_numbering(s: str) -> str:
    return STRIP_NUM.sub("", s, count=1).strip()


def write_source(name: str, sections: list) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / f"{name}.json").write_text(
        json.dumps({"source": name, "sections": sections},
                   indent=1, ensure_ascii=False) + "\n")
    byvol = {}
    for s in sections:
        byvol.setdefault(s["vol"], []).append(s)
    print(f"{name}: {len(sections)} sections ->", 
          {k: len(v) for k, v in byvol.items()})


# ---------------------------------------------------------------- wikisource

WS_TPL = re.compile(r"\{\{[^{}]*\}\}", re.S)


def norm_roman(r: str):
    vals = [("CM", 900), ("CD", 400), ("XC", 90), ("XL", 40),
            ("IX", 9), ("IV", 4), ("M", 1000), ("D", 500), ("C", 100),
            ("L", 50), ("X", 10), ("V", 5), ("I", 1)]
    n, r = 0, r.strip().upper()
    for s, v in vals:
        while r.startswith(s):
            n += v
            r = r[len(s):]
    return n or None


def wikitext_to_paras(wt: str) -> tuple:
    """Return (list of (level, title) headings, list of paragraph strings)
    from a simplified wikitext body. Supports the small subset used by this
    project: === headings, # numbered lists, : indents, '' bold/italic,
    <blockquote>, templates stripped."""
    wt = WS_TPL.sub("", wt)
    wt = re.sub(r"__[A-Za-z0-9]+__", "", wt)
    wt = re.sub(r"<!--.*?-->", "", wt, flags=re.S)

    headings, paras = [], []
    buf = []

    def flush():
        if buf:
            t = clean_text(" ".join(buf))
            buf.clear()
            if t:
                paras.append(t)

    for line in wt.split("\n"):
        stripped = line.strip()
        mh = re.match(r"^(={2,6})\s*(.*?)\s*={2,6}$", stripped)
        if mh:
            flush()
            headings.append((len(mh.group(1)), mh.group(2)))
            continue
        if stripped.startswith("|") or stripped.startswith("{"):
            continue
        if stripped in ("", "*"):
            flush()
            continue
        if stripped.startswith("*"):
            # list item: in chapter pages these are custom-TOC entries;
            # drop them entirely
            continue
        if re.match(r"^[#:]+", stripped):
            flush()
            content = re.sub(r"^[#:]+\s*", "", stripped)
        else:
            content = stripped
        # strip markup we do not keep in the intermediate
        content = re.sub(r"''+", "", content)
        content = re.sub(r"</?blockquote>", " ", content)
        content = re.sub(r"<br\s*/?>", " ", content)
        content = re.sub(r"\[\[([^|\]]*\|)?([^\]]*)\]\]", r"\2", content)
        content = re.sub(r"\[\[([^\]]*)\]\]", r"\1", content)
        content = re.sub(r"<[^>]+>", "", content)
        if content.strip():
            buf.append(content)
    flush()
    return headings, paras


def parse_wikisource() -> list:
    d = json.loads((RAW / "wikisource-acim.json").read_text())["pages"]
    sections = []
    counters = {"text": 0, "workbook": 0, "manual": 0}

    def add(vol, key, title, subtitle, paras):
        counters[vol] += 1
        sections.append({"vol": vol, "order": counters[vol], "key": key,
                         "title": title, "subtitle": subtitle,
                         "paras": paras, "refs": [None] * len(paras)})

    for title, page in sorted(d.items()):
        rel = title.replace("A Course in Miracles", "").strip(" /")
        wt = page["wikitext"]
        # strip the header template block
        wt = re.sub(r"\{\{header.*?\n\}\}", "", wt, flags=re.S)
        body = wt

        if not rel:
            continue  # top page = navigation
        if rel == "Text" or rel == "Workbook for Students" \
                or rel == "Manual for Teachers":
            continue  # volume index pages
        if "Table of Contents" in rel:
            continue

        headings, paras = wikitext_to_paras(body)

        if rel.startswith("Text/"):
            if rel == "Text/Introduction":
                add("text", "T-in", "Introduction", None, paras)
            else:
                m = re.match(r"Text/Chapter (\d+)$", rel)
                if not m:
                    print(f"  !! unparsed wikisource page: {title}",
                          file=sys.stderr)
                    continue
                n = int(m.group(1))
                # first heading level-1 section is chapter title? The chapter
                # page has ===Section=== headings only; chapter title is in
                # the first ===X. ...=== ? Actually chapter pages start with
                # section headings directly. Chapter title from page title.
                # Detect chapter-level title paragraph: none; use headings.
                # Represent as one section per === heading; chapter title as
                # a wrapper title.
                chap_secs = split_by_headings(body, n)
                # merge tagless subsections ("A. ...", "B. ...") into the
                # preceding section (they belong inside the parent)
                merged = []
                for st, sub, sp in chap_secs:
                    if not st and merged and (sub or "").strip():
                        merged[-1][2] = merged[-1][2] + sp
                    else:
                        merged.append([st, sub, sp])
                chap_secs = [tuple(m) for m in merged]
                for st, sub, sp in chap_secs:
                    counters["text"] += 1
                    sections.append({
                        "vol": "text", "order": counters["text"],
                        "key": f"T-{n}.{st or 'in'}",
                        "title": f"Chapter {n}", "subtitle": sub,
                        "paras": sp, "refs": [None] * len(sp)})
            continue

        if rel.startswith("Workbook for Students/"):
            sub = rel[len("Workbook for Students/"):]
            add("workbook", sub, sub, None, paras)
            continue

        if rel.startswith("Manual for Teachers/"):
            sub = rel[len("Manual for Teachers/"):]
            add("manual", sub, sub, None, paras)
            continue

        print(f"  !! unhandled wikisource page: {title}", file=sys.stderr)

    return sections


def split_by_headings(body: str, n: int):
    """Split a wikisource chapter page into (section-tag, subtitle, paras).

    Wikisource sometimes numbers a chapter's unnumbered "Introduction"
    as section I, shifting all later roman numerals by one. Detect that
    and re-tag: Introduction -> "in", subsequent sections shifted down."""
    body = WS_TPL.sub("", body)
    out = []
    cur_tag, cur_title, buf = None, None, []

    def flush():
        paras = []
        cont = []  # consecutive ":" lines merge into one paragraph
        for line in "\n".join(buf).split("\n"):
            s = line.strip()
            if not s or s.startswith("*") or s.startswith("{") \
                    or s.startswith("|"):
                continue
            is_def = s.startswith(":")
            s = re.sub(r"^#+\s*", "", s)
            s = re.sub(r"^:+\s*", "", s)
            s = re.sub(r"''+", "", s)
            s = re.sub(r"</?blockquote>", " ", s)
            s = re.sub(r"<br\s*/?>", " ", s)
            s = re.sub(r"\[\[([^|\]]*\|)?([^\]]*)\]\]", r"\2", s)
            s = re.sub(r"<[^>]+>", "", s)
            s = clean_text(s)
            if not s:
                continue
            if is_def:
                cont.append(s)
            else:
                if cont:
                    paras.append(clean_text(" ".join(cont)))
                    cont = []
                paras.append(s)
        if cont:
            paras.append(clean_text(" ".join(cont)))
        if cur_title is not None or paras:
            out.append((cur_tag, cur_title, paras))

    for line in body.split("\n"):
        line = re.sub(r"__[A-Za-z0-9]+__", "", line)
        mh = re.match(r"^={2,6}\s*([^=]+?)\s*={2,6}$", line.strip())
        if mh:
            flush()
            buf = []
            cur_title = mh.group(1)
            m2 = re.match(r"^([IVX]+)\.\s*(.*)", cur_title)
            cur_tag = m2.group(1) if m2 else None
            continue
        buf.append(line)
    flush()
    out = [(t or "", s or "", p) for t, s, p in out]
    # renumber if the first section is "I. Introduction"
    if out and out[0][0] == "I" and \
            re.match(r"^I\.\s*Introduction\s*$", out[0][1] or "", re.I):
        out[0] = ("in", out[0][1], out[0][2])
        fixed = []
        for t, s, p in out[1:]:
            v = norm_roman(t) if t else None
            if v and v > 1:
                t = _int_to_roman(v - 1)
            fixed.append((t, s, p))
        out = [out[0]] + fixed
    return out


def _int_to_roman(n: int) -> str:
    vals = [(10, "X"), (9, "IX"), (5, "V"), (4, "IV"), (1, "I")]
    s = ""
    for v, sym in vals:
        while n >= v:
            s += sym
            n -= v
    return s


# ---------------------------------------------------------------- cmi-acim

def parse_cmi() -> list:
    sections = []
    prefixes = {
        "text": ("_text", "text"),
        "workbook": ("_workbook", "workbook"),
        "manual": ("_manual", "manual"),
        "preface": ("_preface", "preface"),
    }
    with tarfile.open(RAW / "cmi-acim-6c7d3f3.tar.gz") as tf:
        members = [m for m in tf.getmembers()
                   if m.isfile() and m.name.endswith(".md")]
        by_path = {}
        for m in members:
            p = m.name.split("/", 1)[1]  # strip top dir
            by_path[p] = tf.extractfile(m).read().decode("utf-8")

    def md_to_paras(md: str):
        # strip frontmatter
        md = re.sub(r"^---\n.*?\n---\n", "", md, flags=re.S)
        # strip {: .omit} blocks and html anchors
        md = re.sub(r"\{:\s*[^}]*\}", "", md)
        md = re.sub(r"<a [^>]*></a>", "", md)
        md = re.sub(r"<br/?>", "\n", md)
        # strip remaining html tags
        md = re.sub(r"<[^>]+>", "", md)
        # markdown emphasis/quote markers
        md = re.sub(r"(\*\*\*?|\*\*\*?)", "", md)
        paras = []
        for block in re.split(r"\n\s*\n", md):
            t = clean_text(block.replace("> ", " ").replace("#", " "))
            # Sparkly edition numbers paragraphs/lines "1.  Text";
            # strip those leading markers (incl. "1. " and "1.\u00a0")
            t = re.sub(r"^\d{1,3}\.\s+", "", t)
            t = strip_numbering(t)
            if t:
                paras.append(t)
        return paras

    counter = {}
    for path in sorted(by_path):
        vol = None
        for name, (prefix, v) in prefixes.items():
            if path.startswith(prefix + "/"):
                vol = v
                break
        if vol is None:
            continue
        md = by_path[path]
        if "restricted-menu: true" in md[:200] and vol == "preface":
            pass
        title_m = re.search(r'^title:\s*["\']?(.*?)["\']?\s*$', md, re.M)
        ref_m = re.search(r"^ref:\s*['\"]?([^'\"\n]+)", md, re.M)
        title = title_m.group(1) if title_m else pathlib.Path(path).stem
        paras = md_to_paras(md)
        if not paras and vol == "preface":
            continue
        counter[vol] = counter.get(vol, 0) + 1
        sections.append({"vol": vol, "order": counter[vol],
                         "key": ref_m.group(1) if ref_m else path,
                         "path": path,
                         "title": title, "subtitle": None,
                         "paras": paras, "refs": [None] * len(paras)})
    return sections


# ---------------------------------------------------------------- main

def main() -> int:
    parsers = {
        "wikisource": parse_wikisource,
        "cmi-acim": parse_cmi,
    }
    only = sys.argv[1] if len(sys.argv) > 1 else None
    for name, fn in parsers.items():
        if only and only != name:
            continue
        sections = fn()
        write_source(name, sections)
    return 0


if __name__ == "__main__":
    sys.exit(main())