// MeshFu Pocket web flasher. Runs in the browser; talks to the reader's ROM bootloader with esptool-js
// over Web Serial. Nothing is written until the reader has been identified as the chosen model (or the
// person has typed the model name after being told what could not be checked).
import { ESPLoader, Transport } from "./vendor/esptool.js";
import { md5 } from "./md5.js";

const $ = (id) => document.getElementById(id);
const PT_OFFSET = 0x8000, PT_SIZE = 0xc00, OTADATA = 0xe000, OTADATA_SIZE = 0x2000, APP0 = 0x10000;
const ESPRESSIF_VID = 0x303a;
const SCAN = 0x20000;                                 // how much of each installed program is read to find its build

let devices = {}, builds = {}, model = null, port = null, state = null, busy = false;

function log(text, kind = "") {
  const line = `[${new Date().toLocaleTimeString()}] ${text}\n`;
  const pre = $("log");
  pre.textContent += kind === "err" ? "ERROR " + line : line;
  pre.scrollTop = pre.scrollHeight;
}

const terminal = { clean() {}, writeLine(t) { if (t.trim()) log(t.trim()); }, write() {} };

async function sha256(bytes) {
  const d = await crypto.subtle.digest("SHA-256", bytes);
  return [...new Uint8Array(d)].map((b) => b.toString(16).padStart(2, "0")).join("");
}

function cstr(bytes) {
  const end = bytes.indexOf(0);
  return new TextDecoder().decode(end < 0 ? bytes : bytes.subarray(0, end));
}

// ---- the partition table and the app headers say what the reader runs now ----------------------
function parsePartitions(pt) {
  const parts = [];
  for (let i = 0; i + 32 <= pt.length; i += 32) {
    if (pt[i] !== 0xaa || pt[i + 1] !== 0x50) break;
    const v = new DataView(pt.buffer, pt.byteOffset + i, 32);
    parts.push({ type: pt[i + 2], subtype: pt[i + 3], offset: v.getUint32(4, true), size: v.getUint32(8, true),
      label: cstr(pt.subarray(i + 12, i + 28)) });
  }
  return { parts, entriesBytes: pt.subarray(0, parts.length * 32) };
}

function parseAppHeader(b) {
  // image header (24 bytes) + first segment header (8), then esp_app_desc_t
  if (b[0] !== 0xe9) return null;
  const d = b.subarray(0x20);
  const v = new DataView(d.buffer, d.byteOffset, d.length);
  if (v.getUint32(0, true) !== 0xabcd5432) return null;
  return { chipId: new DataView(b.buffer, b.byteOffset).getUint16(12, true), version: cstr(d.subarray(16, 48)),
    project: cstr(d.subarray(48, 80)), date: cstr(d.subarray(96, 112)), time: cstr(d.subarray(80, 96)) };
}

async function readInstalled(loader) {
  const pt = await loader.readFlash(PT_OFFSET, PT_SIZE);
  const { parts, entriesBytes } = parsePartitions(pt);
  const tableHash = entriesBytes.length ? await sha256(entriesBytes) : "";
  const apps = [];
  for (const p of parts.filter((p) => p.type === 0)) {
    const head = parseAppHeader(await loader.readFlash(p.offset, 0x120));
    if (!head) continue;
    // CrossPoint and MeshFu Pocket builds keep their version near the start of the program, with the model they
    // were built for as a suffix ("2.0.0-x4pro"); the ESP32-C3 build for the X3 and X4 has no suffix
    const start = new TextDecoder("latin1").decode(await loader.readFlash(p.offset, Math.min(SCAN, p.size)));
    const crosspoint = /CrossPoint/.test(start);
    const m = start.match(/\b\d+\.\d+\.\d+-(x4pro|x4c|metalio_eink4|papermono|eego_a4|picco|sticky|slim)\b/);
    apps.push({ label: p.label, offset: p.offset, size: p.size, ...head, crosspoint, buildTag: m ? "-" + m[1] : "" });
  }
  return { parts, tableHash, apps };
}

// A CrossPoint or MeshFu Pocket build names its model in its version, e.g. "2.0.0-x4pro".
function tagsIn(apps) {
  return [...new Set(apps.map((a) => a.buildTag).filter(Boolean))];
}

function judge(dev, info, installed) {
  // returns { verdict: "ok" | "bad" | "unsure", why, facts }
  const facts = [["Chip", info.chip], ["Flash", info.flash], ["Partition table", installed.tableHash ? installed.tableHash.slice(0, 16) + "…" : "none"]];
  for (const a of installed.apps) facts.push([`Program in ${a.label}`, a.crosspoint ? `CrossPoint or MeshFu Pocket${a.buildTag ? " (" + a.buildTag.slice(1) + " build)" : ""}` : `${a.project || "?"} ${a.version || ""} (${a.date})`]);
  if (!installed.apps.length) facts.push(["Program", "none found"]);
  if (!info.chip.startsWith(dev.chip)) {
    return { verdict: "bad", facts, why: `This reader has an ${info.chip} chip; the ${dev.name} has an ${dev.chip}. ` +
      `This firmware would not run on it. Nothing was written.` };
  }
  if (info.flash !== `${dev.flashMB}MB`) {
    return { verdict: "bad", facts, why: `This reader has ${info.flash} of flash; the ${dev.name} has ${dev.flashMB}MB. Nothing was written.` };
  }
  const tags = tagsIn(installed.apps);
  const foreign = tags.filter((t) => !dev.buildTags.includes(t));
  if (foreign.length) {
    const other = Object.values(devices).find((d) => d.buildTags.some((t) => foreign.includes(t)));
    return { verdict: "bad", facts, why: `The firmware on this reader was built for ${other ? other.name : "another model"} ` +
      `(${foreign.join(", ")}), not the ${dev.name}. Nothing was written.` };
  }
  if (tags.some((t) => dev.buildTags.includes(t))) {
    return { verdict: "ok", facts, why: `Identified: it runs a build for the ${dev.name}.` };
  }
  if (dev.untaggedCrossPoint && installed.apps.some((a) => a.crosspoint && !a.buildTag)) {
    return { verdict: "ok", facts, why: `Identified: it runs the CrossPoint build for ${dev.untaggedCrossPoint}, which this firmware replaces.` };
  }
  if (dev.stockPartitionTables.includes(installed.tableHash)) {
    return { verdict: "ok", facts, why: `Identified: its flash layout is the ${dev.name}'s stock firmware layout.` };
  }
  return { verdict: "unsure", facts, why: `The chip and flash fit the ${dev.name}, but what is on the reader now does not ` +
    `name a model (it may be blank, damaged, or firmware this page does not know). Check the model printed on the reader.` };
}

// ---- one connection per job -----------------------------------------------------------------
async function withLoader(baud, work) {
  if (!port) {
    port = await navigator.serial.requestPort({ filters: [{ usbVendorId: ESPRESSIF_VID }] });
  }
  const transport = new Transport(port, false);
  try {
    const loader = new ESPLoader({ transport, baudrate: baud, romBaudrate: 115200, terminal });
    await loader.main();
    const result = await work(loader);
    await loader.after("hard_reset");
    return result;
  } finally {
    await transport.disconnect().catch(() => {});
  }
}

async function guarded(button, job) {
  if (busy) return;
  busy = true;
  refresh();
  try {
    await job();
  } catch (e) {
    log(e && e.message ? e.message : String(e), "err");
    if (/No port selected|cancel/i.test(String(e))) port = null;
  } finally {
    busy = false;
    $("progress").hidden = true;
    refresh();
  }
}

async function connectAndCheck() {
  state = null;
  $("confirm").hidden = true;
  $("confirm-input").value = "";
  const dev = devices[model];
  log(`checking the reader for the ${dev.name}`);
  const result = await withLoader(115200, async (loader) => {
    const info = { chip: loader.chip.CHIP_NAME, flash: (await loader.detectFlashSize()) || "unknown" };
    const installed = await readInstalled(loader);
    return { info, installed };
  });
  state = { model, ...result, ...judge(dev, result.info, result.installed) };
  const box = $("check");
  box.hidden = false;
  box.className = "check " + state.verdict;
  box.innerHTML = "";
  const p = document.createElement("p");
  p.textContent = (state.verdict === "ok" ? "✔ " : state.verdict === "bad" ? "✖ " : "? ") + state.why;
  box.append(p);
  const dl = document.createElement("dl");
  for (const [k, v] of state.facts) {
    const dt = document.createElement("dt"); dt.textContent = k;
    const dd = document.createElement("dd"); dd.textContent = v;
    dl.append(dt, dd);
  }
  box.append(dl);
  if (state.verdict === "unsure") {
    $("confirm").hidden = false;
    $("confirm-why").textContent = state.why;
    $("confirm-word").textContent = dev.confirmWord;
  }
  log(state.why);
}

function identified() {
  if (!state || state.model !== model) return false;
  if (state.verdict === "ok") return true;
  return state.verdict === "unsure" && $("confirm-input").value.trim().toLowerCase() === devices[model].confirmWord.toLowerCase();
}

// Update keeps settings, so it is only offered when the reader already has the layout this build uses.
function sameLayout() {
  const b = builds[model];
  return identified() && b && state.installed.tableHash === b.partitionTable;
}

async function fetchChecked(url, want) {
  const r = await fetch(url, { cache: "no-store" });
  if (!r.ok) throw new Error(`${url}: the server answered ${r.status}`);
  const bytes = new Uint8Array(await r.arrayBuffer());
  const got = await sha256(bytes);
  if (got !== want) throw new Error(`${url}: the download is not the published file (checksum differs); nothing was written`);
  return bytes;
}

async function write(kind) {
  const b = builds[model], dev = devices[model];
  const files = [];
  if (kind === "install") {
    if (!confirm(`Erase this ${dev.name} completely and install MeshFu Pocket ${b.version}?\n\nEverything in the reader's ` +
      `flash is replaced (stock firmware, settings, pairings). The SD card is not touched.`)) return;
    files.push({ data: await fetchChecked(b.factory.file, b.factory.sha256), address: 0 });
  } else {
    if (!sameLayout()) throw new Error("update is only for a reader that already runs this layout; use Install");
    const app = b.app.file ? await fetchChecked(b.app.file, b.app.sha256) : (await fetchChecked(b.factory.file, b.factory.sha256)).slice(APP0, APP0 + b.app.size);
    if (!b.app.file && (await sha256(app)) !== b.app.sha256) throw new Error("the program inside the full image is not the published one; nothing was written");
    files.push({ data: app, address: APP0 });
    // blank boot data: the reader starts the program just written, not an older copy in the other slot
    files.push({ data: new Uint8Array(OTADATA_SIZE).fill(0xff), address: OTADATA });
  }
  log(`writing ${kind === "install" ? "the full image" : "the program"} (${files.reduce((s, f) => s + f.data.length, 0)} bytes)`);
  const bar = $("progress");
  bar.hidden = false;
  bar.value = 0;
  await withLoader(460800, async (loader) => {
    // the same checks again on this connection: the cable may have been moved to another reader
    const info = { chip: loader.chip.CHIP_NAME, flash: (await loader.detectFlashSize()) || "unknown" };
    const again = judge(dev, info, await readInstalled(loader));
    if (again.verdict === "bad") throw new Error(again.why);
    if (again.verdict === "unsure" && !identified()) throw new Error("the reader could not be identified again; check it first");
    await loader.writeFlash({
      fileArray: files, flashMode: "keep", flashFreq: "keep", flashSize: "keep", eraseAll: kind === "install", compress: true,
      reportProgress(i, written, total) { bar.value = (100 * (i + written / Math.max(total, 1))) / files.length; },
      calculateMD5Hash: (image) => md5(image),
    });
  });
  log(`done: MeshFu Pocket ${b.version} written and verified; the reader restarts`);
  state = null;
  $("check").hidden = true;
}

async function backup() {
  const dev = devices[model];
  const size = dev.flashMB * 1024 * 1024, piece = 0x40000;
  const out = new Uint8Array(size);
  const bar = $("progress");
  bar.hidden = false;
  bar.value = 0;
  await withLoader(921600, async (loader) => {
    if (!loader.chip.CHIP_NAME.startsWith(dev.chip)) throw new Error(`this is not an ${dev.chip}; check the reader first`);
    for (let at = 0; at < size; at += piece) {
      let ok = false;
      for (let attempt = 0; attempt < 3 && !ok; attempt++) {
        const data = await loader.readFlash(at, piece);
        if (data.length === piece && md5(data) === (await loader.flashMd5sum(at, piece))) { out.set(data, at); ok = true; }
        else log(`piece at 0x${at.toString(16)} did not match the reader, reading it again`);
      }
      if (!ok) throw new Error(`piece at 0x${at.toString(16)} could not be read reliably; no backup saved`);
      bar.value = (100 * (at + piece)) / size;
    }
  });
  const name = `${model}-backup-${new Date().toISOString().slice(0, 10)}.bin`;
  const a = document.createElement("a");
  a.href = URL.createObjectURL(new Blob([out], { type: "application/octet-stream" }));
  a.download = name;
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 60000);
  log(`backup saved as ${name} (${size} bytes, every piece checked against the reader)`);
}

function refresh() {
  const b = model && builds[model];
  $("connect").disabled = busy || !model;
  $("backup").disabled = busy || !state || state.model !== model || state.verdict === "bad";
  $("install").disabled = busy || !b || !identified();
  $("update").disabled = busy || !b || !sameLayout();
  $("build-line").textContent = !model ? "Choose a reader first." : b
    ? `MeshFu Pocket ${b.version} for the ${devices[model].name}.`
    : `No MeshFu Pocket build for the ${devices[model].name} is published on this site yet.`;
}

async function start() {
  const why = !window.isSecureContext ? "This page was not opened over https." : !("serial" in navigator) ? "This browser has no Web Serial." : "";
  if (why) {
    $("unsupported").hidden = false;
    $("unsupported-why").textContent = why;
  }
  devices = await (await fetch("devices.json", { cache: "no-store" })).json();
  delete devices._about;
  try {
    builds = (await (await fetch("builds.json", { cache: "no-store" })).json()).builds || {};
  } catch {
    builds = {};
  }
  const box = $("models");
  for (const [id, d] of Object.entries(devices)) {
    const label = document.createElement("label");
    label.innerHTML = `<input type="radio" name="model" value="${id}"> <b></b><span class="small"></span>`;
    label.querySelector("b").textContent = d.name;
    label.querySelector("span").textContent = `${d.chip}, ${d.flashMB} MB` + (builds[id] ? ` · ${builds[id].version}` : " · no build yet");
    box.append(label);
  }
  box.addEventListener("change", (e) => { model = e.target.value; state = null; $("check").hidden = true; $("confirm").hidden = true; refresh(); });
  $("confirm-input").addEventListener("input", refresh);
  $("connect").addEventListener("click", () => guarded("connect", connectAndCheck));
  $("backup").addEventListener("click", () => guarded("backup", backup));
  $("install").addEventListener("click", () => guarded("install", () => write("install")));
  $("update").addEventListener("click", () => guarded("update", () => write("update")));
  if (navigator.serial) navigator.serial.addEventListener("disconnect", (e) => { if (e.target === port) { port = null; state = null; log("the reader was unplugged"); refresh(); } });
  refresh();
}

start();
