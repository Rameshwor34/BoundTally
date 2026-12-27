"use strict"

// These pages contain frozen research tables. Typeset only their mathematical
// labels and the packed-planner derivation, leaving numeric observations intact.
const pages = new Set(["BENCH", "THREAT_MODEL", "RESULTS", "V04", "LIVE", "VALIDATION", "EXTERNAL", "DEMAND"])

function terms(text, demandProof) {
  const pattern = demandProof
    ? /floor\(4B \/ \(G \+ 3Γ\)\)|1 ≤ Γ ≤ G|3Γ|\b[GBc]\b|Γ/gu
    : /(?<![\p{L}\p{N}_\\])[Γρ](?:=(?:all|\d+))?(?![=\p{L}\p{N}_])/gu
  return text.replace(pattern, term => {
    if (term.startsWith("floor(")) return String.raw`$\left\lfloor\frac{4B}{G + 3\Gamma}\right\rfloor$`
    const tex = term.replace("Γ", "\\Gamma").replace("ρ", "\\rho")
      .replace("all", "\\text{all}").replaceAll("≤", "\\leq").replace("=", " = ")
    return "$" + tex + "$"
  })
}

function notation(source, name) {
  const page = name.split(/[\\/]/).pop().replace(/\.md$/i, "").toUpperCase()
  if (!pages.has(page)) return source
  let fence = null
  return source.split("\n").map(line => {
    if (fence) {
      if (fence.test(line)) fence = null
      return line
    }
    const marker = /^ {0,3}(`{3,}|~{3,})/.exec(line)?.[1]
    if (marker) {
      fence = new RegExp("^ {0,3}" + marker[0] + "{" + marker.length + ",}\\s*$")
      return line
    }
    // Skip links, HTML, indented code, currency and existing math wholesale.
    if (/^(?: {4}|\t)|[\[\]<>$]|:\/\//.test(line)) return line
    const proof = page === "DEMAND" && /^(Consider G classes |For any common ceiling c, )/.test(line)
    return line.split(/(`+[^`]*`+)/).map((part, i) => i % 2 ? part : terms(part, proof)).join("")
  }).join("\n")
}

module.exports = notation
