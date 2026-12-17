"""Convierte a MP3 cada episodio de episodes/*.md que todavía no tenga release.

Cada episodio se publica como un GitHub Release con tag ep-<nombre-del-archivo>
y el MP3 adjunto. Orden de motores: Gemini TTS (si hay GEMINI_TTS_API_KEY),
Google Cloud TTS Chirp 3 (si hay GOOGLE_TTS_API_KEY) y, al final, edge-tts.
"""

import asyncio
import base64
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from shows import SHOWS, gemini_key  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
EPISODES_DIR = ROOT / "episodes"

EDGE_VOICE = os.environ.get("EDGE_VOICE", "es-AR-TomasNeural")
EDGE_RATE = os.environ.get("EDGE_RATE", "+0%")
GOOGLE_KEY = os.environ.get("GOOGLE_TTS_API_KEY", "").strip()
GOOGLE_VOICE = os.environ.get("GOOGLE_VOICE", "es-US-Chirp3-HD-Charon")

# Gemini TTS: usar una clave de Google AI Studio de un proyecto SIN facturación,
# así queda en el nivel gratuito y nunca cobra. No se reutiliza GOOGLE_TTS_API_KEY
# a propósito: ese proyecto tiene facturación (Cloud TTS la exige) y ahí Gemini cobra.
GEMINI_KEY = os.environ.get("GEMINI_TTS_API_KEY", "").strip()
GEMINI_MODEL = os.environ.get("GEMINI_TTS_MODEL", "").strip() or "gemini-3.8-flash-tts"
GEMINI_VOICE = os.environ.get("GEMINI_VOICE", "").strip() or "es-419-tutor-11"
# Cada episodio sale con una voz al azar de esta lista (siempre la misma para el
# mismo episodio, por si se regenera). Con GEMINI_VOICE cargada como variable, la voz es fija.
GEMINI_VOICES = [v.strip() for v in (
    os.environ.get("GEMINI_VOICES", "").strip()
    or "es-419-tutor-11,es-419-training-2,es-419-podcaster-12,es-419-advisor-10,Charon"
).split(",") if v.strip()]
GEMINI_STYLE = os.environ.get("GEMINI_STYLE", "").strip() or (
    "Conductor de un podcast de divulgación: cálido, cercano y relajado, "
    "como contándole algo interesante a un amigo que va manejando. "
    "Ritmo tranquilo, con pausas naturales y entonación variada."
)
GEMINI_CHUNK_CHARS = int(os.environ.get("GEMINI_CHUNK_CHARS", "4500"))
# El nivel gratuito permite pocos pedidos por minuto: se espera entre pedidos.
GEMINI_GAP_SECONDS = int(os.environ.get("GEMINI_GAP_SECONDS", "65"))


def parse_episode(path: Path, show: dict = None) -> dict:
    raw = path.read_text(encoding="utf-8")
    meta, body = {}, raw
    match = re.match(r"^---\n(.*?)\n---\n(.*)$", raw, re.S)
    if match:
        for line in match.group(1).splitlines():
            if ":" in line:
                key, value = line.split(":", 1)
                meta[key.strip()] = value.strip().strip('"')
        body = match.group(2)
    show = show or SHOWS[0]
    meta["slug"] = path.stem
    meta["tag"] = f"{show['tag_prefix']}{path.stem}"
    meta["body"] = body
    meta["show_label"] = show["label"]
    return meta


def to_speech_text(markdown: str) -> str:
    """Quita la sintaxis markdown y deja pausas entre secciones."""
    lines = []
    for line in markdown.splitlines():
        line = line.strip()
        if not line:
            lines.append("")
            continue
        line = re.sub(r"^#+\s*", "", line)
        line = re.sub(r"^[-*]\s+", "", line)
        line = re.sub(r"\*\*|__|\*|_|`", "", line)
        line = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", line)
        if not re.search(r"[.!?:…]$", line):
            line += "."
        lines.append(line)
    text = "\n".join(lines)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def release_exists(tag: str) -> bool:
    result = subprocess.run(
        ["gh", "release", "view", tag], capture_output=True, text=True
    )
    return result.returncode == 0


async def edge_synthesize(text: str, out: Path) -> None:
    import edge_tts

    communicate = edge_tts.Communicate(text, EDGE_VOICE, rate=EDGE_RATE)
    await communicate.save(str(out))


def split_sections(markdown: str) -> list[str]:
    """Separa el guion en secciones usando los encabezados markdown."""
    sections, current = [], []
    for line in markdown.splitlines():
        if line.lstrip().startswith("#") and current:
            sections.append("\n".join(current))
            current = []
        current.append(line)
    if current:
        sections.append("\n".join(current))
    return [t for t in (to_speech_text(sec) for sec in sections) if t]


def chunk_text(text: str, limit: int = 4500) -> list[str]:
    """La API acepta hasta 5000 bytes por pedido: se parte por párrafos."""
    chunks, current = [], ""
    for paragraph in text.split("\n\n"):
        candidate = f"{current}\n\n{paragraph}".strip()
        if len(candidate.encode("utf-8")) > limit and current:
            chunks.append(current)
            current = paragraph
        else:
            current = candidate
    if current:
        chunks.append(current)
    return chunks


def google_request(text: str, out: Path) -> None:
    language = "-".join(GOOGLE_VOICE.split("-")[:2])
    payload = json.dumps({
        "input": {"text": text},
        "voice": {"languageCode": language, "name": GOOGLE_VOICE},
        "audioConfig": {"audioEncoding": "LINEAR16", "sampleRateHertz": 24000},
    }).encode("utf-8")
    request = urllib.request.Request(
        f"https://texttospeech.googleapis.com/v1/text:synthesize?key={GOOGLE_KEY}",
        data=payload, headers={"Content-Type": "application/json"},
    )
    for attempt in range(3):
        try:
            with urllib.request.urlopen(request, timeout=180) as response:
                out.write_bytes(base64.b64decode(json.load(response)["audioContent"]))
            return
        except urllib.error.HTTPError as error:
            detail = error.read().decode()[:400]
            if error.code < 500 and error.code != 429 or attempt == 2:
                raise RuntimeError(f"Google TTS HTTP {error.code}: {detail}") from error
        except urllib.error.URLError:
            if attempt == 2:
                raise
        time.sleep(5 * (attempt + 1))


def google_synthesize(markdown: str, out: Path) -> None:
    """Sintetiza por secciones y las une con silencios para marcar el cambio de tema."""
    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)
        silence = {}
        for name, seconds in (("pausa_corta", 0.35), ("pausa_larga", 1.2)):
            silence[name] = tmp_path / f"{name}.wav"
            subprocess.run(
                ["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi",
                 "-i", "anullsrc=r=24000:cl=mono", "-t", str(seconds),
                 "-c:a", "pcm_s16le", str(silence[name])],
                check=True,
            )
        parts = []
        for s_index, section in enumerate(split_sections(markdown)):
            if s_index:
                parts.append(silence["pausa_larga"])
            for c_index, chunk in enumerate(chunk_text(section)):
                if c_index:
                    parts.append(silence["pausa_corta"])
                part = tmp_path / f"{s_index:03d}_{c_index:02d}.wav"
                google_request(chunk, part)
                parts.append(part)
        listing = tmp_path / "list.txt"
        listing.write_text("".join(f"file '{p}'\n" for p in parts))
        subprocess.run(
            ["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0",
             "-i", str(listing), "-ac", "1", "-codec:a", "libmp3lame", "-b:a", "64k",
             str(out)],
            check=True,
        )


def group_for_gemini(markdown: str, limit: int = GEMINI_CHUNK_CHARS) -> list[str]:
    """Junta secciones en bloques de hasta `limit` caracteres (pocos pedidos por día)."""
    blocks, current = [], ""
    for section in split_sections(markdown):
        pieces = chunk_text(section, limit) if len(section) > limit else [section]
        for piece in pieces:
            candidate = f"{current}\n\n{piece}".strip()
            if len(candidate) > limit and current:
                blocks.append(current)
                current = piece
            else:
                current = candidate
    if current:
        blocks.append(current)
    return blocks


def _uses_generate_content(model: str) -> bool:
    """Los modelos viejos (2.5 y 3.1 preview) usan generateContent; los nuevos, Interactions."""
    return model.startswith(("gemini-2.5", "gemini-3.1"))


def _gemini_payload(text: str, voice: str, style: str, model: str) -> tuple[str, dict]:
    base = "https://generativelanguage.googleapis.com/v1beta"
    if _uses_generate_content(model):
        prompt = f"{style}\n\nLeé el siguiente texto en español:\n\n{text}" if style else text
        return f"{base}/models/{model}:generateContent", {
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {
                "responseModalities": ["AUDIO"],
                "speechConfig": {"voiceConfig": {"prebuiltVoiceConfig": {"voiceName": voice}}},
            },
        }
    annotations = [{"type": "speech_metadata", "style": style}] if style else []
    return f"{base}/interactions", {
        "model": model,
        "input": [{
            "type": "user_input",
            "content": [{"type": "text", "text": text, "annotations": annotations}],
        }],
        "response_format": {"type": "audio", "mime_type": "audio/l16", "sample_rate": 24000},
        "generation_config": {"speech_config": [{"voice": voice}]},
    }


def _extract_audio(body: dict) -> bytes:
    """Busca el audio en base64 tanto en la respuesta de Interactions como en la de generateContent."""
    chunks = []
    for step in body.get("steps", []) or []:
        for item in step.get("content", []) or []:
            mime = str(item.get("mime_type") or item.get("mimeType") or "")
            if item.get("data") and (item.get("type") == "audio" or mime.startswith("audio")):
                chunks.append(base64.b64decode(item["data"]))
    for candidate in body.get("candidates", []) or []:
        for part in (candidate.get("content") or {}).get("parts", []) or []:
            inline = part.get("inlineData") or part.get("inline_data") or {}
            if inline.get("data"):
                chunks.append(base64.b64decode(inline["data"]))
    if not chunks:
        raise RuntimeError(f"Gemini no devolvió audio. Claves de la respuesta: {list(body)[:10]}")
    return b"".join(chunks)


def _save_as_wav(audio: bytes, out: Path) -> None:
    """Gemini devuelve PCM 16 bits 24 kHz mono (o un WAV ya armado): se normaliza a WAV."""
    if audio[:4] == b"RIFF":
        raw = out.with_suffix(".src.wav")
        raw.write_bytes(audio)
        cmd = ["ffmpeg", "-y", "-loglevel", "error", "-i", str(raw)]
    else:
        raw = out.with_suffix(".pcm")
        raw.write_bytes(audio)
        cmd = ["ffmpeg", "-y", "-loglevel", "error", "-f", "s16le", "-ar", "24000",
               "-ac", "1", "-i", str(raw)]
    subprocess.run(cmd + ["-ar", "24000", "-ac", "1", "-c:a", "pcm_s16le", str(out)], check=True)
    raw.unlink(missing_ok=True)


class GeminiDailyQuota(RuntimeError):
    """Se terminó la cuota gratuita del día: no tiene sentido reintentar."""


def gemini_request(text: str, out: Path, voice: str = None, style: str = None,
                   model: str = None, key: str = None) -> None:
    voice, model = voice or GEMINI_VOICE, model or GEMINI_MODEL
    style = GEMINI_STYLE if style is None else style
    url, payload = _gemini_payload(text, voice, style, model)
    request = urllib.request.Request(
        url, data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json", "x-goog-api-key": key or GEMINI_KEY},
    )
    for attempt in range(4):
        try:
            with urllib.request.urlopen(request, timeout=600) as response:
                _save_as_wav(_extract_audio(json.load(response)), out)
            # Control de calidad: el audio no puede ser mucho más corto ni más largo que el texto.
            seconds = duration_seconds(out)
            if not len(text) / 30 <= seconds <= len(text) / 7:
                raise RuntimeError(f"duración sospechosa: {seconds} s para {len(text)} caracteres")
            return
        except urllib.error.HTTPError as error:
            full = error.read().decode()
            detail = full[:600]
            if error.code == 429 and "PerDay" in full:
                raise GeminiDailyQuota(f"Gemini sin cuota diaria: {detail}") from error
            if (error.code < 500 and error.code != 429) or attempt == 3:
                raise RuntimeError(f"Gemini TTS HTTP {error.code}: {detail}") from error
            wait = re.search(r'"retryDelay":\s*"(\d+)', full)
            time.sleep(int(wait.group(1)) + 5 if wait else 30 * (attempt + 1))
        except (urllib.error.URLError, RuntimeError) as error:
            if attempt == 3:
                raise
            print(f"::warning::Gemini TTS reintento {attempt + 1}: {error}")
            time.sleep(30 * (attempt + 1))


def pick_voice(slug: str, episodes_dir: Path = EPISODES_DIR) -> str:
    """Voz al azar por episodio, distinta de la del episodio anterior.

    Es determinística (sale de los nombres de los episodios), así que un episodio
    regenerado mantiene su voz. Con la variable GEMINI_VOICE cargada, la voz es fija.
    """
    if os.environ.get("GEMINI_VOICE", "").strip() or not GEMINI_VOICES:
        return GEMINI_VOICE
    import random

    slugs = sorted({p.stem for p in episodes_dir.glob("*.md")} | {slug})
    previous = None
    for current in slugs[: slugs.index(slug) + 1]:
        options = [v for v in GEMINI_VOICES if v != previous] or GEMINI_VOICES
        previous = random.Random(current).choice(options)
    return previous


def gemini_synthesize(markdown: str, out: Path, voice: str = None, key: str = None) -> None:
    """Sintetiza en pocos bloques grandes (cuota diaria chica) y los une con pausas."""
    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)
        pause = tmp_path / "pausa.wav"
        subprocess.run(
            ["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi",
             "-i", "anullsrc=r=24000:cl=mono", "-t", "1.0",
             "-c:a", "pcm_s16le", str(pause)],
            check=True,
        )
        blocks = group_for_gemini(markdown)
        voice = voice or GEMINI_VOICE
        print(f"Gemini TTS: {len(blocks)} pedidos ({GEMINI_MODEL}, voz {voice})")
        parts = []
        for index, block in enumerate(blocks):
            if index:
                time.sleep(GEMINI_GAP_SECONDS)
                parts.append(pause)
            part = tmp_path / f"{index:03d}.wav"
            gemini_request(block, part, voice=voice, key=key)
            parts.append(part)
        listing = tmp_path / "list.txt"
        listing.write_text("".join(f"file '{p}'\n" for p in parts))
        subprocess.run(
            ["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0",
             "-i", str(listing), "-ac", "1", "-codec:a", "libmp3lame", "-b:a", "64k",
             str(out)],
            check=True,
        )


def synthesize(markdown: str, out: Path, slug: str = "", show: dict = None) -> str:
    """Prueba Gemini, después Chirp 3 y por último edge-tts. Un episodio usa una sola voz."""
    show = show or SHOWS[0]
    key = gemini_key(show)
    if key:
        voice = pick_voice(slug, ROOT / show["episodes_dir"])
        try:
            gemini_synthesize(markdown, out, voice, key)
            return f"Gemini TTS ({GEMINI_MODEL}, {voice})"
        except Exception as error:  # noqa: BLE001
            print(f"::warning::Gemini TTS falló, uso el respaldo: {error}")
    if GOOGLE_KEY and show["google_fallback"]:
        try:
            google_synthesize(markdown, out)
            return f"Google Cloud TTS ({GOOGLE_VOICE})"
        except Exception as error:  # noqa: BLE001
            print(f"::warning::Google TTS falló, uso edge-tts: {error}")
    asyncio.run(edge_synthesize(to_speech_text(markdown), out))
    if not out.exists() or out.stat().st_size < 10_000:
        raise RuntimeError("edge-tts devolvió un archivo vacío")
    return f"edge-tts ({EDGE_VOICE})"


def duration_seconds(path: Path) -> int:
    result = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "default=nw=1:nk=1", str(path)],
        capture_output=True, text=True, check=True,
    )
    return round(float(result.stdout.strip()))


def main() -> None:
    from generate_cover import make_cover

    # Veinte Minutos va primero: así usa la cuota gratis de Gemini antes que el otro.
    pending = [
        (show, parse_episode(p, show))
        for show in SHOWS
        for p in sorted((ROOT / show["episodes_dir"]).glob("*.md"))
        if not release_exists(f"{show['tag_prefix']}{p.stem}")
    ]
    if not pending:
        print("No hay episodios nuevos.")
        return

    out_dir = ROOT / "build"
    out_dir.mkdir(exist_ok=True)
    for show, episode in pending:
        mp3 = out_dir / f"{episode['slug']}.mp3"
        engine = synthesize(episode["body"], mp3, episode["slug"], show)
        seconds = duration_seconds(mp3)
        # La portada nunca debe frenar la publicación del episodio.
        cover = out_dir / f"{episode['slug']}.jpg"
        try:
            cover_method = make_cover(episode, cover)
            cover_files = [str(cover)]
        except Exception as error:  # noqa: BLE001
            print(f"::warning::No se pudo generar la portada: {error}")
            cover_method, cover_files = "sin portada", []
        notes = json.dumps({
            "description": episode.get("description", ""),
            "topic": episode.get("topic", ""),
            "date": episode.get("date", ""),
            "duration": seconds,
            "engine": engine,
            "cover": cover_method,
        }, ensure_ascii=False)
        subprocess.run(
            ["gh", "release", "create", episode["tag"], str(mp3), *cover_files,
             "--title", episode.get("title", episode["slug"]),
             "--notes", notes, "--latest" if show["latest_release"] else "--latest=false"],
            check=True,
        )
        print(f"Publicado {episode['tag']}: {seconds // 60} min, {engine}, portada: {cover_method}")


if __name__ == "__main__":
    main()
