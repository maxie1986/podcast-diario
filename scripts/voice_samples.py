"""Genera muestras cortas con varias voces para compararlas.

Toma el arranque del primer episodio, lo sintetiza con cada voz de VOICES
(Google Cloud TTS) y de GEMINI_VOICES (Gemini TTS) y sube los MP3 al release
"muestras-voces" (no afecta al feed). Con GEMINI_TTS_API_KEY además lista las
voces en español de la biblioteca de Gemini, para elegir una con acento rioplatense.
"""

import base64
import json
import os
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import generate_audio  # noqa: E402
from generate_audio import parse_episode, to_speech_text  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
KEY = os.environ.get("GOOGLE_TTS_API_KEY", "").strip()
VOICES = [v.strip() for v in os.environ.get("VOICES", "").split(",") if v.strip()]
GEMINI_VOICES = [v.strip() for v in os.environ.get("GEMINI_VOICES", "").split(",") if v.strip()]
TAG = "muestras-voces"
SAMPLE_CHARS = 1400  # unos 80 segundos de audio


def sample_text() -> str:
    episode = parse_episode(sorted((ROOT / "episodes").glob("*.md"))[0])
    text = to_speech_text(episode["body"])
    cut = text[:SAMPLE_CHARS]
    return cut[: cut.rfind(".") + 1]


def synthesize(text: str, voice: str, out: Path) -> None:
    language = "-".join(voice.split("-")[:2])
    payload = json.dumps({
        "input": {"text": text},
        "voice": {"languageCode": language, "name": voice},
        "audioConfig": {"audioEncoding": "LINEAR16"},
    }).encode("utf-8")
    request = urllib.request.Request(
        f"https://texttospeech.googleapis.com/v1/text:synthesize?key={KEY}",
        data=payload, headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(request, timeout=120) as response:
            audio = base64.b64decode(json.load(response)["audioContent"])
    except urllib.error.HTTPError as error:
        raise RuntimeError(f"{voice}: HTTP {error.code} {error.read().decode()[:600]}")
    with tempfile.NamedTemporaryFile(suffix=".wav") as wav:
        wav.write(audio)
        wav.flush()
        subprocess.run(
            ["ffmpeg", "-y", "-loglevel", "error", "-i", wav.name,
             "-codec:a", "libmp3lame", "-b:a", "96k", str(out)],
            check=True,
        )


def list_gemini_spanish_voices() -> None:
    """Muestra en el log las voces en español de la biblioteca de Gemini (si la API lo permite)."""
    query = "&".join(f"language_code={code}" for code in
                     ("es-AR", "es-419", "es-US", "es-MX", "es-ES", "es"))
    request = urllib.request.Request(
        f"https://generativelanguage.googleapis.com/v1beta/voices?{query}&page_size=100",
        headers={"x-goog-api-key": generate_audio.GEMINI_KEY},
    )
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            voices = json.load(response).get("voices", [])
    except Exception as error:  # noqa: BLE001
        print(f"::warning::No se pudieron listar las voces de Gemini: {error}")
        return
    print(f"::notice::{len(voices)} voces de Gemini en español")
    for voice in voices:
        fields = [voice.get(k) or voice.get(k.replace("_", "")) or "" for k in
                  ("id", "display_name", "language_code", "accent", "gender", "description")]
        print(" | ".join(str(f) for f in fields))


def main() -> None:
    if not KEY and not generate_audio.GEMINI_KEY:
        print("::error::Falta el secret GOOGLE_TTS_API_KEY o GEMINI_TTS_API_KEY")
        sys.exit(1)
    out_dir = ROOT / "build" / "muestras"
    out_dir.mkdir(parents=True, exist_ok=True)
    files, errors = [], []
    episode_slug = os.environ.get("EPISODE", "").strip()
    if episode_slug:
        # Prueba de punta a punta con el mismo código que usa el podcast.
        episode = parse_episode(ROOT / "episodes" / f"{episode_slug}.md")
        out = out_dir / f"prueba-{episode_slug}.mp3"
        engine = generate_audio.synthesize(episode["body"], out, episode_slug)
        minutes = generate_audio.duration_seconds(out) / 60
        print(f"::notice::{engine} - {minutes:.1f} min - {out.stat().st_size // 1024} KB")
        if engine.startswith("edge-tts"):
            errors.append("Se usó edge-tts en lugar de Google o Gemini")
        files.append(str(out))
    text = sample_text() if (VOICES or GEMINI_VOICES) and not episode_slug else ""
    if generate_audio.GEMINI_KEY and not episode_slug:
        list_gemini_spanish_voices()
    for index, voice in enumerate(GEMINI_VOICES if not episode_slug else []):
        out = out_dir / f"muestra-gemini-{voice}.mp3"
        try:
            if index:
                time.sleep(generate_audio.GEMINI_GAP_SECONDS)
            with tempfile.TemporaryDirectory() as tmp:
                wav = Path(tmp) / "muestra.wav"
                generate_audio.gemini_request(text, wav, voice=voice)
                subprocess.run(
                    ["ffmpeg", "-y", "-loglevel", "error", "-i", str(wav),
                     "-codec:a", "libmp3lame", "-b:a", "96k", str(out)],
                    check=True,
                )
            files.append(str(out))
            print(f"OK Gemini {voice}")
        except Exception as error:  # noqa: BLE001
            errors.append(f"Gemini {voice}: {error}")
            print(f"::error::Gemini {voice}: {str(error).replace(chr(10), ' ')}")
    for voice in VOICES if not episode_slug and KEY else []:
        out = out_dir / f"muestra-{voice}.mp3"
        try:
            synthesize(text, voice, out)
            files.append(str(out))
            print(f"OK {voice}")
        except Exception as error:  # noqa: BLE001
            errors.append(str(error))
            print(f"::error::{str(error).replace(chr(10), ' ')}")

    if files:
        exists = subprocess.run(["gh", "release", "view", TAG], capture_output=True).returncode == 0
        if not exists:
            subprocess.run(
                ["gh", "release", "create", TAG, "--prerelease", "--latest=false",
                 "--title", "Muestras de voces", "--notes", "Muestras para comparar voces de TTS."],
                check=True,
            )
        subprocess.run(["gh", "release", "upload", TAG, *files, "--clobber"], check=True)
    if errors:
        sys.exit(1)


if __name__ == "__main__":
    main()
