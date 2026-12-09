// Reads the page markup that Reticulum page nodes serve ("micron") into plain parts the page can draw safely.
// Only what matters for reading is kept: headings, dividers, bold, italic, underline, colors and links.
export type Part = { text: string; bold?: boolean; italic?: boolean; under?: boolean; color?: string; link?: string
  fields?: string                                          // what a link sends along: field names and name=value variables, "|"-separated
  input?: { name: string; value: string; width: number; masked: boolean } }
export type Line = { kind: 'text' | 'heading' | 'rule'; level?: number; align?: string; parts: Part[] }

const hex3 = (c: string) => (/^[0-9a-fA-F]{3}$/.test(c) ? '#' + c : undefined)

export function micron(source: string): Line[] {
  const out: Line[] = []
  let literal = false, bold = false, italic = false, under = false, color: string | undefined, align = ''
  for (const raw of source.replace(/\r/g, '').split('\n').slice(0, 4000)) {
    if (raw === '`=') { literal = !literal; continue }
    if (literal) { out.push({ kind: 'text', parts: [{ text: raw }] }); continue }
    if (raw.startsWith('#')) continue                       // a comment
    let line = raw, kind: Line['kind'] = 'text', level = 0
    if (line.startsWith('-') && line.length <= 2) { out.push({ kind: 'rule', parts: [] }); continue }
    if (line.startsWith('>')) { while (line.startsWith('>')) { level++; line = line.slice(1) } kind = line.trim() ? 'heading' : 'text' }
    const parts: Part[] = []
    let text = ''
    const flush = (link?: string, fields?: string) => { if (text || link) parts.push({ text, bold, italic, under, color, link, ...(fields ? { fields } : {}) }); text = '' }
    for (let i = 0; i < line.length; i++) {
      const ch = line[i]
      if (ch === '\\' && i + 1 < line.length) { text += line[++i]; continue }
      if (ch !== '`') { text += ch; continue }
      const next = line[i + 1]
      if (next === undefined) break
      if (next === '!') { flush(); bold = !bold; i++ }
      else if (next === '*') { flush(); italic = !italic; i++ }
      else if (next === '_') { flush(); under = !under; i++ }
      else if (next === 'F') { flush(); color = hex3(line.slice(i + 2, i + 5)); i += 4 }
      else if (next === 'f') { flush(); color = undefined; i++ }
      else if (next === 'B') { i += 4 }                    // background colors are not drawn
      else if (next === 'b') { i++ }
      else if (next === 'c' || next === 'l' || next === 'r') { align = next === 'c' ? 'center' : next === 'r' ? 'right' : ''; i++ }
      else if (next === 'a') { align = ''; i++ }
      else if (next === '`') { flush(); bold = italic = under = false; color = undefined; i++ }
      else if (next === '[') {
        const end = line.indexOf(']', i)
        if (end < 0) { text += line.slice(i + 2); break }
        const body = line.slice(i + 2, end), cut = body.indexOf('`')
        const rest = (cut < 0 ? body : body.slice(cut + 1)).split('`'), label = cut < 0 ? body : body.slice(0, cut), target = rest[0]
        flush(); text = label || target; flush(target, rest.slice(1).join('`')); i = end
      } else if (next === '<') {                           // an input field: `<[!][width|]name`default>; check boxes and choices are left out
        const end = line.indexOf('>', i)
        const inner = end < 0 ? '' : line.slice(i + 2, end), cut = inner.indexOf('`')
        const spec = cut < 0 ? inner : inner.slice(0, cut), value = cut < 0 ? '' : inner.slice(cut + 1)
        const masked = spec.startsWith('!'), bits = spec.replace(/^!/, '').split('|'), name = bits[bits.length - 1]
        if (/^[A-Za-z0-9_]{1,40}$/.test(name) && !/^[?^]/.test(spec)) {
          flush(); parts.push({ text: '', input: { name, value, width: Math.min(Math.max(Number(bits.length > 1 ? bits[0] : 24) || 24, 4), 60), masked } })
        }
        i = end < 0 ? line.length : end
      }
      else i++
    }
    flush()
    out.push({ kind, level, align, parts })
  }
  return out
}

/** Where a link on a page leads: the node (its own when none is named) and the path. Anything else is not followed. */
// What a link sends with it, as Nomad Network does: "name" sends the field of that name as field_name, "*" every
// field, and "k=v" the variable var_k.
export function linkFields(spec: string | undefined, values: Record<string, string>): Record<string, string> {
  const out: Record<string, string> = {}
  for (const item of (spec || '').split('|').map((x) => x.trim()).filter(Boolean)) {
    const eq = item.indexOf('=')
    if (eq > 0) out['var_' + item.slice(0, eq)] = item.slice(eq + 1)
    else if (item === '*') for (const [k, v] of Object.entries(values)) out['field_' + k] = v
    else if (item in values) out['field_' + item] = values[item]
  }
  return out
}

export function linkTarget(link: string, node: string): { node: string; path: string } | null {
  const m = /^([0-9a-fA-F]{32})?:?(\/(?:page|file)\/[A-Za-z0-9_.\/ -]{1,200})$/.exec(link.trim())
  return m && !m[2].includes('..') ? { node: (m[1] || node).toLowerCase(), path: m[2] } : null
}
