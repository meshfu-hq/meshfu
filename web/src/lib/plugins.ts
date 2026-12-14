// The inside of a plugin's frame (a plugin of kind "frame": its screen is one HTML file): what is put in front of
// the plugin's own file. See docs/PLUGINS.md.
// The frame has no network and no way to the page around it; `meshfu` is its only door, and the page decides
// at that door what this plugin may have.

const SHIM = `(function () {
  var n = 0, wait = {}, subs = {};
  function call(what, args) {
    return new Promise(function (ok, no) { var id = ++n; wait[id] = [ok, no]; parent.postMessage({ meshfu: 1, id: id, what: what, args: args, t: '__MESHFU_TOKEN__' }, '*'); });
  }
  function paint(t) {
    var root = document.documentElement;
    for (var k in t.vars) root.style.setProperty(k, t.vars[k]);
    root.dataset.theme = t.name;
  }
  addEventListener('message', function (e) {
    if (e.source !== parent) return;
    var m = e.data || {};
    if (m.reply) { var w = wait[m.reply]; if (w) { delete wait[m.reply]; if (m.error) w[1](new Error(m.error)); else w[0](m.value); } }
    else if (m.event) {
      if (m.event === 'theme') paint(m.data);
      (subs[m.event] || []).forEach(function (f) { try { f(m.data); } catch (err) { console.error(err); } });
    }
  });
  // anything marked data-node="radio|id" opens that node's details when clicked or when Enter is pressed on it
  function nodeOf(e) { var el = e.target && e.target.closest && e.target.closest('[data-node]'); if (!el) return null; var p = el.getAttribute('data-node').split('|'); return p.length === 2 ? { radio: p[0], id: p[1] } : null; }
  document.addEventListener('click', function (e) { var n = nodeOf(e); if (n) { e.preventDefault(); e.stopPropagation(); call('open', { node: n }); } }, true);
  document.addEventListener('keydown', function (e) { if (e.key !== 'Enter') return; var n = nodeOf(e); if (n) { e.preventDefault(); call('open', { node: n }); } });
  (function () { var st = document.createElement('style'); st.textContent = '[data-node]{cursor:pointer;text-decoration:underline dotted;text-underline-offset:2px}[data-node]:hover,[data-node]:focus-visible{text-decoration-style:solid}'; (document.head || document.documentElement).appendChild(st); })();
  window.meshfu = {
    api: 2,
    lang: document.documentElement.lang || 'en-US',
    units: document.documentElement.dataset.units || 'imperial',
    hour12: document.documentElement.dataset.hour12 !== '0',
    // a moment (seconds since 1970) the way the person set it: the date always YYYY-MM-DD, the time 12 or 24 hour
    zone: document.documentElement.dataset.zone || '',
    clock: function (t, withDate) {
      var d = new Date(t * 1000), two = function (n) { return String(n).padStart(2, '0'); }, p = { y: d.getFullYear(), mo: d.getMonth() + 1, d: d.getDate(), h: d.getHours(), mi: d.getMinutes() }, n = new Date();
      var day = function (x) { return x.getFullYear() + '-' + two(x.getMonth() + 1) + '-' + two(x.getDate()); }, today = day(n);
      if (this.zone) { try {
        var read = function (x, z) { var o = {}; new Intl.DateTimeFormat('en-US', { timeZone: z, year: 'numeric', month: 'numeric', day: 'numeric', hour: 'numeric', minute: 'numeric', hourCycle: 'h23' }).formatToParts(x).forEach(function (q) { o[q.type] = +q.value; }); return { y: o.year, mo: o.month, d: o.day, h: o.hour % 24, mi: o.minute }; };
        p = read(d, this.zone); var q = read(n, this.zone); today = q.y + '-' + two(q.mo) + '-' + two(q.d);
      } catch (e) {} }
      var date = p.y + '-' + two(p.mo) + '-' + two(p.d);
      var time = this.hour12 ? (p.h % 12 || 12) + ':' + two(p.mi) + (p.h < 12 ? ' AM' : ' PM') : two(p.h) + two(p.mi) + 'h';
      return (withDate || date !== today ? date + ' ' : '') + time;
    },
    who: function () { return call('who'); },
    theme: function () { return call('theme'); },
    radios: function () { return call('radios'); },
    nodes: function () { return call('nodes'); },
    tracks: function (q) { return call('tracks', q); },
    here: function () { return call('here'); },
    messages: function (q) { return call('messages', q); },
    packets: function (q) { return call('packets', q); },
    send: function (m) { return call('send', m); },
    // save a file to the person's device (the frame cannot): download('log.csv', text, 'text/csv'); data types only, 5 MB at most
    download: function (name, text, type) { return call('download', [String(name), String(text), String(type || 'text/plain')]); },
    open: function (w) { return call('open', w); },
    // a node's name as a link to its details box, the same as everywhere else in MeshFu: nodeLink({radio, id, name})
    nodeLink: function (n, text) {
      var el = document.createElement('span');
      el.setAttribute('data-node', n.radio + '|' + n.id); el.setAttribute('role', 'link'); el.setAttribute('translate', 'no'); el.tabIndex = 0;
      el.title = 'Node details'; el.textContent = text || n.name || n.id;
      return el;
    },
    say: function (t) { return call('say', String(t)); },
    options: function () { return call('options'); },
    // a line on the top bar that stays while the person is elsewhere: status('timer', { label: 'Timer', until: endMs, ring: true }),
    // status('stopwatch', { label: 'Stopwatch', since: startMs }), status('note', { label: 'Trip', text: '3.2 mi' }), or null to remove it
    status: function (key, spec) { return call('status', [String(key), spec || null]); },
    places: {
      near: function (q) { return call('places.near', q); },
      at: function (q) { return call('places.at', q); },
      find: function (text, from) { return call('places.find', { text: String(text), from: from || null }); },
    },
    map: {
      show: function (geojson) { return call('map.show', geojson); },
      clear: function () { return call('map.show', null); },
    },
    on: function (kind, fn) { (subs[kind] = subs[kind] || []).push(fn); if (kind !== 'theme' && kind !== 'options') call('listen', kind).catch(function (err) { console.error(err); }); },
    store: {
      get: function (key, otherwise) { return call('store.get', key).then(function (v) { return v === undefined || v === null ? otherwise : v; }); },
      set: function (key, value) { return call('store.set', [key, value]); },
    },
    // two sums nearly every field app needs
    distance: function (a, b) {
      var R = 6371008.8, r = Math.PI / 180, dp = (b.lat - a.lat) * r, dl = (b.lon - a.lon) * r;
      var h = Math.sin(dp / 2) * Math.sin(dp / 2) + Math.cos(a.lat * r) * Math.cos(b.lat * r) * Math.sin(dl / 2) * Math.sin(dl / 2);
      return 2 * R * Math.asin(Math.min(1, Math.sqrt(h)));
    },
    bearing: function (a, b) {
      var r = Math.PI / 180, y = Math.sin((b.lon - a.lon) * r) * Math.cos(b.lat * r);
      var x = Math.cos(a.lat * r) * Math.sin(b.lat * r) - Math.sin(a.lat * r) * Math.cos(b.lat * r) * Math.cos((b.lon - a.lon) * r);
      return (Math.atan2(y, x) / r + 360) % 360;
    },
  };
})();`

const BASE = `html, body { height: 100%; margin: 0; }
body { background: var(--bg); color: var(--ink); font: 15px/1.4 system-ui, -apple-system, "Segoe UI", Roboto, sans-serif; padding: 1em; box-sizing: border-box; }
* { box-sizing: border-box; }
button, input, select { font: inherit; color: inherit; border: 1px solid var(--line); background: var(--panel); border-radius: 6px; padding: 0.4em 0.8em; }
button { cursor: pointer; } button.primary { background: var(--accent); border-color: var(--accent); color: #fff; }
table { border-collapse: collapse; width: 100%; } th { text-align: left; color: var(--soft); font-weight: normal; } th, td { padding: 0.3em 0.8em 0.3em 0; border-bottom: 1px solid var(--line); }
h1, h2, h3 { margin: 0 0 0.5em; font-weight: 600; } h2 { font-size: 1.15em; }
.card { background: var(--panel); border: 1px solid var(--line); border-radius: 8px; padding: 1em; }
.soft { color: var(--soft); } .bad { color: var(--bad); } .ok { color: var(--ok); } .small { font-size: 0.85em; }
.row { display: flex; gap: 0.6em; align-items: center; flex-wrap: wrap; } .grow { flex: 1; min-width: 0; }
.big { font-size: 2.4em; font-weight: 600; font-variant-numeric: tabular-nums; }`

// nothing leaves the frame: no requests of any kind, only what is written in the file itself
const CSP = "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data: blob:; media-src data: blob:; font-src data:"
import { translator } from './translate-dom'

// token: a random word the pane gave this frame; it answers only messages that carry it (a page the frame navigates to
// is not the document MeshFu made)
export function frameDoc(code: string, vars: Record<string, string>, theme: string, lang = 'en-US', units = 'imperial', hour12 = true, tz = '', words: Record<string, string> = {}, token = ''): string {
  // a plugin is written in English too: its frame gets its own copy of the page's translator and the language file
  const speak = Object.keys(words).length ? `<script>(${translator.toString()})(document, ${JSON.stringify(words).replace(/</g, '\\u003c')})</` + 'script>' : ''
  const root = Object.entries(vars).map(([k, v]) => `${k}: ${v};`).join(' ')
  return `<!doctype html><html lang="${lang.replace(/[^A-Za-z-]/g, '')}" data-units="${units === 'metric' ? 'metric' : 'imperial'}" data-hour12="${hour12 ? '1' : '0'}" data-zone="${tz.replace(/[^A-Za-z0-9_\/+-]/g, '')}" data-theme="${theme}"><head><meta charset="utf-8"><meta http-equiv="Content-Security-Policy" content="${CSP}">` +
    `<style>:root { ${root} } ${BASE}</style><script>${SHIM.replace('__MESHFU_TOKEN__', token.replace(/[^A-Za-z0-9]/g, ''))}</` + `script>${speak}</head><body>\n${code}\n</body></html>`
}

/** What a plugin's frame, or a built-in feature, may do, in words for a person (FRAME_MAY in plugin_host/web.py, BUILT in services/plugins.py). */
export const MAY: Record<string, string> = {
  nodes: 'read the node list and positions', location: 'read this server\'s location', messages: 'read messages', packets: 'read the packet log',
  send: 'send messages', places: 'look up place names stored on this server', map: 'draw its own shapes on the map',
  maps: 'plan routes, print maps and export map areas', internet: 'fetch data from the internet through this server',
}
