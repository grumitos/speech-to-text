"""Transcribe los audios de entrada/ y guarda cada transcripción en salida/."""

import argparse
import os
import sys
import traceback
from pathlib import Path

from .config import (
    AVAILABLE_GEMINI_MODELS,
    DEFAULT_GEMINI_MODEL,
    DEFAULT_INPUT_DIR,
    DEFAULT_OUTPUT_DIR,
    GEMINI_MODELS,
    LOCAL_MODEL,
)
from .providers import get_provider
from .tinyasr import LANGUAGES
from .transcriber import Transcriber
from .ui import (
    STYLE_DEFAULT, STYLE_INFO, STYLE_SUCCESS, console, print_state, style_provider,
)


def make_output_safe() -> None:
    """Un nombre no representable en la consola no debe abortar el lote."""
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="replace")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m speech_to_text",
        description="Transcribe archivos de audio y vídeo con TinyASR local o Gemini.",
    )
    parser.add_argument("--provider", choices=[LOCAL_MODEL, "gemini"],
                        help="Motor de transcripción (por defecto, tinyasr local)")
    parser.add_argument("--model", choices=[LOCAL_MODEL, *AVAILABLE_GEMINI_MODELS],
                        help="Selecciona el modelo y su proveedor")
    parser.add_argument("--language", "--lang", metavar="CÓDIGO",
                        help="Idioma de TinyASR, p. ej. es, en o auto (por defecto, auto por archivo)")
    parser.add_argument("--list-languages", action="store_true",
                        help="Muestra los códigos disponibles sin descargar los modelos")
    parser.add_argument("--prompt", default="", help="Instrucciones para los modelos Flash de Gemini")
    parser.add_argument("--input", default=str(DEFAULT_INPUT_DIR),
                        help=f"Directorio de entrada (por defecto, {DEFAULT_INPUT_DIR})")
    parser.add_argument("--output", default=str(DEFAULT_OUTPUT_DIR),
                        help=f"Directorio de salida (por defecto, {DEFAULT_OUTPUT_DIR})")
    return parser


def resolve_model(args: argparse.Namespace, parser: argparse.ArgumentParser) -> str:
    model = args.model or (DEFAULT_GEMINI_MODEL if args.provider == "gemini" else LOCAL_MODEL)
    provider = LOCAL_MODEL if model == LOCAL_MODEL else "gemini"
    if args.provider and args.provider != provider:
        parser.error(f"El modelo {model} no pertenece a {args.provider}.")
    if args.language is not None and model != LOCAL_MODEL:
        parser.error("--language solo se admite con TinyASR.")
    if args.language not in (None, "auto") and args.language not in LANGUAGES:
        parser.error("Idioma desconocido. Usa --list-languages para ver los códigos.")
    if args.prompt and (model == LOCAL_MODEL or not GEMINI_MODELS[model].accepts_prompt):
        parser.error(f"{model} no admite --prompt. Solo lo admiten los modelos Flash de Gemini.")
    return model


def main() -> int:
    make_output_safe()
    parser = build_parser()
    args = parser.parse_args()
    if args.list_languages:
        console.print("TinyASR | auto, " + ", ".join(sorted(LANGUAGES)), style=STYLE_INFO)
        return 0
    model = resolve_model(args, parser)
    console.print("| Iniciando SpeechToText", style=STYLE_INFO)
    if model != LOCAL_MODEL:
        try:
            from dotenv import load_dotenv

            provider = get_provider(model)
        except ModuleNotFoundError:
            print_state("info", "Gemini requiere las dependencias de requirements.txt.")
            return 3
        env_file = Path(__file__).resolve().parent.parent / ".env"
        if not env_file.exists() and not os.getenv("GOOGLE_API_KEY"):
            with env_file.open("x", encoding="utf-8") as target:
                target.write(env_file.with_name(".env.example").read_text(encoding="utf-8"))
            print_state("info", "Se creó .env. Completa GOOGLE_API_KEY para usar Gemini.")
            return 1
        load_dotenv(env_file)
        print_state("warning", "Gemini enviará el audio a Google para transcribirlo.")
    else:
        provider = get_provider(model, args.language)
        print_state("info", "Transcripción local. El audio se queda en este equipo.")

    console.print(
        f"| Proveedor: {style_provider(provider.name)} | Modelos: {', '.join(provider.available_models())}",
        style=STYLE_DEFAULT,
    )
    input_dir, output_dir = Path(args.input), Path(args.output)
    input_dir.mkdir(parents=True, exist_ok=True)
    output_dir.mkdir(parents=True, exist_ok=True)
    try:
        provider.initialize()
        console.print(f"| Proveedor inicializado: {style_provider(provider.name)}", style=STYLE_SUCCESS)
        console.print(f"| Modelo activo: {style_provider(provider.current_model(), provider.name)}",
                      style=STYLE_DEFAULT)
        transcriber = Transcriber(provider=provider, input_dir=input_dir, output_dir=output_dir)
        failed_count = transcriber.process_files(prompt=args.prompt)
    except (ValueError, RuntimeError, OSError) as error:
        print_state("error", error)
        return 1
    finally:
        provider.close()
    console.print("\n| Finalizado\n", style=STYLE_INFO)
    return 1 if failed_count else 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except KeyboardInterrupt:
        console.print("\n| Interrumpido por el usuario.\n", style=STYLE_INFO)
        raise SystemExit(130)
    except Exception as e:
        print_state("error", f"Error crítico: {e}")
        if os.getenv("SPEECH_TO_TEXT_DEBUG") == "1":
            traceback.print_exc()
        raise SystemExit(1)
