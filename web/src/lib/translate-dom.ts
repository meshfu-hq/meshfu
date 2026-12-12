// Puts a page into another language where it is shown, so that no screen has to be written twice.
//
// The page is written in US English. This watches what is on screen (text, and the placeholder, title, label and
// alt of things) and swaps each English sentence for the one in the chosen language file. A sentence with values
// in it ("{0} of {1} tiles stored") is recognized with the values taken out and put back. What has no entry in
// the file stays English. Anything inside an element marked translate="no" (what people wrote: messages, names)
// is left alone.
//
// This one function is everything, with nothing from outside it, because plugin frames are given a copy of it as text.
export function translator(doc: Document, words: Record<string, string>) {
  const ATTRS = ['placeholder', 'title', 'aria-label', 'alt']
  const exact = new Map<string, string>(), patterns: { re: RegExp; to: string; n: number }[] = []
  const seen = new Map<string, string>()                    // what was already worked out
  const english = new WeakMap<Node, string>(), ours = new WeakMap<Node, string>()
  const attrEnglish = new WeakMap<Element, Record<string, string>>(), attrOurs = new WeakMap<Element, Record<string, string>>()
  const esc = (s: string) => s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')

  function load(next: Record<string, string>) {
    exact.clear(); patterns.length = 0; seen.clear()
    for (const key in next) {
      const to = next[key]
      if (typeof to !== 'string' || !to || key[0] === '_') continue
      const k = key.replace(/\s+/g, ' ').trim()
      if (!/\{\w+\}/.test(k)) { exact.set(k, to.trim()); continue }
      const literal = k.replace(/\{\w+\}/g, '')
      if ((literal.match(/[A-Za-zÀ-ɏ]/g) || []).length < 5) continue       // "{0} · {1}" or "{0} and {1}" would match nearly everything
      const names: string[] = []
      const re = new RegExp('^' + k.split(/(\{\w+\})/).map((part) => { const m = /^\{(\w+)\}$/.exec(part); if (m) { names.push(m[1]); return '([\\s\\S]*?)' } return esc(part) }).join('') + '$')
      let out = to.trim()
      names.forEach((name, i) => { out = out.split('{' + name + '}').join('\u0001' + i + '\u0002') })
      patterns.push({ re, to: out, n: literal.length })
    }
    patterns.sort((a, b) => b.n - a.n)                      // the sentence with the most fixed words is tried first
  }

  function say(text: string, depth = 0): string {
    if (!exact.size && !patterns.length) return text
    const m = /^(\s*)([\s\S]*?)(\s*)$/.exec(text)!
    const core = m[2].replace(/\s+/g, ' ')
    if (core.length < 2 || core.length > 900 || !/[A-Za-z]{2}/.test(core)) return text
    let out = depth ? undefined : seen.get(core)        // a piece of a longer sentence is worked out afresh: it may not go as deep
    if (out === undefined) {
      out = exact.get(core)
      if (out === undefined && depth < 3) {
        for (const p of patterns) {
          const hit = p.re.exec(core)
          if (hit) { out = p.to.replace(/\u0001(\d+)\u0002/g, (_all, i) => say(hit[Number(i) + 1] || '', depth + 1)); if (out === core) out = undefined; else break }
        }
      }
      if (out === undefined && depth < 3) {                 // a list of things, each of which may have an entry: "read messages; send messages"
        for (const sep of [' · ', '; ', ', ']) {
          const parts = core.split(sep)
          if (parts.length < 2 || parts.length > 40) continue
          const said = parts.map((part) => say(part, depth + 1))
          // only when no piece is left in English words (a name or a number may stay): a sentence half in one
          // language and half in another reads worse than one left whole in English
          const english = (part: string, i: number) => part === parts[i] && /\b[a-z]{3,}\b[^]*\b[a-z]{3,}\b/.test(part)
          if (said.some((part, i) => part !== parts[i]) && !said.some(english)) { out = said.join(sep); break }
        }
      }
      out = out === undefined ? core : out
      if (seen.size > 6000) seen.clear()
      if (!depth) seen.set(core, out)
    }
    return out === core ? text : m[1] + out + m[3]
  }

  const skip = (el: Element | null) => !el || !!el.closest('[translate="no"], script, style, textarea, [contenteditable], .maplibregl-ctrl-attrib, .pop-name')
  function text(node: Node) {
    const now = node.nodeValue || ''
    if (ours.get(node) !== now) english.set(node, now)      // the page wrote this, so it is English
    if (skip(node.parentElement)) return
    const out = say(english.get(node) || '')
    if (out !== now) { ours.set(node, out); node.nodeValue = out } else ours.set(node, now)
  }
  function attrs(el: Element) {
    if (skip(el.tagName === 'TEXTAREA' ? el.parentElement : el)) return
    for (const a of ATTRS) {
      const now = el.getAttribute(a)
      if (now === null) continue
      const en = attrEnglish.get(el) || {}, mine = attrOurs.get(el) || {}
      if (mine[a] !== now) en[a] = now
      const out = say(en[a] || '')
      mine[a] = out
      attrEnglish.set(el, en); attrOurs.set(el, mine)
      if (out !== now) el.setAttribute(a, out)
    }
  }
  function all(root: Node) {
    if (root.nodeType === 3) { text(root); return }
    if (root.nodeType !== 1) return
    attrs(root as Element)
    const walk = doc.createTreeWalker(root, 5)              // elements and text
    for (let n = walk.nextNode(); n; n = walk.nextNode()) { if (n.nodeType === 3) text(n); else attrs(n as Element) }
  }

  load(words)
  const watch = new MutationObserver((changes) => {
    for (const c of changes) {
      if (c.type === 'characterData') text(c.target)
      else if (c.type === 'attributes') attrs(c.target as Element)
      else c.addedNodes.forEach(all)
    }
  })
  const start = () => { all(doc.body); watch.observe(doc.body, { subtree: true, childList: true, characterData: true, attributes: true, attributeFilter: ATTRS }) }
  if (doc.body) start(); else doc.addEventListener('DOMContentLoaded', start)
  return { use(next: Record<string, string>) { load(next); if (doc.body) all(doc.body) }, say: (s: string) => say(s) }
}
