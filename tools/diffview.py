#!/usr/bin/env python3
"""View differences between ACIM sources/variants, with word-level detail.

Usage:
  tools/diffview.py list                    # sections with diffs (summary)
  tools/diffview.py section KEY             # word-level diff of one section
  tools/diffview.py section KEY --porcelain # only changed fragments, compact
  tools/diffview.py section KEY --unified   # old-style line diff
  tools/diffview.py section KEY out.html    # write diff as HTML
  tools/diffview.py digest [PREFIX]         # changelog of all changes under
                                            # a key prefix (e.g. 'text:12')
  tools/diffview.py digest --suspects       # changelog for verification
                                            # suspect sections only
  tools/diffview.py files A.md B.md         # unified diff of two md files

`section`/`digest` use the normalized+aligned intermediate (diffsources.py);
`files` works directly on generated markdown (build/md/<variant>/...).

Word-level rendering:  [-removed-]{+added+}  (ANSI-colored on a tty).
Paragraphs are first aligned loosely (case/quote/punctuation folded), so
pure typography shows as small word diffs instead of whole-line rewrites.
Identical paragraphs are skipped unless --all is given.
"""

import difflib
import html as htmllib
import json
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

import diffsources as D  # noqa: E402

GREEN = "\033[32m"
RED = "\033[31m"
YELLOW = "\033[33m"
CYAN = "\033[36m"
DIM = "\033[2m"
OFF = "\033[0m"

USE_COLOR = sys.stdout.isatty()


def c(code, s):
    return code + s + OFF if USE_COLOR else s


# ------------------------------------------------------------ word diff

# word + trailing punctuation as one token (so "Source," diffs as a unit),
# whitespace runs, then any other single char (quotes, dashes, …)
TOKEN = re.compile(r"\w+[.,;:!?\u2019']*|\s+|.")


def tokenize(s):
    return TOKEN.findall(s)


def word_ops(a, b):
    """SequenceMatcher opcodes over word tokens of two strings."""
    ta, tb = tokenize(a), tokenize(b)
    sm = difflib.SequenceMatcher(None, ta, tb, autojunk=False)
    return sm.get_opcodes(), ta, tb


def _frag(tokens, open_m, close_m, color):
    """Format a changed fragment, moving boundary whitespace outside the
    markers so spacing stays readable."""
    s = "".join(tokens)
    lead = s[:len(s) - len(s.lstrip())]
    trail = s[len(s.rstrip()):]
    body = c(color, open_m + s.strip() + close_m)
    return lead + body + (" " if trail.strip() == "" and trail else "")


def render_inline(a, b):
    """Render b with [-a-only-]{+b-only+} markers around word changes."""
    ops, ta, tb = word_ops(a, b)
    out = []
    for op, i1, i2, j1, j2 in ops:
        if op == "equal":
            out.append("".join(ta[i1:i2]))
        else:
            if op in ("replace", "delete"):
                out.append(_frag(ta[i1:i2], "[-", "-]", RED))
            if op in ("replace", "insert"):
                out.append(_frag(tb[j1:j2], "{+", "+}", GREEN))
    return "".join(out).strip()


def changed_frags(a, b):
    """List of (old, new) changed word fragments between two strings."""
    ops, ta, tb = word_ops(a, b)
    frags = []
    for op, i1, i2, j1, j2 in ops:
        if op == "equal":
            continue
        old = "".join(ta[i1:i2]).strip()
        new = "".join(tb[j1:j2]).strip()
        if old or new:
            frags.append((old, new))
    return frags


# ------------------------------------------------------------ alignment

def para_align(a, b):
    """Yield (op, a_paras, b_paras) using loose paragraph alignment."""
    la = [D.loose(p) for p in a]
    lb = [D.loose(p) for p in b]
    sm = difflib.SequenceMatcher(None, la, lb, autojunk=False)
    for op, i1, i2, j1, j2 in sm.get_opcodes():
        yield op, a[i1:i2], b[j1:j2]


def section_changes(key, src_a, src_b, aligned):
    """Yield change records for one section between two sources.

    record = dict(idx_a, idx_b, kind, a, b)  kind in
      typographic | changed | only_a | only_b | identical
    """
    a = aligned[src_a][key]
    b = aligned[src_b][key]
    ia = ib = 0
    for op, pa, pb in para_align(a, b):
        if op == "equal":
            for x, y in zip(pa, pb):
                ia += 1
                ib += 1
                kind = "identical" if D.strict(x) == D.strict(y) \
                    else "typographic"
                yield {"idx_a": ia, "idx_b": ib, "kind": kind,
                       "a": x, "b": y}
        elif op == "replace":
            n = max(len(pa), len(pb))
            for t in range(n):
                x = pa[t] if t < len(pa) else None
                y = pb[t] if t < len(pb) else None
                if t < len(pa):
                    ia += 1
                if t < len(pb):
                    ib += 1
                kind = "changed" if x and y else \
                    ("only_a" if x else "only_b")
                yield {"idx_a": ia if x else None,
                       "idx_b": ib if y else None,
                       "kind": kind, "a": x, "b": y}
        elif op == "delete":
            for x in pa:
                ia += 1
                yield {"idx_a": ia, "idx_b": None, "kind": "only_a",
                       "a": x, "b": None}
        else:  # insert
            for y in pb:
                ib += 1
                yield {"idx_a": None, "idx_b": ib, "kind": "only_b",
                       "a": None, "b": y}


def source_pairs(aligned, key):
    names = [s for s in sorted(aligned) if key in aligned[s]]
    # compare the first source (reference) against the others
    ref = names[0]
    others = [n for n in names if n != ref]
    return [(ref, o) for o in others]


# ------------------------------------------------------------ commands

def cmd_list():
    p = ROOT / "reports/diff-summary.json"
    if not p.exists():
        print("run tools/diffsources.py first", file=sys.stderr)
        return 1
    d = json.loads(p.read_text())
    rows = []
    for key, e in d["results"].items():
        changed = sum(len(r["changed"]) for k, r in e.items()
                      if k != "sources")
        oa = sum(len(r["only_a"]) for k, r in e.items() if k != "sources")
        ob = sum(len(r["only_b"]) for k, r in e.items() if k != "sources")
        if changed or oa or ob:
            rows.append((changed + oa + ob, key, changed, oa, ob))
    print(f"{'section':38} {'changed':>7} {'onlyA':>5} {'onlyB':>5}")
    for tot, key, changed, oa, ob in sorted(rows, reverse=True):
        print(f"{key:38} {changed:>7} {oa:>5} {ob:>5}")
    print(f"\n{len(rows)} sections with differences "
          f"(use 'digest' for word-level detail)")
    return 0


def cmd_section(key, arg=None):
    porcelain = arg == "--porcelain"
    unified = arg == "--unified"
    html_out = arg if arg and arg.endswith(".html") else None
    show_all = "--all" in sys.argv

    def loc_of(r):
        a = f"{r['idx_a']}" if r["idx_a"] is not None else "—"
        b = f"{r['idx_b']}" if r["idx_b"] is not None else "—"
        return f"¶{a}/{b}"

    aligned, _ = D.load_aligned()
    if key not in {k for s in D.SOURCES for k in aligned[s]}:
        print(f"no section {key!r}", file=sys.stderr)
        return 1
    pairs = source_pairs(aligned, key)
    html_parts = [f"<h1>{htmllib.escape(key)}</h1>"]

    for src_a, src_b in pairs:
        recs = list(section_changes(key, src_a, src_b, aligned))
        n_diff = sum(1 for r in recs if r["kind"] != "identical")
        print(f"{CYAN}=== {key}: {src_a} vs {src_b} ==={OFF}  "
              f"{len(recs)} paragraphs, {n_diff} differing")
        html_parts.append(f"<h2>{src_a} vs {src_b} — {n_diff} differing "
                          f"of {len(recs)}</h2>")
        for r in recs:
            kind = r["kind"]
            if kind == "identical" and not show_all:
                continue
            loc = loc_of(r)
            if porcelain:
                if kind == "identical":
                    continue
                a, b = r["a"] or "", r["b"] or ""
                frags = changed_frags(a, b) if kind not in \
                    ("only_a", "only_b") else [(a, ""), ("", b)]
                frag_s = "  ".join(
                    (c(RED, f"[-{o}-]") if o else "") +
                    (c(GREEN, f"{{+{n}+}}") if n else "")
                    for o, n in frags if o or n)
                print(f"  {loc} {frag_s}")
                html_parts.append(f"<p>{loc} <code>{frag_s}</code></p>")
                continue
            if unified:
                if kind in ("identical",):
                    continue
                line = (f"  {loc} " +
                        (c(RED, "- " + (r["a"] or "")) if r["a"] else "") +
                        ("\n  " if r["a"] and r["b"] else "") +
                        (c(GREEN, "+ " + (r["b"] or "")) if r["b"] else ""))
                print(line)
                continue
            # default: word-level inline
            a, b = r["a"] or "", r["b"] or ""
            if kind in ("only_a", "only_b"):
                text = c(RED, "[-" + a + "-]") if a else c(GREEN, "{+" + b + "+}")
            elif kind == "typographic":
                text = c(YELLOW, "~ ") + render_inline(a, b)
            else:
                text = render_inline(a, b)
            print(f"  {loc} {text}")
            print()
            plain = re.sub(r"\x1b\[[0-9;]*m", "", text)
            safe = htmllib.escape(plain)
            safe = re.sub(r"\[-(.*?)-\]", r'<span class="del">\1</span>',
                          safe)
            safe = re.sub(r"\{\+(.*?)\+\}", r'<span class="add">\1</span>',
                          safe)
            html_parts.append(f"<p><b>{loc}</b> {safe}</p>")
    if html_out:
        pathlib.Path(html_out).write_text(
            "<!doctype html><meta charset=utf8>"
            "<style>body{font-family:sans-serif;max-width:60em;margin:2em auto}"
            ".add{background:#dfd6}.del{background:#fdd6;text-decoration:line-through}"
            "code{background:#eef}</style>"
            + "\n".join(html_parts))
        print(f"\nwrote {html_out}")
    return 0


def cmd_digest(prefix=None, suspects_only=False):
    aligned, _ = D.load_aligned()
    keys = sorted({k for s in D.SOURCES for k in aligned[s]})
    if suspects_only:
        v = json.loads((ROOT / "reports/verification.json").read_text())
        sus_keys = {s["key"] for s in v["suspects"]}
        keys = [k for k in keys if k in sus_keys]
    elif prefix:
        keys = [k for k in keys if k.startswith(prefix)]
    total = 0
    for key in keys:
        for src_a, src_b in source_pairs(aligned, key):
            for r in section_changes(key, src_a, src_b, aligned):
                if r["kind"] in ("identical",):
                    continue
                total += 1
                a = f"{r['idx_a']}" if r["idx_a"] is not None else "—"
                b = f"{r['idx_b']}" if r["idx_b"] is not None else "—"
                loc = f"¶{a}/{b}"
                if r["kind"] in ("only_a", "only_b"):
                    side = src_a if r["a"] else src_b
                    txt = (r["a"] or r["b"])[:120]
                    print(f"{key} {loc} [{src_b} only] "
                          f"{c(RED if r['a'] else GREEN, txt)}")
                else:
                    frags = changed_frags(r["a"], r["b"])
                    frag_s = "; ".join(
                        f"{c(RED, repr(o))}→{c(GREEN, repr(n))}"
                        for o, n in frags)
                    print(f"{key} {loc} [{src_a}→{src_b}] {frag_s}")
    print(f"\n{total} differing paragraphs "
          f"({len(keys)} sections)", file=sys.stderr)
    return 0


def cmd_files(a, b):
    ta = pathlib.Path(a).read_text().splitlines()
    tb = pathlib.Path(b).read_text().splitlines()
    diff = difflib.unified_diff(ta, tb, fromfile=a, tofile=b, lineterm="",
                                n=2)
    for line in diff:
        if line.startswith("+++") or line.startswith("---"):
            print(c(CYAN, line))
        elif line.startswith("@@"):
            print(c(YELLOW, line))
        elif line.startswith("+"):
            print(c(GREEN, line))
        elif line.startswith("-"):
            print(c(RED, line))
        else:
            print(line)
    return 0


def main():
    args = sys.argv[1:]
    if not args:
        print(__doc__)
        return 1
    cmd = args[0]
    if cmd == "list":
        return cmd_list()
    if cmd == "section" and len(args) >= 2:
        flag = next((a for a in args[2:]
                     if a in ("--porcelain", "--unified")), None)
        html_out = next((a for a in args[2:] if a.endswith(".html")), None)
        return cmd_section(args[1], flag or html_out)
    if cmd == "digest":
        prefix = next((a for a in args[1:] if not a.startswith("--")), None)
        return cmd_digest(prefix, suspects_only="--suspects" in args)
    if cmd == "files" and len(args) >= 3:
        return cmd_files(args[1], args[2])
    print(__doc__)
    return 1


if __name__ == "__main__":
    try:
        sys.exit(main())
    except BrokenPipeError:  # e.g. piped into head
        sys.exit(0)