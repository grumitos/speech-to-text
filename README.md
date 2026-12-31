# SpeechToText

Transcribe por lotes los audios y vídeos de `entrada/`. **TinyASR de Telegram funciona en tu equipo
y detecta el idioma de cada archivo.** Gemini sigue disponible si eliges un modelo de Google.

## Uso en Windows

1. Ten en el `PATH` Python 3.10 o superior, [Bun](https://bun.sh/) y [FFmpeg](https://ffmpeg.org/)
   con `ffprobe`.
2. Ejecuta `run.bat`. Crea el entorno virtual y las carpetas de trabajo. En una instalación nueva,
   descarga también el motor local y todos los paquetes de idiomas (1,36 GB en total).
3. Copia los archivos a `entrada/` y vuelve a ejecutar `run.bat`. Si ya había archivos en la primera
   ejecución, los procesa en cuanto termina la instalación.
4. Abre `salida/msg/` para leer los textos. Cada original pasa a `salida/audio/` después
   de guardar el TXT completo. Si falla la transcripción o el guardado, el audio queda
   en `entrada/` para poder reintentarlo.

El modo local funciona sin clave, sin cuenta de Telegram y sin conexión una vez instalado.
Si TinyASR falla, la aplicación conserva el archivo para reintentar y **nunca cambia a Gemini
automáticamente**.

| Comando | Resultado |
| --- | --- |
| `run.bat` | TinyASR local con detección automática por archivo |
| `run.bat --language es` | Fija el español para todo el lote |
| `run.bat --list-languages` | Muestra los códigos disponibles, incluidas las variantes de escritura |
| `run.bat --input audios --output textos` | Usa otras carpetas |
| `run.bat --provider gemini` | Envía el audio a Google con `gemini-3.5-transcribe` |
| `run.bat --model gemini-3.8-flash --prompt "Transcribe con puntuación clara"` | Usa el modelo Flash con instrucciones |

Las opciones también funcionan con `python -m speech_to_text`. El lanzador trabaja desde la carpeta
del proyecto. Desde PowerShell, escribe `.\run.bat`.

## Interfaz web local

Abre `web.bat` para iniciar [TinyASR en tu navegador](http://127.0.0.1:8791/). La web usa
Python 3.10 o superior y los archivos de `.tinyasr/` que comparte con la consola. La primera
ejecución descarga los modelos que falten. Una vez instalados, funciona sin conexión.

- Pulsa **Abrir archivos**, haz clic en la onda central o arrastra uno o varios audios a la
  página. La transcripción comienza al seleccionarlos. **Grabar** requiere permiso de micrófono.
- Puedes elegir el idioma antes de empezar o cambiarlo para repetir el archivo actual.
  Si la detección automática falla o deja un archivo sin texto, la web prueba en español.
- Pulsa una palabra para escuchar el audio desde ese punto. En **Tiempos por palabra**
  puedes consultar el inicio y el fin de cada palabra.
- **TXT** y **SRT** descargan el texto y los subtítulos del archivo seleccionado. Si abres
  varios, cambia de archivo desde **Audio** o pulsa **Guardar lote (.txt)** para reunir los
  resultados. Descárgalos antes de iniciar otro lote, grabar o recargar la página.

La página se abre vacía. Procesa en el navegador solo lo que seleccionas o grabas.
Para procesar `entrada/`, archivar en `salida/`, usar Gemini o abrir formatos que tu
navegador no pueda decodificar, usa `run.bat`. Para apagar el servidor pulsa `Ctrl+C` en
su ventana. Si el puerto está ocupado, puedes iniciar `web.bat --port 8792`.

## Cómo funciona TinyASR

La [ficha de Telegram](https://huggingface.co/TelegramMessenger/TinyASR) enlaza el
[repositorio del motor y los modelos](https://github.com/dkaraush/tinyasr/tree/c2e03f26442ab2e4b9e14c3919a85eede2f86d84).
La aplicación descarga de esa revisión los 38 paquetes de reconocimiento de voz, TinyLID, Silero
VAD, TinyPar y el motor WebAssembly. Los archivos quedan en `.tinyasr/`, fuera de Git.
El [catálogo](speech_to_text/tinyasr.json) fija la revisión, los tamaños y las sumas SHA-256.
Si se interrumpe la descarga, vuelve a ejecutar el programa para completar los archivos pendientes.

- FFmpeg decodifica la primera pista a PCM mono de 16 kHz. El motor recibe el audio por bloques,
  sin generar un MP3 intermedio y sin el límite de 30 minutos de Gemini.
- TinyLID identifica un idioma por archivo con la voz detectada por Silero VAD. Se revisan bloques
  de hasta un minuto hasta encontrar voz. El programa incluye ese primer bloque en la transcripción.
- Bun ejecuta TinyASR localmente en un solo proceso por lote. Verifica y descomprime los modelos,
  reutiliza los auxiliares y mantiene activo un solo paquete de reconocimiento. Se inicia con
  `--no-env-file --no-install` para evitar cargar claves o instalar paquetes. TinyPar añade párrafos.
- Los modelos pueden compartir idiomas y admitir variantes. Para inglés se usa `en-ru-uk`,
  para español, italiano y portugués se usa `en-es-it-pt`, y para persa se prefiere `fa` frente
  al paquete anterior `en-fa`. La consola y el texto indican el paquete y el idioma elegidos.

La detección puede equivocarse en notas muy breves, ruido o grabaciones multilingües. Usa
`--language` si conoces el idioma o necesitas una escritura concreta, por ejemplo `zh-Hant`.
TinyASR mantiene el mismo idioma durante toda la grabación. Si la detección automática falla
o deja el archivo sin texto, se prueba una vez en español, salvo si ya se intentó ese idioma.
El resultado de ese segundo intento se marca como `reintento`. Si sigues sin obtener texto,
la consola informa del error y continúa con el siguiente archivo. Un idioma explícito se respeta siempre.

## Gemini opcional

Al ejecutar `run.bat --provider gemini`, el lanzador instala sus dependencias si faltan.
Si aún no hay clave, crea `.env` a partir de `.env.example`. Añade tu
[clave de Gemini](https://aistudio.google.com/apikey) en `GOOGLE_API_KEY` y repite el comando.
El modo local ignora el archivo `.env`.

| Modelo | Uso | Instrucciones con `--prompt` |
| --- | --- | --- |
| `gemini-3.5-transcribe` | Transcripción literal con detección de idioma | No |
| `gemini-3.8-flash` | Modelo general | Sí |
| `gemini-3.5-flash-lite` | Modelo general económico | Sí |

El modo Gemini sube cada audio a la Files API de Google y solicita su eliminación al terminar.
Con FFmpeg, la aplicación conserva los formatos comprimidos compatibles o convierte temporalmente
a MP3 mono. Divide los audios de más de 30 minutos en tramos de hasta 27 minutos, procurando
cortar en las pausas. Une las partes en orden. Si falla un tramo, conserva el original para
reintentarlo. Sin FFmpeg, Gemini solo admite los formatos compatibles directamente.

![Ejemplo de la consola con Gemini y datos de prueba](docs/screenshots/cli.png)

## Archivos y resultados

- Se omiten los archivos ocultos y se avisa si no hay pista de audio. Con FFmpeg, se rechazan los
  audios de duración conocida inferior a un segundo.
- `salida/msg/reunión.wav.txt` conserva la extensión para distinguirlo de `reunión.mp3.txt`.
  Las repeticiones reciben un contador para preservar los textos y originales anteriores.
  Un reintento puede reemplazar el informe de error anterior.
- `entrada/`, `salida/`, `.tinyasr/`, `venv/` y `.env` quedan fuera de Git.
- El proceso devuelve 0 al terminar sin fallos, 1 si algún archivo falla o se rechaza,
  2 si los argumentos son incompatibles y 3 si faltan las dependencias opcionales de Gemini.

## Desarrollo y pruebas

```bat
python -m venv venv
venv\Scripts\activate
python -m pip install -r requirements.txt
python -m unittest -v
```

Para usar solo TinyASR basta con `requirements-local.txt`. Las pruebas E2E trabajan en carpetas
temporales con audios sintéticos. No descargan modelos ni envían grabaciones a Google.

- La consola prueba lotes, reintentos y recuperación ante errores de escritura. Para probar
  TinyASR se necesitan los modelos en `.tinyasr/`, Bun y FFmpeg con los filtros `flite` y
  `anullsrc` y el codificador `libopus`.
- Gemini usa el SDK real con un servidor HTTP de prueba en el equipo. Procesa un audio de
  30 minutos y 2 segundos, simula un límite de peticiones y una respuesta truncada y comprueba
  el reintento, la unión de los tramos y la eliminación de las subidas.
- La web comprueba los permisos del servidor y procesa archivos y voz sintética en Chrome,
  Chromium o Edge sin interfaz, con perfil temporal y micrófono simulado. Puedes indicar
  la ruta del navegador con `CHROME_BIN`.

Si falta un requisito, revisa los casos marcados como `skipped` en el resumen.

## Licencias

La consola y el servidor local usan la licencia [MIT](LICENSE). La carpeta `web/` contiene una
adaptación del [Space de mrfakename](https://huggingface.co/spaces/mrfakename/tinyasr),
con su [licencia GPL-3.0](web/LICENSE) y [atribución](web/NOTICE.md).
Los archivos descargados de TinyASR se distribuyen
por separado bajo [Apache 2.0](https://github.com/dkaraush/tinyasr/blob/c2e03f26442ab2e4b9e14c3919a85eede2f86d84/LICENSE).
El detector de voz procede de [Silero VAD](https://github.com/snakers4/silero-vad).
