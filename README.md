# A Course in Miracles — verified markdown edition

A programmatically-generated, cross-verified markdown edition of
*A Course in Miracles*, built from two freely available sources and
verified by cross-comparing them (see the verification method below).

## Editions included

| variant | source | notes |
|---|---|---|
| `wikisource` | English Wikisource community transcription | cached bulk API export |
| `sparkly` | "Sparkly Edition" markdown (github.com/Christ-Mind-Teachings/cmi-acim, pinned commit; repo MIT-licensed) | an independent editorial line |

Scope: Preface (sparkly only), Text, Workbook for Students, Manual for
Teachers, Clarification of Terms.

## Legal status

Per the Wikisource project talk page (cached as
`sources/raw/wikisource-talk-acim.json`): a 2003 U.S. District Court
judgment invalidated the copyright on the work ("granting judgment
invalidating the copyright with costs to the defendants"). The full
quoted note is reproduced verbatim — copied programmatically, never
hand-transcribed — in every variant's `ATTRIBUTION.md` and in the
website footer. The sparkly variant additionally carries the verbatim
MIT license of its source repository (which covers their markup, not
the underlying work).

## Layout

```
sources/sources.json     fetch specs (3 sources, all hash-verified)
sources/raw/             cached raw downloads (immutable)
sources/manifest.json    sha256 + url + fetch time per cached file
patches/<source>.json    documented, machine-readable substitutions
tools/                   fetch / normalize / diff / verify / build / site
build/normalized/        intermediate per-source JSON (generated)
build/md/<variant>/      generated markdown variants + ATTRIBUTION.md
site/                    static reader/diff SPA (vanilla JS + marked + jsdiff)
reports/                 diff + verification reports
```

## Reproduce

```sh
python3 tools/fetch.py --verify   # check source hashes
sh tools/run-all.sh               # normalize -> diff -> verify -> build
                                  # -> site -> tests
```

## The reader/diff website

`site/` is a zero-framework static SPA. Read mode renders any variant
volume-by-volume or chapter-by-chapter; diff mode compares two variants
with word-level highlighting and ignore-options (case / punctuation /
quotes / whitespace), computed fully client-side per visible section.

```sh
cd site && npm install
python3 tools/build_site.py       # vendor libs + data
(cd site && python3 -m http.server 8000)
# tests:
node site/tests/test_core.js
node site/tests/test_app.js
```

Defaults: baseline **wikisource**, comparator **sparkly** (change in
`site/app.js` CONFIG).

## Verification

`tools/diffsources.py` aligns every section of both sources to canonical
keys (0 unmatched); `tools/verify.py` runs a consensus check with a
loose comparator (case/quotes/punctuation folded), classifying each
reference paragraph as confirmed / granularity-artifact / suspect /
structural. Reports in `reports/`. Because the two included editions
genuinely differ in wording in many places, the suspect list is large
by design — it is a review queue of edition variants, not known errors.