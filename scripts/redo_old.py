"""Rehace la portada o el audio de episodios viejos de Veinte Minutos.

Uso:
  python scripts/redo_old.py portadas [cantidad]
  python scripts/redo_old.py audio [cantidad]

- portadas: a los episodios sin portada de Cloudflare les genera una (idea de Gemini,
  dibujo de FLUX en Cloudflare) y la sube al release, reemplazando la plantilla.
- audio: rehace con Gemini TTS el MP3 de los episodios que no salieron con Gemini,
  primero los de edge-tts. Mantiene el guion y usa la voz al azar del episodio.
  Si Gemini falla o se queda sin cuota, no toca nada: nunca cae a Chirp 3 ni a edge-tts.

El episodio diario siempre tiene prioridad sobre la cuota gratis de Gemini:
- el audio se rehace solo si el podcast de trail tiene su propia clave (GEMINI_TRAIL_API_KEY),
  porque si no, la cuota de la clave principal ya la usan los dos episodios diarios;
- en la corrida programada, solo después de que salió el episodio del día y antes de que
  la cuota se renueve (medianoche del Pacífico), así usa lo que sobró de ese día.
Imprime "CAMBIOS" si cambió algún release, para que el workflow vuelva a armar el feed.
"""

import json
import os
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from generate_audio import (  # noqa: E402
    GEMINI_MODEL, duration_seconds, gemini_synthesize, parse_episode, pick_voice,
)
from shows import SHOWS, gemini_key  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
REPO = os.environ["GITHUB_REPOSITORY"]
SHOW = SHOWS[0]
OUT = ROOT / "build" / "redo"
COVER_GAP_SECONDS = int(os.environ.get("COVER_GAP_SECONDS", "10"))


def gh(*args: str, capture: bool = False) -> str:
    result = subprocess.run(["gh", *args], check=True, text=True,
                            capture_output=capture)
    return result.stdout if capture else ""


def releases() -> list[dict]:
    raw = gh("api", f"repos/{REPO}/releases?per_page=100", "--paginate", capture=True)
    items = []
    for release in json.loads(raw.replace("][", ",")):
        if not release["tag_name"].startswith(SHOW["tag_prefix"]):
            continue
        slug = release["tag_name"][len(SHOW["tag_prefix"]):]
        source = ROOT / SHOW["episodes_dir"] / f"{slug}.md"
        if not source.exists():
            continue
        try:
            notes = json.loads(release.get("body") or "{}")
        except json.JSONDecodeError:
            notes = {}
        items.append({"release": release, "slug": slug, "source": source, "notes": notes})
    items.sort(key=lambda i: i["release"]["published_at"])
    return items


def save_notes(item: dict) -> None:
    gh("api", "-X", "PATCH", f"repos/{REPO}/releases/{item['release']['id']}",
       "-f", "body=" + json.dumps(item["notes"], ensure_ascii=False))


def upload(item: dict, path: Path) -> None:
    gh("release", "upload", item["release"]["tag_name"], str(path), "-R", REPO, "--clobber")


def redo_covers(limit: int) -> int:
    from generate_cover import make_cover

    todo = [i for i in releases() if not str(i["notes"].get("cover", "")).startswith("Cloudflare")]
    print(f"Portadas pendientes: {len(todo)}; esta vez hasta {limit}.")
    done = 0
    for item in todo[:limit]:
        if done:
            time.sleep(COVER_GAP_SECONDS)
        out = OUT / f"{item['slug']}.jpg"
        method = make_cover(parse_episode(item["source"], SHOW), out)
        if not method.startswith("Cloudflare"):
            print(f"::warning::{item['slug']}: Cloudflare no dibujó la portada ({method}); sigo otro día.")
            break
        upload(item, out)
        item["notes"]["cover"] = method
        save_notes(item)
        done += 1
        print(f"Portada nueva: {item['slug']} ({method})")
    return done


def audio_allowed() -> bool:
    if not os.environ.get(SHOWS[1]["gemini_key_env"], "").strip():
        print("::notice::El podcast de trail no tiene clave propia de Gemini: no rehago audios, "
              "así no le saco cuota a los episodios diarios.")
        return False
    if os.environ.get("GITHUB_EVENT_NAME") != "schedule":
        return True
    now = datetime.now(timezone.utc)
    # La cuota se renueva a medianoche del Pacífico (08:00 UTC; 07:00 UTC en horario de verano).
    if now.hour >= 7:
        print("::notice::Ya está por renovarse la cuota: no rehago audios hoy.")
        return False
    latest = max(releases(), key=lambda i: i["release"]["published_at"], default=None)
    if not latest or datetime.fromisoformat(
            latest["release"]["published_at"].replace("Z", "+00:00")) < now - timedelta(hours=6):
        print("::notice::Todavía no salió el episodio de hoy: no rehago audios.")
        return False
    return True


def redo_audio(limit: int) -> int:
    if not audio_allowed():
        return 0
    key = gemini_key(SHOW)
    todo = [i for i in releases() if not str(i["notes"].get("engine", "")).startswith("Gemini")]
    todo.sort(key=lambda i: (not str(i["notes"].get("engine", "")).startswith("edge"),
                             i["release"]["published_at"]))
    print(f"Audios pendientes: {len(todo)}; esta vez hasta {limit}.")
    done = 0
    for item in todo[:limit]:
        assets = [a for a in item["release"]["assets"] if a["name"].endswith(".mp3")]
        if not assets:
            continue
        mp3 = OUT / assets[0]["name"]
        voice = pick_voice(item["slug"], ROOT / SHOW["episodes_dir"])
        episode = parse_episode(item["source"], SHOW)
        try:
            gemini_synthesize(episode["body"], mp3, voice, key)
        except Exception as error:  # noqa: BLE001
            print(f"::warning::{item['slug']}: Gemini no pudo ({error}); queda el audio de antes.")
            break
        upload(item, mp3)
        item["notes"]["engine"] = f"Gemini TTS ({GEMINI_MODEL}, {voice})"
        item["notes"]["duration"] = duration_seconds(mp3)
        save_notes(item)
        done += 1
        print(f"Audio nuevo: {item['slug']} ({voice}, {item['notes']['duration'] // 60} min)")
    return done


def main() -> None:
    mode = sys.argv[1] if len(sys.argv) > 1 else "audio"
    limit = int(sys.argv[2]) if len(sys.argv) > 2 and sys.argv[2] else (1 if mode == "audio" else 70)
    OUT.mkdir(parents=True, exist_ok=True)
    done = redo_covers(limit) if mode == "portadas" else redo_audio(limit)
    print(f"Listo: {done} episodios rehechos.")
    if done:
        print("CAMBIOS")


if __name__ == "__main__":
    main()
