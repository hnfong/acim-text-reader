#!/usr/bin/env node
/* Smoke tests for site/core.js (run: node tests/test_core.js) */
const path = require("path");
global.Diff = require(path.join(__dirname, "..", "node_modules", "diff"));
const C = require(path.join(__dirname, "..", "core.js"));

let failures = 0;
function check(name, cond, extra) {
  if (cond) console.log("ok  -", name);
  else { failures++; console.log("FAIL-", name, extra ?? ""); }
}

const OPTS = { case: true, punct: false, quotes: true, ws: true };

// --- token diff
let d = C.diffTokens(
  "their Source, which is far beyond evaluation.",
  "their Source,Which is far beyond human evaluation.", OPTS);
let s = d.map((c) => c.op[0] + ":" + c.text).join(" | ");
console.log("   ", s);
check("word diff marks which/Which",
  d.some((c) => c.op === "del" && c.text.includes("which")) &&
  d.some((c) => c.op === "ins" && c.text.includes("Which")));
check("word diff marks human insertion",
  d.some((c) => c.op === "ins" && /human/.test(c.text)));

// ignore-case option hides Which/which
d = C.diffTokens(
  "their Source, which is far beyond evaluation.",
  "their Source,Which is far beyond human evaluation.",
  { ...OPTS, case: false });
check("case-sensitive shows case change",
  d.some((c) => c.op !== "eq" && c.text.trim().toLowerCase() === "which"));
d = C.diffTokens(
  "their Source, which is far beyond evaluation.",
  "their Source,Which is far beyond human evaluation.",
  { ...OPTS, case: true, punct: true });
check("punct-ignore hides comma/space noise but keeps words",
  !d.some((c) => c.op === "del" && c.text.trim() === ","));

// reconstruction: eq+del == a, eq+ins == b
function reconstruct(a, b, opts) {
  const chunks = C.diffTokens(a, b, opts);
  const ra = chunks.filter((c) => c.op !== "ins")
    .map((c) => c.text).join("");
  const rb = chunks.filter((c) => c.op !== "del")
    .map((c) => (c.op === "eq" ? c.btext : c.text)).join("");
  return [ra === a, rb === b];
}
const [ra, rb] = reconstruct(
  "Hello, world — this is  a  test (with) punctuation.",
  "Hello, world! this is a test (without) punctuation??", OPTS);
check("reconstructs A", ra);
check("reconstructs B", rb);

// --- paragraph alignment
const A = ["alpha", "beta", "gamma", "delta"];
const B = ["ALPHA.", "beta!", "gamma", "epsilon"];
const ops = C.alignParagraphs(A, B);
console.log("   ", JSON.stringify(ops));
check("alignment: equal(3) + replace(delta→epsilon)",
  ops.length === 2 && ops[0].op === "equal" && ops[0].ai2 === 3 &&
  ops[1].op === "replace" && ops[1].ai1 === 3 && ops[1].bi2 === 4);

const ops2 = C.alignParagraphs(["x", "y"], ["x"]);
check("alignment: delete trailing",
  ops2.length === 2 && ops2[1].op === "delete" && ops2[1].ai2 === 2);
const ops3 = C.alignParagraphs(["x"], ["x", "new"]);
check("alignment: insert trailing",
  ops3.length === 2 && ops3[1].op === "insert" && ops3[1].bi2 === 2);

// --- classify
check("classify identical",
  C.classifyPair("same text", "same text", OPTS) === "identical");
check("classify typographic (quote style only)",
  C.classifyPair("God\u2019s peace", "God's peace", OPTS) === "typographic");
check("classify changed",
  C.classifyPair("in miracles", "among miracles", OPTS) === "changed");
check("classify typographic when case ignored",
  C.classifyPair("When they do not occur", "When they do NOT occur",
    { ...OPTS, case: true }) === "typographic");

// --- alignKey parity with python loose()
check("alignKey folds quotes/case/punct",
  C.alignKey("God\u2019s \u201cpeace\u201d \u2014 now!") ===
  C.alignKey("god's \"peace\" - now!"));

process.exit(failures ? 1 : 0);