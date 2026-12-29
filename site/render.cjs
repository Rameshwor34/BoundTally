"use strict"

// Render the reviewed research sources at build time. No Markdown parser,
// typesetter or external font host is needed in a reader's browser.
const fs = require("node:fs")
const path = require("node:path")
const katex = require("katex")
const md = require("markdown-it")({html: false})
const notation = require("./notation.cjs")
const [out, ...names] = process.argv.slice(2)
const read = file => fs.readFileSync(file, "utf8").replace(/\r\n/g, "\n")
const write = (file, content) => fs.writeFileSync(path.join(out, file), content + "\n")
const esc = md.utils.escapeHtml
const repo = "https://github.com/Rameshwor34/BoundTally/blob/main/docs/"
const styles = new Map()

function typeset(tex, displayMode = false) {
  const html = katex.renderToString(tex, {
    displayMode, output: "htmlAndMathml", throwOnError: true,
    strict: "error", trust: false, maxExpand: 1000, maxSize: 10
  })
  // Move KaTeX's layout declarations into a local stylesheet to preserve
  // the strict policy against inline styles, including in the offline app.
  return html.replace(/ style="([^"]+)"/g, (_, css) => {
    if (!/^[a-z0-9 .:;%-]+$/i.test(css)) throw Error("Unexpected math style")
    if (!styles.has(css)) styles.set(css, styles.size)
    return ' data-layout="' + styles.get(css) + '"'
  })
}

md.inline.ruler.before("escape", "math_inline", (state, silent) => {
  const {src, pos} = state
  if (src[pos] !== "$") return false
  const end = src.indexOf("$", pos + 1)
  if (end <= pos + 1 || end >= state.posMax || /\d/.test(src[end + 1] || "")) return false
  const tex = src.slice(pos + 1, end)
  if (tex !== tex.trim() || tex.includes("\n")) return false
  if (!silent) state.push("math_inline", "math", 0).content = tex
  state.pos = end + 1
  return true
})
md.renderer.rules.math_inline = (tokens, i) => typeset(tokens[i].content)
const fence = md.renderer.rules.fence
md.renderer.rules.fence = (tokens, i, options, env, self) => {
  if (tokens[i].info !== "math") return fence(tokens, i, options, env, self)
  const number = ++env.equations
  return '<figure id="eq-' + number + '" class="equation"><div>' +
    typeset(tokens[i].content.trim(), true) + '</div><a title="Link to equation ' + number +
    '" aria-label="Equation ' + number + '" href="#eq-' + number + '">(' + number + ')</a></figure>\n'
}
md.renderer.rules.table_open = () => '<div class="table" tabindex="0" role="region" aria-label="Scrollable data table"><table>\n'
md.renderer.rules.table_close = () => '</table></div>\n'
md.renderer.rules.link_open = (tokens, i, options, env, self) => {
  const token = tokens[i]
  const dest = token.attrGet("href")
  if (/^[A-Z_0-9]+\.md$/.test(dest)) {
    const name = dest.slice(0, -3)
    token.attrSet("href", names.includes(name) ? name + ".html" : repo + dest)
  } else if (/^\.\.\/results\/[\w-]+\.json$/.test(dest)) {
    token.attrSet("href", path.basename(dest))
  }
  return self.renderToken(tokens, i, options)
}

function example() {
  const cases = JSON.parse(read(0))
  const {vendors, scenarios, nominal} = cases
  if (scenarios.length !== vendors.length + 1) throw Error("Incomplete ledger scenarios")
  for (const [g, row] of scenarios.entries()) {
    const displayed = vendors.slice(0, g).reduce((sum, v) => sum + v[1], nominal)
    if (row.proposed !== displayed) throw Error("Displayed sum disagrees with the ledger")
  }
  return [
    '<section class="experiment" aria-labelledby="question">',
    '<div class="eyebrow">Interactive example</div>',
    '<h4 id="question">Would the next invoice fit?</h4>',
    '<label for="gamma">Vendor errors covered ' + typeset("\\Gamma") + ' <output id="count" for="gamma">2</output></label>',
    '<input type="range" min="0" max="3" value="2" step="1" id="gamma" disabled data-ledger="' + esc(JSON.stringify(cases)) + '">',
    '<div class="ticks" aria-hidden="true"><span>0</span><span>1</span><span>2</span><span>3</span></div>',
    '<p>The budget is 1,000. A new invoice adds 50 to the nominal total and 50 to vendor A’s possible error. Move the slider to change which errors the ledger covers.</p>',
    '<div class="vendors" aria-label="Potential extra loss after the invoice">',
    ...vendors.map(([name, amount], i) =>
      '<span data-covered="' + (i < 2) + '">' + esc(name) + ' · ' + amount + '<small>' + (i < 2 ? "Covered" : "Outside reserve") + '</small></span>'),
    '</div><div class="calculation" aria-live="polite" aria-atomic="true">',
    '<div>Before <b id="before">920</b></div><div>Proposed <b id="after">1,020</b></div>',
    '<strong id="outcome" data-fits="false">Refuse · 20 over</strong></div>',
    '<p id="arithmetic">670 + 230 + 120 = 1,020</p>',
    '<p id="remaining" aria-live="polite">The refused invoice leaves 80 available.</p>',
    '<small class="explain">Each position uses a reservation calculated by the BoundTally ledger. The written example below uses two vendor errors.</small></section>'
  ].join("\n")
}

function render(name) {
  if (!/^[A-Z_0-9]+$/.test(name)) throw Error("Unexpected article name")
  const theory = name === "THEORY"
  const source = notation(read("docs/" + name + ".md"), name)
    .replace(/^\$\$[ \t]*\n([\s\S]*?)^\$\$[ \t]*$/gm, "~~~math\n$1~~~")
  const env = {equations: 0}
  const tokens = md.parse(source, env)
  if (tokens[0].tag !== "h1") throw Error("Missing article title")
  const title = esc(tokens.splice(0, 3)[1].content)
  const toc = []
  const used = new Set()
  for (let i = 0; i < tokens.length; i++) {
    const token = tokens[i]
    if (token.type === "paragraph_open" && tokens[i + 1].content.startsWith("**Proof.**")) token.attrSet("class", "proof")
    if (token.type !== "heading_open") continue
    const heading = tokens[i + 1].content
    const id = heading.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "")
    if (!id || used.has(id)) throw Error("Invalid heading in " + name + " " + heading)
    used.add(id)
    token.attrSet("id", id)
    const example = theory && heading === "Worked example"
    if (token.tag === "h2" || example) {
      const text = sectionLabel(heading)
      // Reuse the article's inline math rules for section titles. Strip
      // link wrappers so a linked heading cannot nest anchors in the menu.
      const parts = md.parseInline(text, env)[0].children
        .filter(part => part.type !== "link_open" && part.type !== "link_close")
      const label = md.renderer.renderInline(parts, md.options, env)
      toc.push('<a href="#' + id + '">' + label + '</a>')
    }
  }
  let body = md.renderer.render(tokens, md.options, env)
  // A small number of frozen Markdown tables encode text alignment.
  body = body.replace(/ style="text-align:(left|right|center)"/g, ' class="align-$1"')
  if (theory) {
    if (!used.has("worked-example") || !env.equations) throw Error("Proof example or equations missing")
    body = body.replace('id="worked-example">Worked example</h3>', all => all + example())
  }
  if (body.includes(' style="') || body.includes("$$") || body.includes('class="katex-error"')) {
    throw Error("Unrendered markup in " + name)
  }
  const minutes = Math.ceil(source.split(/\s+/).length / 190)
  const label = theory ? "Mathematical foundations" : "Research library"
  const key = theory ? [
    '<div class="key"><div class="eyebrow">The loss bound</div>',
    typeset("L(S) \\;\\le\\; W(S) \\;\\le\\; B", true),
    '<span>Actual loss ≤ exposure ≤ budget</span><a href="#theorem-1-loss-stays-within-budget">See the conditions ↓</a></div>'
  ].join("") : ""
  const links = '<nav aria-label="Article sections">' + toc.join("") + '</nav>'
  const related = theory ? '<a href="THREAT_MODEL.html">Read the threat model →</a>' : '<a href="THEORY.html">Read the proofs →</a>'
  const page = [
    '<!doctype html><html lang="en"><head><meta charset="utf-8">',
    '<meta name="viewport" content="width=device-width,initial-scale=1">',
    '<meta http-equiv="Content-Security-Policy" content="default-src \'self\'; font-src \'self\' data:; object-src \'none\'; base-uri \'none\'; form-action \'none\'">',
    '<meta name="referrer" content="no-referrer"><title>' + title + ' | BoundTally</title>',
    '<link rel="icon" href="mark.svg">',
    body.includes('class="katex"') ? '<link rel="stylesheet" href="math.css">' : "",
    '<link rel="stylesheet" href="reader.css"><script defer src="reader.js"></script></head>',
    '<body id="top"><a class="skip" href="#article">Skip to article</a>',
    '<header><div class="wrap"><a class="brand" href="./#overview"><img src="mark.svg" width="34" height="34" alt="">BoundTally</a>',
    '<a href="./#results">← Research</a><a class="sim" href="./#lab">Run simulator ↗</a></div></header>',
    '<main><div class="banner"><div class="wrap"><div><div class="eyebrow">' + label + '</div>',
    '<h1>' + title + '</h1><div class="meta">' + minutes + ' min read' +
      (theory ? ' <span>·</span> ' + env.equations + ' equations <span>·</span> <a href="#worked-example">Try the example ↓</a>' : "") + '</div></div>' + key + '</div></div>',
    '<div class="wrap layout"><aside><div class="eyebrow">On this page</div>' + links,
    '<div class="utilities"><button type="button" id="print" hidden>Print / Save PDF</button>',
    '<a href="' + repo + name + '.md">Source on GitHub ↗</a></div></aside>',
    '<article id="article">' + body + '<footer>' + related + '<a href="#top">Back to top ↑</a></footer></article></div></main></body></html>'
  ].join("\n")
  write(name + ".html", page)
}

function sectionLabel(heading) {
  return heading.replace(/^Theorem (\d+)\. /, "$1. ").replace(/^Statement 4\. /, "4. ")
}

for (const name of names) render(name)

const base = path.join(__dirname, "node_modules/katex")
const css = read(path.join(base, "dist/katex.min.css")).replace(/src:url\(fonts\/([\w-]+\.woff2)\)[^}]+/g, (_, file) => {
  const font = fs.readFileSync(path.join(base, "dist/fonts", file)).toString("base64")
  return 'src:url(data:font/woff2;base64,' + font + ') format("woff2")'
})
if (css.includes("url(fonts/")) throw Error("Unbundled font")
const declarations = Array.from(styles, ([css, id]) => '.katex [data-layout="' + id + '"]{' + css + '}')
write("math.css", [css, ...declarations].join("\n"))
write("NOTICE.txt", read("site/NOTICE.txt").trimEnd() + "\n\nKaTeX and its fonts\n" + read(path.join(base, "LICENSE")).trimEnd())
