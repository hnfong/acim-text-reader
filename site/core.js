/*
 * core.js — pure diff/alignment logic for the ACIM reader (no DOM).
 *
 * Uses jsdiff's diffArrays (battle-tested LCS) for both paragraph
 * alignment and word-level token diffing. Ignore-options control the
 * equality keys.
 *
 * Loaded in the browser as a global (window.ACIMCore) and in Node via
 * module.exports (for tests/test_core.js).
 */
(function (root, factory) {
  const api = factory(root.Diff);
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else root.ACIMCore = api;
})(typeof self !== "undefined" ? self : globalThis, function (Diff) {
  "use strict";

  const QUOTE_MAP = {
    "\u2018": "'", "\u2019": "'", "\u201b": "'", "\u201a": "'",
    "\u201c": '"', "\u201d": '"', "\u201e": '"', "\u2032": "'",
    "\u2033": '"', "\u00a0": " ",
    "\u2010": "-", "\u2011": "-", "\u2012": "-", "\u2013": "-",
    "\u2014": "-", "\u2015": "-", "\u2212": "-",
  };

  function foldQuotes(s) {
    return s.replace(/[\u2018\u2019\u201b\u201a\u201c\u201d\u201e\u2032\u2033\u00a0\u2010\u2011\u2012\u2013\u2014\u2015\u2212]/g,
      (ch) => QUOTE_MAP[ch]);
  }

  // Stable key used to ALIGN paragraphs across versions: fold everything
  // (matches diffsources.loose() in the Python pipeline).
  function alignKey(text) {
    return foldQuotes(text)
      .toLowerCase()
      .replace(/[^a-z0-9]+/g, " ")
      .trim();
  }

  // Equality key for a single word token under the current ignore options.
  function tokenKey(tok, opts) {
    let t = tok;
    if (/^\s+$/.test(t)) return opts.ws ? " " : t;
    if (opts.quotes) t = foldQuotes(t);
    if (opts.case) t = t.toLowerCase();
    if (opts.punct) t = t.replace(/[^\p{L}\p{N}]/gu, "");
    return t;
  }

  function tokensOf(text) {
    // keep whitespace as separate tokens so spacing is preserved
    return text.split(/(\s+)/).filter((t) => t !== "");
  }

  /* Paragraph alignment.
   * Returns opcodes over original paragraph indices:
   *   {op: equal|replace|delete|insert, ai1, ai2, bi1, bi2}
   */
  function alignParagraphs(aParas, bParas) {
    const ka = aParas.map(alignKey);
    const kb = bParas.map(alignKey);
    const chunks = Diff.diffArrays(ka, kb);
    // jsdiff diffArrays chunks carry .count and .value but not indices;
    // walk them to recover index ranges.
    const out = [];
    let i = 0, j = 0;
    for (const ch of chunks) {
      const isEq = !ch.removed && !ch.added;
      const op = isEq ? "equal" : (ch.removed && ch.added ? "replace"
        : (ch.removed ? "delete" : "insert"));
      if (isEq) {
        out.push({ op, ai1: i, ai2: i + ch.count, bi1: j, bi2: j + ch.count });
        i += ch.count; j += ch.count;
      } else if (ch.removed && !ch.added) {
        out.push({ op, ai1: i, ai2: i + ch.count, bi1: j, bi2: j });
        i += ch.count;
      } else if (ch.added && !ch.removed) {
        out.push({ op, ai1: i, ai2: i, bi1: j, bi2: j + ch.count });
        j += ch.count;
      }
    }
    // jsdiff emits replace as an adjacent delete-chunk + insert-chunk;
    // merge adjacent non-equal chunks so callers see one "replace".
    const merged = [];
    for (const o of out) {
      const prev = merged[merged.length - 1];
      if (prev && o.op !== "equal" && prev.op !== "equal") {
        prev.op = "replace";
        prev.ai2 = o.ai2;
        prev.bi2 = o.bi2;
      } else {
        merged.push({ ...o });
      }
    }
    return merged;
  }

  /* Word-level diff of two strings under ignore options.
   * Returns chunks: {op: 'eq'|'del'|'ins', text}
   */
  function diffTokens(aText, bText, opts) {
    const ta = tokensOf(aText);
    const tb = tokensOf(bText);
    const ka = ta.map((t) => tokenKey(t, opts));
    const kb = tb.map((t) => tokenKey(t, opts));
    const chunks = [];
    let i = 0, j = 0;
    for (const ch of Diff.diffArrays(ka, kb)) {
      const n = ch.count;
      if (!ch.removed && !ch.added) {
        // eq tokens can differ in invisible ways (e.g. double space);
        // carry both sides so each view reconstructs exactly
        chunks.push({ op: "eq", text: ta.slice(i, i + n).join(""),
                      btext: tb.slice(j, j + n).join("") });
        i += n; j += n;
      } else if (ch.removed) {
        chunks.push({ op: "del", text: ta.slice(i, i + n).join("") });
        i += n;
      } else {
        chunks.push({ op: "ins", text: tb.slice(j, j + n).join("") });
        j += n;
      }
    }
    // merge adjacent same-op chunks
    const merged = [];
    for (const c of chunks) {
      const prev = merged[merged.length - 1];
      if (prev && prev.op === c.op) {
        prev.text += c.text;
        if (c.btext !== undefined) prev.btext += c.btext;
      } else {
        merged.push({ ...c });
      }
    }
    // order replace as del-then-ins (already is) and drop empties
    return merged.filter((c) => c.text !== "" && c.btext !== "");
  }

  /* Classify an aligned paragraph pair under the current options:
   * identical | typographic | changed
   */
  function classifyPair(aText, bText, opts) {
    if (aText === bText) return "identical";
    const chunks = diffTokens(aText, bText, opts);
    const hasChange = chunks.some((c) => c.op !== "eq");
    return hasChange ? "changed" : "typographic";
  }

  return {
    foldQuotes, alignKey, tokenKey, tokensOf,
    alignParagraphs, diffTokens, classifyPair,
  };
});