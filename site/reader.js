"use strict"

const printArticle = document.querySelector("#print")
printArticle.hidden = false
printArticle.onclick = () => window.print()

const sidebar = document.querySelector("aside")
const narrow = matchMedia("(max-width:920px)")
const heading = sidebar.querySelector(".eyebrow")
const toggle = document.createElement("button")
toggle.className = "mobile-nav"
toggle.textContent = "On this page"
toggle.setAttribute("aria-expanded", "false")
toggle.onclick = () => toggle.setAttribute("aria-expanded", String(toggle.getAttribute("aria-expanded") !== "true"))
function layout() {
  if (narrow.matches) heading.replaceWith(toggle)
  else toggle.replaceWith(heading)
}
layout()
narrow.addEventListener("change", layout)

const sections = [...sidebar.querySelectorAll("nav a")].map(link => ({
  link, heading: document.getElementById(link.hash.slice(1))
}))
let active
function trackSection() {
  let current = sections[0]
  for (const section of sections) {
    if (section.heading.getBoundingClientRect().top < innerHeight * 0.28) current = section
  }
  if (innerHeight + scrollY >= document.documentElement.scrollHeight - 1) current = sections.at(-1)
  if (current === active) return
  active?.link.removeAttribute("aria-current")
  current?.link.setAttribute("aria-current", "location")
  active = current
}
addEventListener("scroll", trackSection, {passive:true})
addEventListener("resize", trackSection)
trackSection()

const gamma = document.querySelector("#gamma")
if (gamma) {
  const num = n => n.toLocaleString("en-US")
  const display = (id, text) => { document.getElementById(id).textContent = text }
  const reserve = values => values.reduce((sum, n) => sum + n, 0)
  function calculate() {
    const count = gamma.valueAsNumber
    const selected = [230, 120, 40].slice(0, count)
    const before = 620 + reserve([180, 120, 40].slice(0, count))
    const proposed = 670 + reserve(selected)
    const balance = 1000 - proposed
    display("count", count)
    display("before", num(before))
    display("after", num(proposed))
    display("arithmetic", [670, ...selected].join(" + ") + " = " + num(proposed))
    document.querySelectorAll(".vendors span").forEach((vendor, i) => {
      vendor.dataset.covered = String(i < count)
      vendor.querySelector("small").textContent = i < count ? "Covered" : "Outside reserve"
    })
    document.getElementById("outcome").dataset.fits = String(balance >= 0)
    display("outcome", balance >= 0 ? "Admit · " + balance + " left" : "Refuse · " + -balance + " over")
  }
  gamma.addEventListener("input", calculate)
  calculate()
}
