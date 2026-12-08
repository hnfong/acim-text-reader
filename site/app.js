/*
 * app.js — ACIM reader & diff SPA.
 *
 * Reads static markdown from data/<variant>/<file>.md (copied there by
 * tools/build_site.py from build/md/). All diffing is client-side via
 * core.js (jsdiff-backed).
 */
"use strict";

const CONFIG = {
  variants: [
    { id: "wikisource", label: "Wikisource" },
    { id: "sparkly", label: "Sparkly Edition" },
  ],
  defaultA: "wikisource",
  defaultB: "sparkly",
  volumes: [
    { file: "00-preface.md", label: "Preface" },
    { file: "01-text.md", label: "Text" },
    { file: "02-workbook.md", label: "Workbook for Students" },
    { file: "03-manual.md", label: "Manual for Teachers" },
    { file: "04-clarification-of-terms.md",
      label: "Clarification of Terms" },
  ],
};

const state = {
  mode: "read",                 // "read" | "diff"
  variantRead: CONFIG.defaultA,
  variantA: CONFIG.defaultA,
  variantB: CONFIG.defaultB,
  volume: "01-text.md",
  section: null,                // section title, or null = whole volume
  ignore: { case: true, punct: false, quotes: true, ws: true },
  showIdentical: false,
  cache: {},                    // "variant/file" -> parsed doc | null
};

// ---------------------------------------------------------------- loading

async function getDoc(variant, file) {
  const key = variant + "/" + file;
  if (key in state.cache) return state.cache[key];
  let doc = null;
  try {
    const resp = await fetch("data/" + variant + "/" + file);
    if (resp.ok) doc = parseDoc(await resp.text());
  } catch (e) { /* offline / missing -> null */ }
  state.cache[key] = doc;
  return doc;
}

/* Parse markdown into sections. A section = one "## " block; paragraphs
 * are blank-line-separated blocks (headings included as their own
 * blocks so they participate in diff alignment). */
function parseDoc(text) {
  const lines = text.split("\n");
  const sections = [];
  let cur = null;
  for (const line of lines) {
    if (/^## /.test(line)) {
      cur = { title: line.slice(3).trim(), blocks: [line] };
      sections.push(cur);
    } else if (cur) {
      cur.blocks.push(line);
    }
  }
  for (const s of sections) {
    s.paraTexts = s.blocks.join("\n")
      .split(/\n\s*\n/)
      .map((b) => b.trim())
      .filter((b) => b !== "");
    s.md = s.blocks.join("\n").trim();
  }
  return { sections };
}

function sectionByTitle(doc, title) {
  return doc ? doc.sections.find((s) => s.title === title) : null;
}

/* Stable cross-version section id: the leading number when present
 * ("20. What is the Peace of God?" -> "n20", "Chapter 3: ..." -> "n3",
 * "Lesson 141" -> "n141"), else the punctuation/case-folded title.
 * Titles differ in case/wording between versions, numbers don't. */
function sectionId(title) {
  const m = /^(?:Chapter|Lesson|Lessons)\s+(\d{1,3})/.exec(title) ||
    /^(\d{1,3})[.\s]/.exec(title);
  if (m) return "n" + m[1];
  return "t" + ACIMCore.alignKey(title);
}

function sectionById(doc, id) {
  if (!doc) return null;
  for (const s of doc.sections) if (sectionId(s.title) === id) return s;
  return null;
}

// ---------------------------------------------------------------- tree

function buildTree() {
  const tree = document.getElementById("tree");
  tree.textContent = "";
  const variant = state.mode === "read" ? state.variantRead : state.variantA;
  for (const vol of CONFIG.volumes) {
    const volDiv = document.createElement("div");
    volDiv.className = "vol" +
      (state.volume === vol.file ? " active" : "");
    volDiv.textContent = vol.label;
    volDiv.onclick = () => { state.volume = vol.file; state.section = null;
      refresh(); };
    tree.appendChild(volDiv);
    // sections are filled asynchronously per volume
  }
  fillSections(variant);
}

async function fillSections(variant) {
  const tree = document.getElementById("tree");
  // remove old section lists
  tree.querySelectorAll(".sec-list").forEach((n) => n.remove());
  const vol = CONFIG.volumes.find((v) => v.file === state.volume);
  if (!vol) return;
  const doc = await getDoc(variant, vol.file);
  const list = document.createElement("div");
  list.className = "sec-list";
  // insert right after the active volume div
  const activeVol = tree.querySelector(".vol.active");
  if (!doc) {
    const none = document.createElement("div");
    none.className = "sec";
    none.textContent = "(not available in this version)";
    list.appendChild(none);
  } else {
    for (const s of doc.sections) {
      const sec = document.createElement("div");
      sec.className = "sec" +
        (state.section === s.title ? " active" : "");
      sec.textContent = s.title;
      sec.title = s.title;
      sec.onclick = () => { state.section = s.title; refresh(); };
      list.appendChild(sec);
    }
  }
  if (activeVol) activeVol.after(list);
  else tree.appendChild(list);
}

// ---------------------------------------------------------------- read

function renderRead(doc) {
  const body = document.getElementById("body");
  if (!doc) {
    body.innerHTML = '<p class="placeholder">This version does not include ' +
      "this volume.</p>";
    return;
  }
  const secs = state.section
    ? doc.sections.filter((s) => s.title === state.section)
    : doc.sections;
  body.innerHTML = marked.parse(secs.map((s) => s.md).join("\n\n"));
}

// ---------------------------------------------------------------- diff

function diffParaHtml(aText, bText, counts) {
  // display preprocessing: strip md heading markers and bold idea marks
  const strip = (t) => t
    .replace(/^#{2,4}\s*/, "")
    .replace(/\*\*(.+?)\*\*/g, "$1");
  const a = strip(aText);
  const b = strip(bText);
  const kind = ACIMCore.classifyPair(a, b, state.ignore);
  counts[kind] = (counts[kind] || 0) + 1;

  const div = document.createElement("div");
  div.className = "diff-para";
  if (/^#{2,4}\s/.test(aText) || /^#{2,4}\s/.test(bText)) {
    div.classList.add("heading");
  }
  if (kind === "identical" || kind === "typographic") {
    // typographic = equal under the current ignore-options; render it
    // like an identical paragraph (no special marker)
    if (!state.showIdentical) { div.style.display = "none"; return div; }
    div.textContent = a;
    return div;
  }
  for (const ch of ACIMCore.diffTokens(a, b, state.ignore)) {
    const span = document.createElement(ch.op === "del" ? "del"
      : (ch.op === "ins" ? "ins" : "span"));
    span.textContent = ch.text;
    div.appendChild(span);
  }
  return div;
}

function renderDiffSection(title, secA, secB, container) {
  const h = document.createElement("h3");
  h.className = "diff-title";
  h.textContent = title;
  container.appendChild(h);

  const counts = {};
  const aParas = secA ? secA.paraTexts : [];
  const bParas = secB ? secB.paraTexts : [];
  // (missing-section cases fall out naturally: empty side => all
  //  paragraphs align as insert/delete and get counted there)

  let hidden = 0;
  const ops = ACIMCore.alignParagraphs(aParas, bParas);
  for (const op of ops) {
    if (op.op === "equal") {
      for (let k = 0; k < op.ai2 - op.ai1; k++) {
        const div = diffParaHtml(aParas[op.ai1 + k],
          bParas[op.bi1 + k], counts);
        if (div.style.display === "none") hidden++;
        else container.appendChild(div);
      }
    } else if (op.op === "replace") {
      const n = Math.max(op.ai2 - op.ai1, op.bi2 - op.bi1);
      for (let k = 0; k < n; k++) {
        const a = k < op.ai2 - op.ai1 ? aParas[op.ai1 + k] : null;
        const b = k < op.bi2 - op.bi1 ? bParas[op.bi1 + k] : null;
        if (a !== null && b !== null) {
          container.appendChild(diffParaHtml(a, b, counts));
        } else {
          const div = document.createElement("div");
          div.className = "diff-para " + (a !== null ? "only-a" : "only-b");
          div.textContent = a !== null ? a : b;
          counts[a !== null ? "onlyA" : "onlyB"] =
            (counts[a !== null ? "onlyA" : "onlyB"] || 0) + 1;
          container.appendChild(div);
        }
      }
    } else if (op.op === "delete") {
      for (let k = op.ai1; k < op.ai2; k++) {
        const div = document.createElement("div");
        div.className = "diff-para only-a";
        div.textContent = aParas[k];
        counts.onlyA = (counts.onlyA || 0) + 1;
        container.appendChild(div);
      }
    } else { // insert
      for (let k = op.bi1; k < op.bi2; k++) {
        const div = document.createElement("div");
        div.className = "diff-para only-b";
        div.textContent = bParas[k];
        counts.onlyB = (counts.onlyB || 0) + 1;
        container.appendChild(div);
      }
    }
  }
  if (hidden > 0) {
    const note = document.createElement("div");
    note.className = "diff-hidden-note";
    note.textContent = hidden + " identical paragraph(s) hidden";
    container.appendChild(note);
  }
  return counts;
}

async function renderDiff() {
  const body = document.getElementById("body");
  body.textContent = "";
  const summary = document.getElementById("diff-summary");
  const vol = CONFIG.volumes.find((v) => v.file === state.volume);
  const [docA, docB] = await Promise.all([
    getDoc(state.variantA, state.volume),
    getDoc(state.variantB, state.volume),
  ]);
  if (!docA && !docB) {
    body.innerHTML = '<p class="placeholder">Volume not available in ' +
      "either version.</p>";
    summary.hidden = true;
    return;
  }
  const total = {};
  const labelA = variantLabel(state.variantA);
  const labelB = variantLabel(state.variantB);

  // pair sections across versions by stable section id
  const pairs = [];
  const seenIds = new Set();
  if (docA) for (const s of docA.sections) {
    const id = sectionId(s.title);
    seenIds.add(id);
    if (state.section && s.title !== state.section) continue;
    pairs.push([s, sectionById(docB, id)]);
  }
  if (docB) for (const s of docB.sections) {
    if (seenIds.has(sectionId(s.title))) continue;
    if (state.section) continue;
    pairs.push([null, s]);  // only in B
  }

  for (const [secA, secB] of pairs) {
    const title = (secA && secA.title) || (secB && secB.title) || "?";
    const wrap = document.createElement("div");
    wrap.className = "diff-section";
    const counts = renderDiffSection(title, secA, secB, wrap);
    for (const [k, v] of Object.entries(counts)) {
      total[k] = (total[k] || 0) + v;
    }
    body.appendChild(wrap);
  }

  const fmt = (n, cls) => n ? '<span class="' + cls + '">' + n +
    "</span>" : "0";
  summary.hidden = false;
  summary.innerHTML =
    labelA + " (A) vs " + labelB + " (B) — " +
    "identical: " + fmt(total.identical || 0, "") +
    ", typographic: " + fmt(total.typographic || 0, "") +
    ", changed: " + fmt(total.changed || 0, "") +
    ', <span class="n-del">only A: ' + fmt(total.onlyA || 0, "n-del") +
    "</span>, " +
    '<span class="n-ins">only B: ' + fmt(total.onlyB || 0, "n-ins") +
    "</span>";
}

// ---------------------------------------------------------------- glue

function variantLabel(id) {
  const v = CONFIG.variants.find((x) => x.id === id);
  return v ? v.label : id;
}

function updateScopeTitle() {
  const vol = CONFIG.volumes.find((v) => v.file === state.volume);
  const el = document.getElementById("scope-title");
  if (state.mode === "read") {
    el.textContent = variantLabel(state.variantRead) + " — " +
      (vol ? vol.label : "") + (state.section ? " — " + state.section : "");
  } else {
    el.textContent = "Diff: " + (vol ? vol.label : "") +
      (state.section ? " — " + state.section : " (full volume)");
  }
}

async function refresh() {
  updateScopeTitle();
  buildTree();
  if (state.mode === "read") {
    document.getElementById("diff-summary").hidden = true;
    const doc = await getDoc(state.variantRead, state.volume);
    renderRead(doc);
  } else {
    await renderDiff();
  }
}

function setMode(mode) {
  state.mode = mode;
  document.getElementById("mode-read").classList.toggle("active",
    mode === "read");
  document.getElementById("mode-diff").classList.toggle("active",
    mode === "diff");
  document.getElementById("version-label-read").hidden = mode !== "read";
  document.getElementById("diff-controls").hidden = mode !== "diff";
  refresh();
}

async function loadAttribution() {
  let a;
  try {
    const resp = await fetch("data/attribution.json");
    if (!resp.ok) return;
    a = await resp.json();
  } catch (e) { return; }  // leave the loading note in place

  document.getElementById("attribution-loading").hidden = true;
  document.getElementById("attribution-content").hidden = false;

  const w = a.work;
  document.getElementById("attr-work").textContent =
    `${w.title} — claimed author: ${w.claimed_author}; ` +
    `scribe: ${w.scribe}.`;
  const legal = a.underlying_work_legal;
  const esc = (s) => String(s).replace(/[&<>"']/g, (ch) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;",
    "'": "&#39;"}[ch]));
  document.getElementById("attr-legal").innerHTML =
    `<p><b>Edition transcribed (per Wikisource):</b> ${esc(legal.edition)}`
    + `<p><b>Source cited:</b> ${esc(legal.source)}`
    + `<p><b>Public-domain proof note:</b> ${esc(legal.notes)}`;
  document.getElementById("attr-sparkly-license").textContent =
    a.sparkly_license;

  const rows = [];
  for (const [vid, info] of Object.entries(a.variants)) {
    rows.push(`<tr><td>${vid}</td>` +
      `<td><a href="${info.url}">${info.url}</a></td>` +
      `<td><code>${info.sha256.slice(0, 12)}…</code></td></tr>`);
  }
  for (const lib of a.libraries) {
    rows.push(`<tr><td>${lib.name} (${lib.license})</td>` +
      `<td><a href="${lib.license_file}">license</a> · ` +
      `<a href="${lib.homepage}">homepage</a></td>` +
      `<td>${lib.desc}</td></tr>`);
  }
  document.getElementById("attr-sources").innerHTML =
    "<table>" + rows.join("") + "</table>";
  document.getElementById("attr-generated").textContent =
    a.generated_note;
}

function init() {
  loadAttribution();
  for (const v of CONFIG.variants) {
    for (const id of ["version-read", "version-a", "version-b"]) {
      const opt = document.createElement("option");
      opt.value = v.id;
      opt.textContent = v.label;
      document.getElementById(id).appendChild(opt);
    }
  }
  document.getElementById("version-read").value = state.variantRead;
  document.getElementById("version-a").value = state.variantA;
  document.getElementById("version-b").value = state.variantB;

  document.getElementById("version-read").onchange = (e) => {
    state.variantRead = e.target.value; refresh();
  };
  document.getElementById("version-a").onchange = (e) => {
    state.variantA = e.target.value; refresh();
  };
  document.getElementById("version-b").onchange = (e) => {
    state.variantB = e.target.value; refresh();
  };
  document.getElementById("mode-read").onclick = () => setMode("read");
  document.getElementById("mode-diff").onclick = () => setMode("diff");
  document.getElementById("nav-toggle").onclick = () => {
    document.body.classList.toggle("nav-open");
  };
  // on narrow screens, collapse the nav after choosing a section
  document.getElementById("tree").addEventListener("click", (e) => {
    if (e.target.closest(".sec, .vol") &&
        typeof window.matchMedia === "function" &&
        window.matchMedia("(max-width: 800px)").matches) {
      document.body.classList.remove("nav-open");
    }
  });

  const bindIg = (id, key) => {
    document.getElementById(id).onchange = (e) => {
      state.ignore[key] = e.target.checked;
      if (state.mode === "diff") renderDiff();
    };
  };
  bindIg("ig-case", "case");
  bindIg("ig-punct", "punct");
  bindIg("ig-quotes", "quotes");
  bindIg("ig-ws", "ws");
  document.getElementById("show-identical").onchange = (e) => {
    state.showIdentical = e.target.checked;
    if (state.mode === "diff") renderDiff();
  };

  refresh();
}

document.addEventListener("DOMContentLoaded", init);