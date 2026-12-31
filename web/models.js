const special = {
  "ba": "Baskir",
  "no-Bokmål": "Noruego (bokmål)", "no-Nynorsk": "Noruego (nynorsk)",
  "ar-Levantine": "Árabe levantino", "ar-Gulf": "Árabe del Golfo",
  "ku-Kurmanji": "Kurdo (kurmanji)", "ku-Sorani": "Kurdo (sorani)",
  "uz-Latin-Russian": "Uzbeko (latino con ruso)", "sr_latn": "Serbio (latino)",
  "sr": "Serbio (cirílico)", "zh-Hans": "Chino simplificado", "zh-Hant": "Chino tradicional",
  "ja-Hira": "Japonés (hiragana)", "ja-Kana": "Japonés (katakana)",
  "hi-Deva": "Hindi (devanagari)", "mr-Deva": "Maratí (devanagari)",
};
const names = new Intl.DisplayNames(["es"], {type: "language"});
const LANGS = Object.create(null);
for (const [code, file] of Object.entries(LOCAL.languages)) {
  const name = special[code] || names.of(code) || code;
  LANGS[code] = { code, name: name[0].toUpperCase() + name.slice(1), pack: file.slice(0, -7) };
}
const DETECTABLE = Object.keys(LANGS).filter(c => !/^(sr_latn|no-Nynorsk|uz-(Latin-Russian|Cyrl)|zh-Hant|ja-.*|ar-.*|(hi|mr)-Deva)$/.test(c));
