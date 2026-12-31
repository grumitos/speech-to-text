const [directory, requested] = Bun.argv.slice(2);
const { files, languages } = await Bun.file(new URL("./tinyasr.json", import.meta.url)).json();
const encoder = new TextEncoder();
const decoder = new TextDecoder();
const concat = chunks => new Uint8Array(Bun.concatArrayBuffers(chunks));
async function read(name) {
    const data = await Bun.file(directory + "/" + name).bytes();
    if (new Bun.CryptoHasher("sha256").update(data).digest("hex") !== files[name].sha256) {
        throw new Error("Archivo dañado. Elimina .tinyasr/" + name + " y vuelve a ejecutar.");
    }
    return name.endsWith(".gz") ? Bun.gunzipSync(data) : data;
}
const send = value => Bun.write(Bun.stdout, JSON.stringify(value) + "\n");
let api, vadBytes, paragraphBytes;

function cString(pointer) {
    const bytes = new Uint8Array(api.memory.buffer);
    const end = bytes.indexOf(0, pointer);
    if (end < 0) throw new Error("Respuesta incompleta de TinyASR.");
    return decoder.decode(bytes.subarray(pointer, end));
}

function withBuffer(bytes, call) {
    const pointer = api.tinyasr_alloc(bytes.length);
    try {
        new Uint8Array(api.memory.buffer, pointer, bytes.length).set(bytes);
        return call(pointer, bytes.length);
    } finally {
        api.tinyasr_dealloc(pointer, bytes.length);
    }
}

function checked(call) {
    return withBuffer(new Uint8Array(512), (error, length) => {
        const result = call(error, length);
        if (!result) throw new Error(cString(error) || "Falló la inicialización de TinyASR.");
        return result;
    });
}

async function loadModel(name) {
    const model = withBuffer(await read(name), (asr, size) =>
        withBuffer(vadBytes, (vad, vadSize) =>
            checked((err, n) => api.tinyasr_load(asr, size, vad, vadSize, err, n))));
    try {
        withBuffer(paragraphBytes, (para, size) =>
            checked((err, n) => api.tinyasr_set_para(model, para, size, err, n)));
        return model;
    } catch (error) {
        api.tinyasr_free(model);
        throw error;
    }
}

async function decode(path, push) {
    const ffmpeg = Bun.spawn(["ffmpeg",
        "-nostdin", "-v", "error", "-xerror", "-protocol_whitelist", "file",
        "-i", path, "-map", "0:a:0", "-ac", "1", "-ar", "16000",
        "-c:a", "pcm_f32le", "-f", "f32le", "pipe:1",
    ], { windowsHide: true, stdin: "ignore", stdout: "pipe", stderr: "pipe" });
    const diagnostics = (async () => {
        let detail = "";
        for await (const chunk of ffmpeg.stderr) detail = (detail + decoder.decode(chunk)).slice(-1024);
        return detail.trim();
    })();
    const blockSize = 5 * 16000 * 4;
    let block = new Uint8Array(blockSize);
    let used = 0;
    try {
        for await (const chunk of ffmpeg.stdout) {
            for (let off = 0; off < chunk.length;) {
                const size = Math.min(blockSize - used, chunk.length - off);
                block.set(chunk.subarray(off, off + size), used);
                used += size;
                off += size;
                if (used === blockSize) {
                    await push(block);
                    block = new Uint8Array(blockSize);
                    used = 0;
                }
            }
        }
        const [code, detail] = await Promise.all([ffmpeg.exited, diagnostics]);
        if (code !== 0) throw new Error("FFmpeg falló: " + (detail || code));
        if (used % 4) throw new Error("FFmpeg entregó una muestra incompleta.");
        if (used) await push(block.subarray(0, used));
    } finally {
        if (ffmpeg.exitCode === null) ffmpeg.kill();
    }
}

async function loadDetector() {
    const lid = withBuffer(await read("tinylid.bin.gz"), (p, n) => api.tinylid_load(p, n));
    if (!lid || withBuffer(vadBytes,
        (p, n) => api.tinylid_set_vad(lid, p, n)) !== 0) {
        throw new Error("No se pudo cargar TinyLID con Silero VAD.");
    }
    return lid;
}

const candidates = encoder.encode(Object.keys(languages).join(",") + "\0");
function detect(lid, bytes) {
    return withBuffer(bytes, (pcm, size) => withBuffer(candidates, codes =>
        withBuffer(new Uint8Array(64), (lang, length) => {
            const status = api.tinylid_detect(lid, pcm, size / 4, codes, lang, length, 0);
            if (status < 0) throw new Error("No se pudo detectar el idioma.");
            return status ? cString(lang) : null;
        })));
}

let model = 0;
let currentPack;
async function openFile(language) {
    const name = languages[language];
    if (!name) throw new Error("Idioma no disponible: " + language);
    if (name !== currentPack) {
        if (model) api.tinyasr_free(model);
        model = 0;
        currentPack = undefined;
        model = await loadModel(name);
        currentPack = name;
    }
    return withBuffer(encoder.encode(language + "\0"), lang =>
        checked((err, n) => api.tinyasr_file_new(model, lang, 0, err, n)));
}

async function transcribe(lid, path, language = requested) {
    let file = lid ? 0 : await openFile(language);
    let text = "";
    function drain() {
        let pointer;
        while ((pointer = api.tinyasr_file_next(file))) {
            for (const word of JSON.parse(cString(pointer))) {
                if (text && !word.join && !text.endsWith("\n") && !word.text.startsWith("\n")) text += " ";
                text += word.text;
            }
        }
    }
    function push(bytes) {
        withBuffer(bytes, (p, n) => api.tinyasr_file_push(file, p, n / 4));
        drain();
    }

    let pending = [];
    let buffered = 0;
    async function identify() {
        language = detect(lid, concat(pending));
        if (language) {
            file = await openFile(language);
            for (const chunk of pending) push(chunk);
        }
        pending = [];
        buffered = 0;
    }
    try {
        await decode(path, bytes => {
            if (file) return push(bytes);
            pending.push(bytes);
            buffered += bytes.length;
            if (buffered >= 60 * 16000 * 4) return identify();
        });
        if (!file && buffered) await identify();
        if (file) {
            api.tinyasr_file_finish(file);
            drain();
        }
        text = text.trim();
        if (text) return { text, language, model: currentPack.replace(/\.tzf\.gz$/, "") };
    } finally {
        if (file) api.tinyasr_file_free(file);
    }
    if (lid && language !== "es") {
        return { ...await transcribe(0, path, "es"), fallback: true };
    }
    throw new Error("TinyASR no detectó voz reconocible.");
}

async function* requests() {
    const input = new TextDecoder();
    let rest = "";
    for await (const chunk of Bun.stdin.stream()) {
        const lines = (rest + input.decode(chunk, { stream: true })).split("\n");
        rest = lines.pop();
        for (const line of lines) if (line.trim()) yield line;
    }
    rest += input.decode();
    if (rest.trim()) yield rest;
}

try {
    const wasm = new WebAssembly.Module(await read("tinyasr.wasm"));
    api = new WebAssembly.Instance(wasm, { env: { now: () => performance.now() / 1000 } }).exports;
    vadBytes = await read("silero_vad.onnx.gz");
    paragraphBytes = await read("tinypar.tpar.gz");
    const lid = requested === "auto" ? await loadDetector() : 0;
    await send({ ready: true });
    for await (const line of requests()) {
        try {
            await send(await transcribe(lid, JSON.parse(line).path));
        } catch (error) {
            await send({ error: error.message });
        }
    }
    if (model) api.tinyasr_free(model);
    if (lid) api.tinylid_free(lid);
} catch (error) {
    await send({ error: error.message });
    process.exitCode = 1;
}
