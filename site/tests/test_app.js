#!/usr/bin/env node
/*
 * Integration test for the ACIM reader SPA using jsdom.
 * Loads index.html, executes vendor+app scripts, stubs fetch() to serve
 * files from site/data, then exercises read mode, diff mode, scope
 * changes and ignore-options. Run: node tests/test_app.js
 */
const fs = require("fs");
const path = require("path");
const { JSDOM } = require("jsdom");

const SITE = path.join(__dirname, "..");
let failures = 0;
function check(name, cond, extra) {
  if (cond) console.log("ok  -", name);
  else { failures++; console.log("FAIL-", name, extra ?? ""); }
}

async function main() {
  const html = fs.readFileSync(path.join(SITE, "index.html"), "utf8");
  const dom = new JSDOM(html, { url: "http://localhost:8000/",
    runScripts: "outside-only", pretendToBeVisual: true });
  const { window } = dom;

  // fetch stub serving site/data/* from disk
  window.fetch = async (url) => {
    let p = null;
    const m = /^data\/([^/]+)\/([^/]+)$/.exec(url);
    if (m) p = path.join(SITE, "data", m[1], m[2]);
    else if (url === "data/attribution.json")
      p = path.join(SITE, "data", "attribution.json");
    if (!p || !fs.existsSync(p)) return { ok: false, status: 404 };
    const text = fs.readFileSync(p, "utf8");
    return { ok: true, status: 200,
      text: async () => text,
      json: async () => JSON.parse(text) };
  };

  // execute scripts in order (as <script> tags would)
  for (const f of ["vendor/diff.min.js", "vendor/marked.umd.js",
    "core.js", "app.js"]) {
    window.eval(fs.readFileSync(path.join(SITE, f), "utf8"));
  }
  window.document.dispatchEvent(
    new window.Event("DOMContentLoaded", { bubbles: true }));
  // let async init/refresh settle
  await new Promise((r) => setTimeout(r, 300));

  const doc = window.document;

  // --- initial read mode
  check("sidebar has 5 volumes",
    doc.querySelectorAll("#tree .vol").length === 5);
  const body = doc.getElementById("body");
  check("read mode rendered text volume",
    body.querySelectorAll("h2").length > 20,
    body.querySelectorAll("h2").length);
  check("scope title mentions Wikisource",
    doc.getElementById("scope-title").textContent.includes("Wikisource"));

  // --- click a chapter section
  const ch1 = [...doc.querySelectorAll("#tree .sec")]
    .find((e) => e.textContent.startsWith("Chapter 1:"));
  check("chapter 1 in tree", !!ch1);
  ch1.dispatchEvent(new window.Event("click", { bubbles: true }));
  await new Promise((r) => setTimeout(r, 200));
  check("section view shows one chapter",
    body.querySelectorAll("h2").length === 1 &&
    body.textContent.includes("Principles of Miracles"));

  // --- switch to diff mode (wikisource vs sparkly, chapter 1)
  doc.getElementById("mode-diff")
    .dispatchEvent(new window.Event("click", { bubbles: true }));
  await new Promise((r) => setTimeout(r, 300));
  const summary = doc.getElementById("diff-summary");
  check("diff summary visible", !summary.hidden);
  check("diff summary mentions both versions",
    summary.textContent.includes("Wikisource") &&
    summary.textContent.includes("Sparkly"));
  const paras = body.querySelectorAll(".diff-para");
  check("diff paragraphs rendered", paras.length > 10, paras.length);

  // --- typographic paragraphs render plain (no marker), counted only
  check("no ~ typographic styling remains",
    body.querySelectorAll(".diff-para.typographic").length === 0);
  check("summary counts typographic paragraphs",
    /typographic: \d+/.test(summary.textContent),
    summary.textContent);

  // --- known wikisource-vs-sparkly difference in Manual lesson 20:
  // 'nonexistent' (wikisource) vs 'non-existent' (sparkly),
  // 'defense' vs 'defence'
  const volMan = [...doc.querySelectorAll("#tree .vol")]
    .find((e) => e.textContent === "Manual for Teachers");
  volMan.dispatchEvent(new window.Event("click", { bubbles: true }));
  await new Promise((r) => setTimeout(r, 300));
  const m20 = [...doc.querySelectorAll("#tree .sec")]
    .find((e) => e.textContent.startsWith("20."));
  check("manual lesson 20 in tree", !!m20);
  m20.dispatchEvent(new window.Event("click", { bubbles: true }));
  await new Promise((r) => setTimeout(r, 300));
  const delTexts = [...body.querySelectorAll("del")]
    .map((e) => e.textContent).join(" ");
  const insTexts = [...body.querySelectorAll("ins")]
    .map((e) => e.textContent).join(" ");
  check("man:20 shows nonexistent/non-existent diff",
    /nonexistent/.test(delTexts) && /non-existent/.test(insTexts),
    delTexts.slice(0, 100) + " / " + insTexts.slice(0, 100));
  check("man:20 shows defense/defence diff",
    /defense/.test(delTexts) && /defence/.test(insTexts));

  // --- ignore-case toggle: 'One'/'one' difference in man:20 is hidden
  // by default (case ignored); turning it off must change counts
  const changedBefore = /changed: (\d+)/.exec(
    doc.getElementById("diff-summary").textContent)?.[1];
  doc.getElementById("ig-case").checked = false;
  doc.getElementById("ig-case")
    .dispatchEvent(new window.Event("change", { bubbles: true }));
  await new Promise((r) => setTimeout(r, 300));
  const changedAfter = /changed: (\d+)/.exec(
    doc.getElementById("diff-summary").textContent)?.[1];
  check("ignore-case toggle changes counts",
    Number(changedAfter) > Number(changedBefore),
    `${changedBefore} -> ${changedAfter}`);
  // restore
  doc.getElementById("ig-case").checked = true;
  doc.getElementById("ig-case")
    .dispatchEvent(new window.Event("change", { bubbles: true }));
  await new Promise((r) => setTimeout(r, 300));

  // --- full-volume diff scope: click the Text volume
  const volText = [...doc.querySelectorAll("#tree .vol")]
    .find((e) => e.textContent === "Text");
  volText.dispatchEvent(new window.Event("click", { bubbles: true }));
  await new Promise((r) => setTimeout(r, 1500));
  check("full-volume diff has many sections",
    body.querySelectorAll(".diff-section").length > 25,
    body.querySelectorAll(".diff-section").length);

  // --- workbook volume exists in all versions
  const volWb = [...doc.querySelectorAll("#tree .vol")]
    .find((e) => e.textContent === "Workbook for Students");
  check("workbook volume in tree", !!volWb);

  // --- attribution footer
  await new Promise((r) => setTimeout(r, 200));
  const attrContent = doc.getElementById("attribution-content");
  check("attribution footer populated", !attrContent.hidden);
  check("footer lists library licenses",
    doc.getElementById("attr-sources").textContent.includes("marked") &&
    doc.getElementById("attr-sources").textContent.includes("BSD"));
  check("footer shows underlying-work legal status",
    doc.getElementById("attr-legal").textContent.includes(
      "invalidating the copyright"));
  check("footer shows sparkly MIT license",
    doc.getElementById("attr-sparkly-license").textContent.includes(
      "MIT License"));

  // per-variant ATTRIBUTION.md files are served under data/
  const attrSparkly = await (await window.fetch(
    "data/sparkly/ATTRIBUTION.md")).text();
  check("sparkly ATTRIBUTION has repo MIT license",
    attrSparkly.includes("MIT License") &&
    attrSparkly.includes("Richard R. Mercer"));
  const attrWs = await (await window.fetch(
    "data/wikisource/ATTRIBUTION.md")).text();
  check("wikisource ATTRIBUTION has court-judgment note",
    attrWs.includes("invalidating the copyright"));

  // --- mobile nav toggle
  const toggle = doc.getElementById("nav-toggle");
  check("nav toggle exists", !!toggle);
  toggle.dispatchEvent(new window.Event("click", { bubbles: true }));
  check("nav toggle opens nav", doc.body.classList.contains("nav-open"));
  toggle.dispatchEvent(new window.Event("click", { bubbles: true }));
  check("nav toggle closes nav",
    !doc.body.classList.contains("nav-open"));

  console.log(failures ? `\n${failures} FAILURES` : "\nall passed");
  process.exit(failures ? 1 : 0);
}

main().catch((e) => { console.error(e); process.exit(1); });