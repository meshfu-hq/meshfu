// Collects the English text of every screen: cd web && node tools/svelte-strings.mjs > strings-page.json
// Output: a list of sentences. A place where a value is put in is written {0}, {1}...
import { parse } from 'svelte/compiler'
import { readFileSync, readdirSync } from 'node:fs'
import { join } from 'node:path'

const out = new Set()
const squash = (s) => s.replace(/\s+/g, ' ')
const wordy = (s) => /[A-Za-z]{2}/.test(s.replace(/\{\w+\}/g, ''))
// a value put in ({0} or a named one, {place}), or a number, counts as a word: "{0} hops", "From {place}" and "1 hop" are sentences too
const sentence = (s) => { const w = s.replace(/\{\w+\}|\d+/g, 'X'); return wordy(s) && (/[A-Za-z] [A-Za-z(]/.test(w) || /^[A-Z][a-z]{2,}[a-z…:.!?]*$/.test(s.trim())) }
// what a person reads even when short: a column's or a choice's label and title ({ label: 'SNR' }, { title: 'To' })
const LABELS = new Set(['label', 'title', 'placeholder', 'why', 'about'])
const add = (s) => { s = squash(s).trim(); if (s.length > 1 && s.length < 700 && wordy(s)) out.add(s) }
// what the page itself hands to t() (i18n.svelte.ts) is meant to be translated whatever its shape: "just now", "never";
// and a short word picked from a table and handed to t() (state.svelte.ts: say_(COMPASS[...]) for "N", "NW"...)
const said = (s) => { s = squash(s).trim(); if (s && s.length < 700 && /[A-Za-z]/.test(s) && !s.includes('\\')) out.add(s) }
const QUOTED = /'((?:[^'\\\n]|\\.)*)'|"((?:[^"\\\n]|\\.)*)"|`((?:[^`\\]|\\.)*)`/g
const unquote = (m) => { let i = 0; return (m[1] ?? m[2] ?? m[3]).replace(/\\(['"`])/g, '$1').replace(/\$\{[^}]*\}/g, () => '{' + i++ + '}') }
function calls(text) {
  // t('…') / say_('…'), and the ternary of two sentences: t(out ? 'a' : 'b'); a template's ${…} becomes {0}
  const q = String.raw`(?:'(?:[^'\\\n]|\\.)*'|"(?:[^"\\\n]|\\.)*"|\x60(?:[^\x60\\]|\\.)*\x60)`
  const call = new RegExp(String.raw`(?<![\w.$])(?:t|say_)\(\s*(?:[\w.!?]+\s*\?\s*)?(${q})(?:\s*:\s*(${q}))?\s*[,)]`, 'g')
  for (const m of text.matchAll(call)) for (const one of [m[1], m[2]]) if (one) for (const x of one.matchAll(QUOTED)) said(unquote(x))
  for (const m of text.matchAll(/(?<![\w.$])(?:t|say_)\(\s*([A-Z_][A-Z0-9_]*)\[/g)) {
    const table = new RegExp('const ' + m[1] + '\\s*(?::[^=]*)?=\\s*\\[([^\\]]*)\\]').exec(text)
    if (table) for (const q of table[1].matchAll(QUOTED)) said(unquote(q))
  }
}

function template(q) {            // `a ${x} b` -> "a {0} b"
  let s = ''
  q.quasis.forEach((part, i) => { s += part.value.cooked + (i < q.expressions.length ? '{' + i + '}' : '') })
  return s
}
function js(node) {               // every sentence-like string inside a piece of script
  if (!node || typeof node !== 'object') return
  if (Array.isArray(node)) { node.forEach(js); return }
  if (node.type === 'Property' && LABELS.has(node.key?.name ?? node.key?.value) && node.value?.type === 'Literal' && typeof node.value.value === 'string' && /[A-Za-z]{2}/.test(node.value.value)) add(node.value.value)
  if (node.type === 'Literal' && typeof node.value === 'string') { if (sentence(node.value)) add(node.value) }
  else if (node.type === 'TemplateLiteral') { const s = template(node); if (sentence(s)) add(s) }
  else if (node.type === 'BinaryExpression' && node.operator === '+') {      // 'Show ' + name + ' in the sidebar' -> "Show {0} in the sidebar"
    const parts = []
    const flat = (x) => { if (x.type === 'BinaryExpression' && x.operator === '+') { flat(x.left); flat(x.right) } else parts.push(x) }
    flat(node)
    if (parts.some((x) => x.type === 'Literal' && typeof x.value === 'string' && /[A-Za-z]{2}/.test(x.value))) {
      let s = '', n = 0
      for (const x of parts) s += x.type === 'Literal' && typeof x.value === 'string' ? x.value : x.type === 'TemplateLiteral' && !x.expressions.length ? x.quasis[0].value.cooked : '{' + n++ + '}'
      if (n && /[A-Za-z]{2,}/.test(s.replace(/\{\d+\}/g, '')) && s.length > 4) add(s)
    }
  }
  for (const k in node) if (k !== 'loc' && k !== 'leadingComments' && k !== 'trailingComments' && typeof node[k] === 'object') js(node[k])
}
function run(nodes) {             // text and values side by side become one piece of text on the page
  let s = '', n = 0, any = false
  const flush = () => { if (any) add(s); s = ''; n = 0; any = false }
  for (const x of nodes) {
    if (x.type === 'Text') { s += x.data; if (x.data.trim()) any = true }
    else if (x.type === 'ExpressionTag') { s += '{' + n++ + '}'; js(x.expression) }
    else { flush(); walk(x) }
  }
  flush()
}
function walk(node) {
  if (!node || typeof node !== 'object') return
  if (Array.isArray(node)) { node.forEach(walk); return }
  if (node.type === 'Fragment') { run(node.nodes); return }
  if (node.type === 'Attribute') {
    if (Array.isArray(node.value)) { if (node.value.some((v) => v.type === 'Text') && !/^(class|style|id|for|type|name|value|role|href|src|accept|autocomplete|inputmode|pattern|d|viewBox|fill|stroke|points|transform|rel|target|sandbox|referrerpolicy|lang|key|bind:.*|on.*)$/.test(node.name)) run(node.value); else node.value.forEach((v) => v.type === 'ExpressionTag' && js(v.expression)) }
    else if (node.value && node.value.type === 'ExpressionTag') js(node.value.expression)
    return
  }
  if (node.type === 'ExpressionTag') { js(node.expression); return }
  for (const k of ['expression', 'test', 'key', 'context']) if (node[k] && node[k].type && !['Fragment', 'Text'].includes(node[k].type) && k !== 'context') js(node[k])
  for (const k in node) if (!['loc', 'expression', 'test', 'key', 'context', 'parent'].includes(k) && typeof node[k] === 'object') walk(node[k])
}
// web/src by default; folders given on the command line instead (with src, the plugins repository: its plugins' page-src)
const roots = process.argv.length > 2 ? process.argv.slice(2) : ['src']
const skip = (name) => name === 'node_modules' || name === 'page' || name === 'tests' || name.startsWith('.')
function files(dir) { return readdirSync(dir, { withFileTypes: true }).flatMap((e) => (skip(e.name) ? [] : e.isDirectory() ? files(join(dir, e.name)) : [join(dir, e.name)])) }
for (const f of roots.flatMap(files).filter((f) => /\.(svelte|ts)$/.test(f))) {
  const text = readFileSync(f, 'utf8')
  calls(text)
  if (f.endsWith('.svelte')) {
    const ast = parse(text, { modern: true, filename: f })
    walk(ast.fragment)
    if (ast.instance) js(ast.instance.content)
    if (ast.module) js(ast.module.content)
  } else if (f.endsWith('.ts')) {
    for (const m of text.matchAll(QUOTED)) {
      const s = unquote(m)
      if (sentence(s) && !/^[a-z]/.test(s) && !s.includes('\\')) add(s)
    }
  }
}
console.log(JSON.stringify([...out].sort(), null, 1))
