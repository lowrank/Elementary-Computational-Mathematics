// Typeset every formula of the built site with MathJax (the version the site loads) and
// fail on TeX errors and on undefined macros (which MathJax shows as red text).
//
//   npm install --prefix web/build/node mathjax-full@3.2.2
//   node web/check_math.mjs web/build/site web/build/node/node_modules/mathjax-full
import fs from "node:fs";
import path from "node:path";
import { createRequire } from "node:module";

const [siteDir = "web/build/site", mjDir = "web/build/node/node_modules/mathjax-full"] = process.argv.slice(2);
const require = createRequire(import.meta.url);
const js = (p) => require(path.resolve(mjDir, "js", p));
const { mathjax } = js("mathjax.js");
const { TeX } = js("input/tex.js");
const { liteAdaptor } = js("adaptors/liteAdaptor.js");
const { RegisterHTMLHandler } = js("handlers/html.js");
const { AllPackages } = js("input/tex/AllPackages.js");
const { STATE } = js("core/MathItem.js");
const { SerializedMmlVisitor } = js("core/MmlTree/SerializedMmlVisitor.js");

// The macros the site gives MathJax (javascripts/macros.js sets window.ECM_MACROS).
const window = {};
new Function("window", fs.readFileSync(path.join(siteDir, "javascripts", "macros.js"), "utf8"))(window);

RegisterHTMLHandler(liteAdaptor());
const tex = new TeX({
  packages: AllPackages.filter((p) => p !== "bussproofs"),
  tags: "ams",
  macros: window.ECM_MACROS,
});
const doc = mathjax.document("", { InputJax: tex });
const visitor = new SerializedMmlVisitor();

const decode = (s) =>
  s.replace(/&lt;/g, "<").replace(/&gt;/g, ">").replace(/&quot;/g, '"').replace(/&#39;/g, "'").replace(/&amp;/g, "&");

function* pages(dir) {
  for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
    const p = path.join(dir, entry.name);
    if (entry.isDirectory()) yield* pages(p);
    else if (entry.name === "index.html") yield p;
  }
}

let count = 0;
const problems = [];
const pattern = /<(span|div) class="arithmatex">([\s\S]*?)<\/\1>/g;
for (const file of pages(siteDir)) {
  const html = fs.readFileSync(file, "utf8");
  for (const m of html.matchAll(pattern)) {
    const body = decode(m[2]).trim();
    const display = body.startsWith("\\[");
    const formula = body.replace(/^\\[([]/, "").replace(/\\[)\]]$/, "");
    count += 1;
    let mml;
    try {
      mml = visitor.visitTree(doc.convert(formula, { display, end: STATE.CONVERT }));
    } catch (e) {
      problems.push(`${file}: exception ${e.message}: ${formula.slice(0, 100)}`);
      continue;
    }
    const undefinedMacro = mml.match(/<mtext[^>]*mathcolor="red"[^>]*>(\\[^<]*)<\/mtext>/);
    const error = mml.match(/<merror[^>]*data-mjx-error="([^"]*)"/);
    if (undefinedMacro || error) {
      const what = undefinedMacro ? `undefined ${undefinedMacro[1]}` : `error ${error[1]}`;
      problems.push(`${path.relative(siteDir, file)}: ${what} in ${formula.replace(/\s+/g, " ").slice(0, 100)}`);
    }
  }
}
for (const p of problems) console.log(p);
console.log(`${count} formulas checked, ${problems.length} problem(s)`);
process.exit(problems.length ? 1 : 0);
