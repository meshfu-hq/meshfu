import{c3 as L,n as Z,p as R,a as B,A as E,m as t,t as i,d as l,e as K,r as M,j as c,s as G,i as J,v as z,g as Q,x as D,af as V,T as W,aq as X,h as y,w as $,as as T,D as ee,N as q,G as A,H as O,Q as te,az as ae}from"./index-BCT8iwEK.js";const ne=`(function () {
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
})();`,re=`html, body { height: 100%; margin: 0; }
body { background: var(--bg); color: var(--ink); font: 15px/1.4 system-ui, -apple-system, "Segoe UI", Roboto, sans-serif; padding: 1em; box-sizing: border-box; }
* { box-sizing: border-box; }
button, input, select { font: inherit; color: inherit; border: 1px solid var(--line); background: var(--panel); border-radius: 6px; padding: 0.4em 0.8em; }
button { cursor: pointer; } button.primary { background: var(--accent); border-color: var(--accent); color: #fff; }
table { border-collapse: collapse; width: 100%; } th { text-align: left; color: var(--soft); font-weight: normal; } th, td { padding: 0.3em 0.8em 0.3em 0; border-bottom: 1px solid var(--line); }
h1, h2, h3 { margin: 0 0 0.5em; font-weight: 600; } h2 { font-size: 1.15em; }
.card { background: var(--panel); border: 1px solid var(--line); border-radius: 8px; padding: 1em; }
.soft { color: var(--soft); } .bad { color: var(--bad); } .ok { color: var(--ok); } .small { font-size: 0.85em; }
.row { display: flex; gap: 0.6em; align-items: center; flex-wrap: wrap; } .grow { flex: 1; min-width: 0; }
.big { font-size: 2.4em; font-weight: 600; font-variant-numeric: tabular-nums; }`,oe="default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data: blob:; media-src data: blob:; font-src data:";function he(b,o,p,d="en-US",w="imperial",u=!0,m="",h={},s=""){const a=Object.keys(h).length?`<script>(${L.toString()})(document, ${JSON.stringify(h).replace(/</g,"\\u003c")})<\/script>`:"",f=Object.entries(o).map(([v,k])=>`${v}: ${k};`).join(" ");return`<!doctype html><html lang="${d.replace(/[^A-Za-z-]/g,"")}" data-units="${w==="metric"?"metric":"imperial"}" data-hour12="${u?"1":"0"}" data-zone="${m.replace(/[^A-Za-z0-9_\/+-]/g,"")}" data-theme="${p}"><head><meta charset="utf-8"><meta http-equiv="Content-Security-Policy" content="${oe}"><style>:root { ${f} } ${re}</style><script>${ne.replace("__MESHFU_TOKEN__",s.replace(/[^A-Za-z0-9]/g,""))}<\/script>${a}</head><body>
${b}
</body></html>`}const fe={nodes:"read the node list and positions",location:"read this server's location",messages:"read messages",packets:"read the packet log",send:"send messages",places:"look up place names stored on this server",map:"draw its own shapes on the map",maps:"plan routes, print maps and export map areas",internet:"fetch data from the internet through this server"};var se=c("<option> </option>"),ie=c('<select class="svelte-1iofspe"></select>'),le=c('<input type="checkbox" class="svelte-1iofspe"/>'),ce=c('<input type="number" class="svelte-1iofspe"/>'),de=c('<input class="svelte-1iofspe"/>'),ue=c('<label class="opt svelte-1iofspe"><span> </span> <!></label>'),pe=c("<div></div>");function ve(b,o){R(o,!0);let p=B(o,"quick",3,!1);const d=M(()=>q.me.role==="admin"),w=M(()=>(o.plugin.options||[]).filter(s=>!p()||s.quick));async function u(s,a){await A(()=>O(`/api/plugins/v2/${o.plugin.id}/options`,"PUT",{[s]:a}))&&(p()||te("Saved."),q.plugins=await A(()=>O("/api/plugins"))||q.plugins)}var m=pe();let h;E(m,21,()=>t(w),s=>s.key,(s,a)=>{var f=ue(),v=Q(f),k=D(v,!0),P=G(v,2);{var j=n=>{var e=ie();E(e,21,()=>t(a).choices,V,(x,C)=>{var S=M(()=>ae(t(C),2));let I=()=>t(S)[0],N=()=>t(S)[1];var g=se(),H=D(g,!0),_={};i(()=>{z(H,N()),_!==(_=I())&&(g.value=(g.__value=_)??"")}),l(x,g)});var r;W(e),i(()=>{e.disabled=!t(d),r!==(r=o.plugin.values[t(a).key])&&(e.value=(e.__value=r)??"",X(e,r))}),y("change",e,x=>u(t(a).key,x.currentTarget.value)),l(n,e)},F=n=>{var e=le();i(()=>{$(e,!!o.plugin.values[t(a).key]),e.disabled=!t(d)}),y("change",e,r=>u(t(a).key,r.currentTarget.checked)),l(n,e)},U=n=>{var e=ce();i(()=>{T(e,o.plugin.values[t(a).key]),e.disabled=!t(d)}),y("change",e,r=>u(t(a).key,Number(r.currentTarget.value))),l(n,e)},Y=n=>{var e=de();i(r=>{T(e,r),e.disabled=!t(d)},[()=>t(a).type==="list"?(o.plugin.values[t(a).key]||[]).join(" "):o.plugin.values[t(a).key]]),y("change",e,r=>u(t(a).key,r.currentTarget.value)),l(n,e)};J(P,n=>{t(a).type==="select"?n(j):t(a).type==="bool"?n(F,1):t(a).type==="number"?n(U,2):n(Y,-1)})}i(()=>z(k,t(a).label)),l(s,f)}),i(()=>h=ee(m,1,"opts svelte-1iofspe",null,h,{quick:p()})),l(b,m),K()}Z(["change"]);export{fe as M,ve as O,he as f};
