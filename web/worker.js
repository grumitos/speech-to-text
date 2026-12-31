// mrfakename/tinyasr · GPL-3.0 · Adaptación local, 2026-12-30. Ver NOTICE.md
importScripts("config.js", "models.js");

const SR = 16000;
const LIVE_BEAM = 1, FILE_BEAM = 4;
let x = null, MEM;
let vad, para, lid = 0;
const packs = {};
const using = new Map();
const KEEP = 2;
let job = 0;

const post = (type, data = {}) => postMessage({ type, job, ...data });
const mem = () => new Uint8Array(MEM.buffer);

function str(p) {
  if (!p) return null;
  const m = mem(); let e = p; while (m[e]) e++;
  return new TextDecoder().decode(m.slice(p, e));
}
function put(b) { const p = x.tinyasr_alloc(b.length); mem().set(b, p); return [p, b.length]; }
const cstr = (s) => put(new TextEncoder().encode(s + "\0"));
const free = ([p, n]) => x.tinyasr_dealloc(p, n);
function withPcm(a, f) {
  const p = x.tinyasr_alloc(a.length * 4);
  new Float32Array(MEM.buffer, p, a.length).set(a);
  try { return f(p); } finally { x.tinyasr_dealloc(p, a.length * 4); }
}
function checked(f, what) {
  const err = x.tinyasr_alloc(512); mem()[err] = 0;
  const p = f(err, 512), e = str(err);
  x.tinyasr_dealloc(err, 512);
  if (!p) throw new Error(e || what);
  return p;
}

async function loadBytes(name) {
  const response = await fetch("models/" + name);
  if (!response.ok) {
    console.error("Error de lectura", name, response.status);
    throw new Error("No se pudo cargar un archivo del motor local. Comprueba la instalación.");
  }
  return new Uint8Array(await response.arrayBuffer());
}

function loadPack(pack) {
  const old = packs[pack];
  if (old) { delete packs[pack]; return packs[pack] = old; }
  return packs[pack] = (async () => {
    post("stage", { stage: "load" });
    const buf = await loadBytes(pack + ".tzf.gz");
    const a = put(buf), v = put(vad);
    try {
      const m = checked((e, n) => x.tinyasr_load(a[0], a[1], v[0], v[1], e, n), "No se pudo cargar " + pack);
      const p = put(para);
      try { checked((e, n) => x.tinyasr_set_para(m, p[0], p[1], e, n), "No se pudo cargar el modelo de párrafos"); } finally { free(p); }
      return m;
    } finally { free(a); free(v); }
  })().catch((err) => { delete packs[pack]; throw err; });
}

const hold = (m) => { using.set(m, (using.get(m) || 0) + 1); return m; };
const release = (m) => { const n = using.get(m) - 1; if (n) using.set(m, n); else using.delete(m); };
async function trim() {
  for (const k of Object.keys(packs).slice(0, -KEEP)) {
    const p = packs[k], m = await p.catch(() => 0);
    if (m && packs[k] === p && !using.has(m)) { delete packs[k]; x.tinyasr_free(m); }
  }
}

async function init() {
  const [wasm, v, p, l] = await Promise.all([
    loadBytes("tinyasr.wasm"), loadBytes("silero_vad.onnx.gz"),
    loadBytes("tinypar.tpar.gz"), loadBytes("tinylid.bin.gz")
  ]);
  x = new WebAssembly.Instance(new WebAssembly.Module(wasm), {
    env: { now: () => performance.now() / 1000 }
  }).exports;
  MEM = x.memory;
  vad = v; para = p;
  const b = put(l), vb = put(vad);
  lid = x.tinylid_load(b[0], b[1]);
  if (!lid) throw new Error("No se pudo cargar el detector de idiomas");
  if (x.tinylid_set_vad(lid, vb[0], vb[1]) !== 0) throw new Error("No se pudo cargar el detector de voz");
  free(b); free(vb);
}

const speechSeconds = (a) => withPcm(a, (p) => {
  const o = x.tinyasr_alloc(a.length * 4);
  try { return Number(x.tinylid_speech(lid, p, a.length, o)) / SR; } finally { x.tinyasr_dealloc(o, a.length * 4); }
});
function detect(a) {
  const c = cstr(DETECTABLE.join(",")), out = x.tinyasr_alloc(48);
  try {
    const rc = withPcm(a, (p) => x.tinylid_detect(lid, p, a.length, c[0], out, 32, out + 32));
    return rc === 1 ? { lang: str(out), p: new Float32Array(MEM.buffer, out + 32, 1)[0] } : null;
  } finally { free(c); x.tinyasr_dealloc(out, 48); }
}

const tick = () => new Promise((r) => setTimeout(r, 0));
async function transcribe(id, pcm, lang, fallback = false, elapsed = 0) {
  const auto = lang === "auto";
  let found = null;
  let hasText = false;
  if (lang === "auto") {
    post("stage", { stage: "detect" });
    await tick();
    found = detect(pcm.subarray(0, 60 * SR));
    for (let off = 60 * SR; !found && off < pcm.length; off += 60 * SR) {
      await tick(); if (id !== job) return;
      found = detect(pcm.subarray(off, off + 60 * SR));
    }
    if (id !== job) return;
    fallback = !found;
    lang = found?.lang || "es";
  }
  post("language", { lang, p: found?.p });
  if (id !== job) return;
  const m = await loadPack(LANGS[lang].pack);
  if (id !== job) return;
  hold(m);
  post("stage", { stage: "transcribe" });
  const l = cstr(lang);
  let f;
  let ms = elapsed;
  try {
    try { f = checked((e, n) => x.tinyasr_file_new(m, l[0], FILE_BEAM, e, n), "No se pudo iniciar la transcripción"); } finally { free(l); }
    const drain = () => {
      const words = [];
      for (let r; (r = x.tinyasr_file_next(f));) words.push(...JSON.parse(str(r)));
      if (words.some(w => w.text.trim())) hasText = true;
      if (words.length) post("words", { words });
    };
    const STEP = 5 * SR;
    for (let off = 0; off < pcm.length; off += STEP) {
      const t = performance.now(), c = pcm.subarray(off, off + STEP);
      withPcm(c, (p) => x.tinyasr_file_push(f, p, c.length));
      drain();
      ms += performance.now() - t;
      post("progress", { done: Math.min(1, (off + STEP) / pcm.length) });
      await tick(); if (id !== job) return;
    }
    const t = performance.now();
    x.tinyasr_file_finish(f); drain();
    ms += performance.now() - t;
  } finally { if (f) x.tinyasr_file_free(f); release(m); await trim(); }
  if (id !== job) return;
  if (auto && !hasText && lang !== "es") {
    post("reset");
    return transcribe(id, pcm, "es", true, ms);
  }
  post("done", { lang, fallback, ms, seconds: pcm.length / SR });
}

const CHECKS = [[1.5, 0.7], [3, 0.5], [6, 0]];
const RECHECKS = [[5, 0.5], [12, 0.5]];
const FIRM = 0.8;
let live = null;
function join(chunks) {
  const a = new Float32Array(chunks.reduce((s, c) => s + c.length, 0));
  let k = 0; for (const c of chunks) { a.set(c, k); k += c.length; }
  return a;
}
function closeSession(s) { if (s.ptr) { x.tinyasr_session_free(s.ptr); s.ptr = 0; release(s.pack); } }
async function openSession(s, lang, p) {
  post("language", { lang, p });
  const m = await loadPack(LANGS[lang].pack);
  if (live !== s) return;
  closeSession(s);
  const l = cstr(lang);
  try { s.ptr = checked((e, n) => x.tinyasr_session_new(m, l[0], x.tinyasr_clock(), LIVE_BEAM, 0, e, n), "No se pudo iniciar la transcripción"); } finally { free(l); }
  s.pack = hold(m); await trim();
  if (live !== s) return closeSession(s);
  s.lang = lang; s.fed = 0;
  post("reset");
}
function look(s) {
  const list = s.ptr ? RECHECKS : CHECKS;
  if (s.auto !== true || s.looks >= list.length) return null;
  const n = s.chunks.reduce((t, c) => t + c.length, 0) / SR, [need, sure] = list[s.looks];
  if (n < need || n < s.nextLook) return null;
  const a = join(s.chunks).subarray(0, 60 * SR), sp = speechSeconds(a);
  if (sp < need) { s.nextLook = n + Math.max(0.3, need - sp); return null; }
  s.looks++;
  const r = detect(a);
  return better(s, r, sure);
}
function better(s, r, sure) {
  if (!r) return null;
  if (r.lang === s.lang) { s.sure = Math.max(s.sure, r.p); return null; }
  return r.p >= (s.sure >= FIRM ? FIRM : sure) ? r : null;
}
function lastLook(s) {
  if (!s.auto || !s.chunks.length || s.looked || (s.ptr && s.sure >= FIRM)) return null;
  s.looked = true;
  return better(s, detect(join(s.chunks).subarray(0, 60 * SR)), s.ptr ? 0.4 : 0);
}
async function pump(s) {
  if (s.busy) return;
  s.busy = true;
  try {
    while (live === s) {
      const had = s.ptr !== 0;
      let r = look(s);
      if (!r && s.stopping) r = lastLook(s);
      if (r) { s.sure = r.p; await openSession(s, r.lang, r.p); if (!had) s.looks = 0; if (live !== s) return; }
      if (s.ptr && s.fed < s.chunks.length) {
        const part = join(s.chunks.slice(s.fed, s.fed + 12)); s.fed = Math.min(s.chunks.length, s.fed + 12);
        post("events", { events: JSON.parse(str(withPcm(part, (p) => x.tinyasr_session_push(s.ptr, p, part.length)))) });
        await tick();
        continue;
      }
      if (s.stopping) break;
      return;
    }
    if (live !== s) return;
    if (s.ptr) post("events", { events: JSON.parse(str(x.tinyasr_session_finish(s.ptr))) });
    closeSession(s); live = null;
    post("done", { lang: s.lang, live: true });
  } finally { s.busy = false; }
}

function cancel() { if (live) { closeSession(live); live = null; } }
onmessage = async ({ data: m }) => {
  try {
    if (m.type === "init") {
      await init();
      post("ready");
    } else if (m.type === "transcribe") {
      cancel(); job = m.job;
      await transcribe(m.job, m.pcm, m.lang);
    } else if (m.type === "start") {
      cancel(); job = m.job;
      const s = live = { chunks: [], fed: 0, ptr: 0, looks: 0, nextLook: 0, auto: m.lang === "auto", lang: null, sure: 0, looked: false, busy: false, stopping: false };
      if (!s.auto) { s.busy = true; try { await openSession(s, m.lang); } finally { s.busy = false; } await pump(s); }
    } else if (m.type === "audio") {
      if (live && m.job === job) { live.chunks.push(m.pcm); await pump(live); }
    } else if (m.type === "stop") {
      if (live && m.job === job) { live.stopping = true; await pump(live); }
    } else if (m.type === "cancel") {
      cancel(); job = m.job;
    }
  } catch (err) {
    if (m.job !== undefined && m.job !== job) return;
    cancel();
    post("error", { message: String(err?.message || err), fatal: m.type === "init" });
  }
};
