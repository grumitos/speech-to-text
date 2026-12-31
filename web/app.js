// mrfakename/tinyasr · GPL-3.0 · Adaptación local, 2026-12-30. Ver NOTICE.md
const $ = (id) => document.getElementById(id);
const statusEl = $("status"), statusText = $("statusText"), progress = $("progress");
const timesBtn = $("views").querySelector('[data-view="words"]');
const audioEl = $("audio"), goBtn = $("goBtn"), recBtn = $("recBtn"), langEl = $("lang");
const transcriptEl = $("transcript"), wordlistEl = $("wordlist"), statsEl = $("stats"), clipName = $("clipName");

const tracks = $("tracks");
let ready = false, job = 0, running = false, rec = null;
let pcm = null, words = [], open = [], tail = [], detected = null;
let items = [], current = -1, batching = false;
let name = "Grabación.wav";
const worker = new Worker("worker.js");
function setStatus(text, cls = "") { statusText.textContent = text; statusEl.className = "status " + cls; }
function bar(part) { progress.hidden = part === null; if (part !== null) progress.value = part; }
const langName = (code) => LANGS[code]?.name ?? code;
const seconds = (value, digits = 1) => value.toFixed(digits).replace(".", ",") + " s";

function update() {
  recBtn.disabled = !ready || (running && !rec);
  recBtn.classList.toggle("recording", !!rec); recBtn.classList.toggle("primary", !rec);
  goBtn.disabled = !ready || running || !pcm;
  langEl.disabled = running || !ready;
  $("drop").disabled = running || !ready;
  $("file").disabled = running || !ready;
  $("uploadBtn").classList.toggle("disabled", $("file").disabled);
  const has = words.length > 0 && !running;
  timesBtn.disabled = !words.length && !timesBtn.classList.contains("on");
  for (const id of ["copyBtn", "txtBtn", "srtBtn"]) $(id).disabled = !has;
  tracks.disabled = running;
  $("batch").hidden = items.length < 2;
  $("batchSave").disabled = running || !items.some(item => item.words?.length);
}

function refreshBatch() {
  if (items.length < 2) return;
  $("batchLabel").textContent = "Audio " + (current + 1) + "/" + items.length;
  tracks.replaceChildren(...items.map((item, i) => {
    const prefix = !item.words ? "" : (item.words.length ? "✓ " : "× ");
    return new Option(prefix + item.name, i);
  }));
  tracks.value = String(current);
  tracks.title = items[current].name;
}

function finish(note, error = false) {
  running = false; bar(null); open = []; tail = []; renderOpen();
  transcriptEl.classList.remove("live");
  if (error) clearText();
  if (!words.length) placeholder(note || "No se detectó voz. Prueba con otro idioma o con otro audio.");
  statsEl.textContent = words.length ? note : "";
  const status = error ? "No se pudo transcribir" : (words.length ? "Listo" : "Sin voz reconocible");
  setStatus(status, error ? "err" : "ready");
  if (current >= 0) {
    Object.assign(items[current], { words, note, error, language: langEl.value });
    refreshBatch();
    if (batching && current + 1 < items.length) return selectItem(current + 1);
    if (batching && items.length > 1) {
      const count = items.filter(item => item.words?.length).length;
      setStatus(count + " de " + items.length + " con texto", count ? "ready" : "err");
    }
  }
  batching = false;
  update();
}

function fatal(message) {
  if (rec) closeRecording();
  ready = running = batching = false;
  setStatus(message, "err"); bar(null); update();
}
worker.onerror = e => fatal("No se pudo iniciar el motor de transcripción. " + (e.message || "Comprueba el servidor local."));
worker.onmessage = ({ data: m }) => {
  if (m.type === "ready") {
    ready = true; setStatus("Listo", "ready"); return update();
  }
  if (m.type === "error" && m.fatal) return fatal(m.message);
  if (m.job !== job) return;
  if (m.type === "language") {
    detected = m.lang;
    if (rec) setStatus(listening(), "busy");
  } else if (m.type === "stage") {
    const stage = { detect: "Detectando el idioma…", load: "Cargando el modelo local…", transcribe: "Transcribiendo…" };
    setStatus(stage[m.stage], "busy");
  } else if (m.type === "progress") {
    bar(m.done);
  } else if (m.type === "words") {
    append(m.words);
  } else if (m.type === "reset") {
    clearText(); bar(null); if (rec) setStatus(listening(), "busy");
  } else if (m.type === "events") {
    for (const e of m.events) {
      if (e.type === "commit") { open = []; tail = []; append(e.words); }
      else if (e.type === "replace") { clearText(); append(e.words); }
      else if (e.type === "partial") { open = e.open; tail = e.tail; renderOpen(); }
    }
  } else if (m.type === "done") {
    const parts = [];
    if (m.lang) parts.push(langName(m.lang) + (m.fallback ? " (reintento)" : langEl.value === "auto" ? " (detectado)" : ""));
    if (m.ms) parts.push("Transcrito en " + seconds(m.ms / 1000, 2));
    finish(words.length ? parts.join(" · ") : "");
  } else if (m.type === "error") {
    if (rec) closeRecording();
    finish(m.message, true);
  }
};
const listening = () => detected ? "Escuchando · " + langName(detected) : "Escuchando · Detectando idioma…";

const isBreak = (w) => /^\n+$/.test(w.text);
const glue = (prev, w) => (!prev || w.join || isBreak(w) || isBreak(prev) ? "" : " ");
const fmt = (t) => t.toFixed(2);
const openEl = document.createElement("span"), tailEl = document.createElement("span");
tailEl.className = "tail";
const plain = (ws, prev) => { let s = ""; for (const w of ws) { s += glue(prev, w) + w.text; prev = w; } return s; };
function placeholder(text) {
  transcriptEl.classList.add("empty");
  transcriptEl.textContent = text;
  showView("text");
}
function hideDrop() {
  if ($("drop").hidden) return;
  $("drop").hidden = true;
  showView($("views").querySelector(".on").dataset.view);
}
function clearText() {
  hideDrop();
  words = []; open = []; tail = [];
  transcriptEl.classList.remove("empty"); openEl.textContent = tailEl.textContent = "";
  transcriptEl.replaceChildren(openEl, tailEl); wordlistEl.replaceChildren(); cur = -1;
}
const nearEnd = () => transcriptEl.scrollTop + transcriptEl.clientHeight >= transcriptEl.scrollHeight - 40;
function append(ws) {
  if (!openEl.isConnected) clearText();
  const stick = nearEnd(), text = document.createDocumentFragment(), list = document.createDocumentFragment();
  for (const w of ws) {
    w.text = w.text.replace(/([。！？])\.$/, "$1");
    const gap = glue(words[words.length - 1], w), i = words.push(w) - 1;
    if (isBreak(w)) { text.append(w.text); continue; }
    const s = document.createElement("span");
    s.className = "w"; s.tabIndex = 0; s.setAttribute("role", "button"); s.textContent = w.text; s.dataset.i = i; s.title = `${fmt(w.start)} a ${fmt(w.end)} s`;
    text.append(gap, s);
    const d = document.createElement("div"), t = document.createElement("time");
    d.tabIndex = 0; d.setAttribute("role", "button"); d.dataset.i = i; t.textContent = `${fmt(w.start)}–${fmt(w.end)}`; d.append(t, w.text); list.append(d);
  }
  transcriptEl.insertBefore(text, openEl); wordlistEl.append(list);
  if (words.length) timesBtn.disabled = false;
  renderOpen(stick);
}
function renderOpen(stick = nearEnd()) {
  openEl.textContent = plain(open, words[words.length - 1]);
  tailEl.textContent = plain(tail, open[open.length - 1] ?? words[words.length - 1]);
  if (stick) transcriptEl.scrollTop = transcriptEl.scrollHeight;
}
function begin() {
  job++; running = true; detected = langEl.value === "auto" ? null : langEl.value;
  clearText(); statsEl.textContent = ""; bar(null);
}

function pieces(w) {
  if (w.text.length < 24) return [w];
  const parts = w.text.match(/[^、。，！？]+[、。，！？]*|[、。，！？]+/g).flatMap((c) => {
    const n = Math.ceil(c.length / 42), k = Math.ceil(c.length / n);
    return Array.from({ length: n }, (_, i) => c.slice(i * k, (i + 1) * k));
  }), per = (w.end - w.start) / w.text.length;
  let t = w.start;
  return parts.map((text, i) => ({ text, join: i ? true : w.join, start: t, end: (t += per * text.length) }));
}
function srt() {
  const cues = []; let c = [];
  const flush = () => { if (c.length) cues.push(c); c = []; };
  for (const w of words.flatMap(pieces)) {
    if (isBreak(w)) { flush(); continue; }
    const last = c[c.length - 1];
    if (last && (w.start - last.end > 1 || w.end - c[0].start > 6 || plain([...c, w]).length > (/[\u3040-\u30ff\u4e00-\u9fff]/.test(w.text) ? 42 : 84)
      || (/[.!?。？！।۔]["»”]?$/.test(last.text) && last.end - c[0].start > 1.5))) flush();
    c.push(w);
  }
  flush();
  const ts = (t) => { const ms = Math.round(t * 1000), p = (n, k = 2) => String(n).padStart(k, "0");
    return `${p(Math.floor(ms / 3600000))}:${p(Math.floor(ms / 60000) % 60)}:${p(Math.floor(ms / 1000) % 60)},${p(ms % 1000, 3)}`; };
  return cues.map((q, i) => {
    const s = q[0].start, next = cues[i + 1]?.[0].start ?? Infinity;
    return `${i + 1}\n${ts(s)} --> ${ts(Math.max(s + 0.1, Math.min(next, Math.max(q[q.length - 1].end, s + 0.8))))}\n${plain(q)}\n`;
  }).join("\n");
}

async function toPcm(buf) {
  const ctx = new OfflineAudioContext(1, 1, 16000);
  const d = await ctx.decodeAudioData(buf), n = d.numberOfChannels, out = new Float32Array(d.length);
  for (let c = 0; c < n; c++) { const x = d.getChannelData(c); for (let i = 0; i < x.length; i++) out[i] += x[i] / n; }
  return out;
}
function setPlayer(blob, name) {
  audioEl.pause();
  if (audioEl.src) URL.revokeObjectURL(audioEl.src);
  audioEl.src = URL.createObjectURL(blob);
  $("player").hidden = clipName.hidden = false;
  clipName.textContent = clipName.title = name;
}

function openBatch(files) {
  if (running || !ready || !files.length) return;
  items = Array.from(files, file => ({ file, name: file.name }));
  batching = items.length > 1;
  selectItem(0);
}

async function selectItem(index) {
  current = index;
  const item = items[index];
  name = item.name;
  running = true; pcm = null;
  refreshBatch(); clearText(); statsEl.textContent = ""; bar(null);
  audioEl.pause(); $("player").hidden = clipName.hidden = true;
  setStatus("Abriendo el archivo…", "busy"); update();
  try {
    const samples = await toPcm(await item.file.arrayBuffer());
    pcm = samples;
    const duration = seconds(pcm.length / 16000);
    setPlayer(item.file, items.length > 1 ? "Duración " + duration : name + " · " + duration);
    if (item.words) {
      langEl.value = item.language;
      append(item.words);
      finish(item.note, item.error);
    } else run();
  } catch {
    finish("El navegador no pudo leer ese audio. Prueba con la consola.", true);
  }
}

function run() {
  if (!pcm || rec) return;
  audioEl.pause();
  begin(); setStatus("Transcribiendo…", "busy"); update();
  worker.postMessage({ type: "transcribe", job, pcm, lang: langEl.value });
}

async function openMic(raw, onChunk) {
  const stream = await navigator.mediaDevices.getUserMedia({ audio: raw ? { echoCancellation: false, noiseSuppression: false, autoGainControl: false } : true });
  let ctx;
  try {
    ctx = new AudioContext();
    await ctx.audioWorklet.addModule("mic.js");
    const node = new AudioWorkletNode(ctx, "mic");
    node.port.onmessage = (e) => onChunk(e.data);
    ctx.createMediaStreamSource(stream).connect(node);
    node.connect(ctx.destination);
    if (ctx.state === "suspended") await ctx.resume();
  } catch (err) { closeMic({ stream, ctx }); throw err; }
  return { stream, ctx };
}
function closeMic(m) { m?.stream.getTracks().forEach((t) => t.stop()); m?.ctx?.close(); }

async function startRecording() {
  if (!navigator.mediaDevices?.getUserMedia) return setStatus("El navegador no permite usar el micrófono.", "err");
  const r = rec = { job: null, chunks: [], mic: null, heard: 0, peak: 0, raw: true, timer: 0 };
  running = true; audioEl.pause(); $("recLabel").textContent = "Cancelar";
  setStatus("Esperando al micrófono…", "busy"); update();
  const onChunk = (x) => {
    if (rec !== r || r.job === null) return;
    for (const v of x) r.peak = Math.max(r.peak, Math.abs(v));
    r.heard += x.length;
    if (r.heard > 32000 && r.peak < 0.001 && !r.warned) {
      if (r.raw) {
        r.raw = false; r.heard = 0; closeMic(r.mic); r.mic = null;
        openMic(false, onChunk).then((m) => { if (rec === r) r.mic = m; else closeMic(m); }, micError);
      } else { r.warned = true; setStatus("No se recibe sonido. Comprueba el micrófono.", "err"); }
    }
    r.chunks.push(x); worker.postMessage({ type: "audio", job: r.job, pcm: x });
  };
  const micError = (e) => {
    if (rec !== r) return;
    cancelRecording();
    if (r.job !== null) placeholder("Puedes volver a grabar o abrir un archivo.");
    setStatus(e.name === "NotAllowedError" ? "El navegador bloqueó el micrófono." : "No se pudo usar el micrófono. " + e.message, "err");
  };
  try {
    const m = await openMic(true, onChunk);
    if (rec !== r) return closeMic(m);
    r.mic = m;
  } catch (e) { return micError(e); }
  items = []; current = -1; name = "Grabación.wav";
  pcm = null; $("player").hidden = clipName.hidden = true;
  begin(); r.job = job;
  transcriptEl.classList.add("live"); openEl.textContent = "Di algo…";
  worker.postMessage({ type: "start", job, lang: langEl.value });
  update();
  if (progress.hidden) setStatus(listening(), "busy");
  const t0 = Date.now(), show = () => { const s = Math.floor((Date.now() - t0) / 1000); $("recLabel").textContent = `Parar ${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`; };
  show(); r.timer = setInterval(show, 250);
}
function closeRecording() {
  const r = rec; rec = null;
  transcriptEl.classList.remove("live");
  clearInterval(r.timer); closeMic(r.mic); $("recLabel").textContent = "Grabar";
  return r;
}
function cancelRecording() { closeRecording(); job++; running = false; worker.postMessage({ type: "cancel", job }); bar(null); update(); }
function stopRecording() {
  if (rec.job === null) {
    cancelRecording();
    setStatus("Grabación cancelada", "ready");
    return;
  }
  const r = closeRecording();
  if (progress.hidden) setStatus("Terminando…", "busy");
  worker.postMessage({ type: "stop", job: r.job });
  const x = new Float32Array(r.chunks.reduce((s, c) => s + c.length, 0));
  let k = 0; for (const c of r.chunks) { x.set(c, k); k += c.length; }
  if (x.length) { pcm = x; setPlayer(wav(x), "Grabación · " + seconds(x.length / 16000)); }
  update();
}
function wav(x) {
  const b = new DataView(new ArrayBuffer(44 + 2 * x.length)), s = (o, t) => [...t].forEach((c, i) => b.setUint8(o + i, c.charCodeAt(0)));
  s(0, "RIFF"); b.setUint32(4, 36 + 2 * x.length, true); s(8, "WAVEfmt "); b.setUint32(16, 16, true); b.setUint16(20, 1, true); b.setUint16(22, 1, true);
  b.setUint32(24, 16000, true); b.setUint32(28, 32000, true); b.setUint16(32, 2, true); b.setUint16(34, 16, true); s(36, "data"); b.setUint32(40, 2 * x.length, true);
  for (let i = 0; i < x.length; i++) b.setInt16(44 + 2 * i, Math.max(-1, Math.min(1, x[i])) * 32767, true);
  return new Blob([b], { type: "audio/wav" });
}

function seek(e) {
  const el = e.target.closest("[data-i]");
  if (!el || running || $("player").hidden) return;
  audioEl.currentTime = words[+el.dataset.i].start; audioEl.play().catch(() => setStatus("No se pudo reproducir el audio.", "err"));
}
transcriptEl.addEventListener("click", seek); wordlistEl.addEventListener("click", seek);
let cur = -1;
function follow() {
  const t = audioEl.currentTime;
  const i = words.findIndex((w) => !isBreak(w) && w.start <= t && t < Math.max(w.end, w.start + 0.08));
  if (i !== cur) {
    document.querySelectorAll(".cur").forEach((n) => n.classList.remove("cur"));
    if (i >= 0) document.querySelectorAll(`[data-i="${i}"]`).forEach((n) => n.classList.add("cur"));
    cur = i;
  }
  if (!audioEl.paused) requestAnimationFrame(follow);
}
audioEl.addEventListener("play", () => requestAnimationFrame(follow));
audioEl.addEventListener("seeked", () => { if (audioEl.paused) follow(); });


for (const el of [transcriptEl, wordlistEl]) {
  el.addEventListener("keydown", e => {
    if (e.key === "Enter" || e.key === " ") { e.preventDefault(); seek(e); }
  });
}

for (const select of [langEl, tracks]) {
  select.addEventListener("pointerdown", () => select.classList.add("pointer-focus"));
  const resetFocus = () => select.classList.remove("pointer-focus");
  select.addEventListener("keydown", resetFocus);
  select.addEventListener("blur", resetFocus);
}
langEl.append(new Option("Detección automática", "auto"),
  ...Object.values(LANGS).sort((a,b) => a.name.localeCompare(b.name, "es")).map(l => new Option(l.name, l.code)));
langEl.addEventListener("change", () => { if (pcm && ready && !running) run(); });
recBtn.addEventListener("click", () => rec ? stopRecording() : startRecording());
goBtn.addEventListener("click", run);
$("file").addEventListener("change", e => { openBatch(e.target.files); e.target.value = ""; });
tracks.addEventListener("change", () => selectItem(Number(tracks.value)));
let depth = 0;
addEventListener("dragenter", (e) => {
  if (!e.dataTransfer.types.includes("Files") || running || !ready) return;
  e.preventDefault(); depth++; document.body.classList.add("drag");
});
addEventListener("dragleave", () => { if (--depth <= 0) { depth = 0; document.body.classList.remove("drag"); } });
addEventListener("dragover", (e) => {
  e.preventDefault();
  e.dataTransfer.dropEffect = ready && !running && e.dataTransfer.types.includes("Files") ? "copy" : "none";
});
addEventListener("drop", (e) => {
  e.preventDefault(); depth = 0; document.body.classList.remove("drag");
  openBatch(e.dataTransfer.files);
});
function showView(view) {
  document.querySelectorAll("#views button").forEach(b => {
    const active = b.dataset.view === view;
    b.classList.toggle("on", active);
    b.setAttribute("aria-pressed", String(active));
  });
  transcriptEl.hidden = !$("drop").hidden || view !== "text";
  wordlistEl.hidden = !$("drop").hidden || view !== "words";
}
document.querySelectorAll("#views button").forEach(b => {
  b.addEventListener("click", () => showView(b.dataset.view));
});
$("drop").addEventListener("click", () => $("file").click());
$("copyBtn").addEventListener("click", async () => {
  const b = $("copyLabel");
  try { await navigator.clipboard.writeText(plain(words)); b.textContent = "Copiado"; }
  catch { setStatus("No se pudo copiar. Selecciona el texto y cópialo manualmente.", "err"); }
  setTimeout(() => { b.textContent = "Copiar"; }, 1500);
});
function saveFile(filename, contents, type = "text/plain;charset=utf-8") {
  const a = document.createElement("a");
  a.href = URL.createObjectURL(new Blob([contents], {type}));
  a.download = filename;
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 1500);
}
$("txtBtn").addEventListener("click", () => saveFile(name + ".txt", plain(words) + "\n"));
$("srtBtn").addEventListener("click", () => saveFile(name + ".srt", srt(), "application/x-subrip"));
$("batchSave").addEventListener("click", () => {
  const text = items.map(item => item.name + "\n" +
    (item.words?.length ? plain(item.words) : item.note || "Sin voz reconocible.")).join("\n\n");
  saveFile("Transcripciones.txt", text + "\n");
});
update();
worker.postMessage({ type: "init" });
