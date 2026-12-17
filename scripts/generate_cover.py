"""Portada de cada episodio: ilustración generada con IA y el título encima.

Gratis por defecto: Gemini (nivel gratuito, clave GEMINI_TTS_API_KEY) lee el
episodio y escribe la idea de la imagen, y FLUX.1 schnell en Cloudflare Workers AI
(plan gratuito, 10.000 neuronas por día; una portada usa unas 100) la dibuja.
La generación de imágenes de Gemini no tiene nivel gratuito: solo se usa si se
carga a propósito el secret GEMINI_API_KEY de un proyecto con facturación.
Si todo falla, arma una portada de plantilla, así el episodio nunca queda sin imagen.
"""

import base64
import hashlib
import io
import json
import os
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
FONT = ROOT / "assets" / "fonts" / "ArchivoBlack.ttf"
SIZE = 1400
MARGIN = 96
YELLOW = (242, 183, 5)

# Nunca se usa GOOGLE_TTS_API_KEY acá: ese proyecto tiene facturación y Gemini cobraría.
KEY = os.environ.get("GEMINI_API_KEY", "").strip()
IMAGE_MODEL = os.environ.get("IMAGE_MODEL", "").strip() or "gemini-2.5-flash-image"
TEXT_KEY = os.environ.get("GEMINI_TTS_API_KEY", "").strip()
TEXT_MODEL = os.environ.get("GEMINI_TEXT_MODEL", "").strip() or "gemini-flash-latest"
CF_ACCOUNT = os.environ.get("CLOUDFLARE_ACCOUNT_ID", "").strip()
CF_TOKEN = os.environ.get("CLOUDFLARE_API_TOKEN", "").strip()
CF_MODEL = os.environ.get("CLOUDFLARE_IMAGE_MODEL", "").strip() or "@cf/black-forest-labs/flux-1-schnell"

PALETTES = [
    ((18, 32, 47), (31, 86, 115)),
    ((40, 22, 58), (122, 52, 98)),
    ((14, 46, 38), (36, 120, 92)),
    ((58, 30, 18), (166, 84, 38)),
    ((22, 26, 60), (66, 82, 168)),
    ((52, 18, 24), (150, 44, 56)),
]

PROMPT = """Create a square editorial illustration to be used as the cover art of a podcast episode.

Episode title: {title}
Episode summary: {description}
Topic: {topic}

Style: modern, vivid editorial illustration with rich colors, soft lighting and bold simple shapes; one clear, recognizable central subject that represents the topic; uncluttered background. Keep the bottom third of the image calm and fairly dark, because the title will be overlaid there.
Strictly no text, letters, numbers, captions, logos, watermarks, trademarks or copyrighted characters anywhere in the image."""


SCENE_PROMPT = """You write prompts for an image generator. Read this podcast episode (in Spanish) and describe, in English and in at most 80 words, one striking illustration for its cover art: a single clear central subject that shows what the episode is about, the setting, the colors and the lighting. Modern vivid editorial illustration style, uncluttered background, the bottom third calm and fairly dark. No text, letters, numbers, logos or real people's faces. Reply with the description only.

Title: {title}
Summary: {description}
Topic: {topic}

Start of the episode:
{start}"""


def post_json(url: str, payload: dict, headers: dict, timeout: int = 180) -> dict:
    request = urllib.request.Request(
        url, data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json", **headers},
    )
    for attempt in range(3):
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                return json.load(response)
        except urllib.error.HTTPError as error:
            detail = error.read().decode()[:400]
            if (error.code < 500 and error.code != 429) or attempt == 2:
                raise RuntimeError(f"HTTP {error.code}: {detail}") from error
        except (urllib.error.URLError, TimeoutError):
            if attempt == 2:
                raise
        time.sleep(10 * (attempt + 1))
    raise RuntimeError("sin respuesta")


def scene_description(episode: dict) -> str:
    """Gemini (texto, nivel gratuito) lee el episodio y escribe qué dibujar."""
    prompt = SCENE_PROMPT.format(
        title=episode.get("title", ""), description=episode.get("description", ""),
        topic=episode.get("topic", ""), start=episode.get("body", "")[:3000],
    )
    data = post_json(
        f"https://generativelanguage.googleapis.com/v1beta/models/{TEXT_MODEL}:generateContent",
        {"contents": [{"parts": [{"text": prompt}]}]},
        {"x-goog-api-key": TEXT_KEY}, timeout=120,
    )
    text = " ".join(
        part.get("text", "")
        for candidate in data.get("candidates", [])
        for part in candidate.get("content", {}).get("parts", [])
    ).strip()
    if len(text) < 20:
        raise RuntimeError(f"Gemini no devolvió una descripción: {json.dumps(data)[:300]}")
    return text[:1500]


def fallback_scene(episode: dict) -> str:
    return (f"Editorial illustration about {episode.get('topic', '')}. "
            f"{episode.get('description', '')} "
            "Single clear central subject, vivid colors, soft lighting, uncluttered background, "
            "dark calm bottom third. No text, letters or logos.")


def flux_illustration(scene: str, seed: int) -> Image.Image:
    """FLUX.1 schnell en Cloudflare Workers AI (plan gratuito)."""
    data = post_json(
        f"https://api.cloudflare.com/client/v4/accounts/{CF_ACCOUNT}/ai/run/{CF_MODEL}",
        {"prompt": (scene[:1900] + " Pure illustration with no text, letters, words or captions anywhere."), "steps": 8},
        {"Authorization": f"Bearer {CF_TOKEN}"},
    )
    image = (data.get("result") or {}).get("image") or data.get("image")
    if not image:
        raise RuntimeError(f"Cloudflare no devolvió imagen: {json.dumps(data)[:300]}")
    return Image.open(io.BytesIO(base64.b64decode(image))).convert("RGB")


def font(size: int) -> ImageFont.FreeTypeFont:
    try:
        return ImageFont.truetype(str(FONT), size)
    except OSError:
        return ImageFont.truetype("DejaVuSans-Bold.ttf", size)


def gemini_illustration(episode: dict) -> Image.Image:
    prompt = PROMPT.format(
        title=episode.get("title", ""),
        description=episode.get("description", ""),
        topic=episode.get("topic", ""),
    )
    payload = json.dumps({
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {
            "responseModalities": ["TEXT", "IMAGE"],
            "imageConfig": {"aspectRatio": "1:1"},
        },
    }).encode("utf-8")
    url = (f"https://generativelanguage.googleapis.com/v1beta/models/"
           f"{IMAGE_MODEL}:generateContent?key={KEY}")
    request = urllib.request.Request(url, data=payload, headers={"Content-Type": "application/json"})
    for attempt in range(3):
        try:
            with urllib.request.urlopen(request, timeout=180) as response:
                data = json.load(response)
            break
        except urllib.error.HTTPError as error:
            detail = error.read().decode()[:400]
            if (error.code < 500 and error.code != 429) or attempt == 2:
                raise RuntimeError(f"Gemini HTTP {error.code}: {detail}") from error
        time.sleep(10 * (attempt + 1))
    for candidate in data.get("candidates", []):
        for part in candidate.get("content", {}).get("parts", []):
            inline = part.get("inlineData") or part.get("inline_data")
            if inline and inline.get("data"):
                return Image.open(io.BytesIO(base64.b64decode(inline["data"]))).convert("RGB")
    raise RuntimeError(f"Gemini no devolvió imagen: {json.dumps(data)[:400]}")


def template_background(episode: dict) -> Image.Image:
    seed = hashlib.md5((episode.get("topic") or episode.get("title", "")).encode()).digest()[0]
    top, bottom = PALETTES[seed % len(PALETTES)]
    image = Image.new("RGB", (SIZE, SIZE))
    draw = ImageDraw.Draw(image)
    for y in range(SIZE):
        t = y / SIZE
        draw.line([(0, y), (SIZE, y)], fill=tuple(round(a + (b - a) * t) for a, b in zip(top, bottom)))
    # Un "20" grande y tenue como marca de agua de la serie, en la mitad de arriba.
    mark = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
    ImageDraw.Draw(mark).text((SIZE - 70, 60), "20", font=font(560), anchor="ra",
                              fill=(255, 255, 255, 22))
    return Image.alpha_composite(image.convert("RGBA"), mark).convert("RGB")


def square(image: Image.Image) -> Image.Image:
    side = min(image.size)
    left, top = (image.width - side) // 2, (image.height - side) // 2
    return image.crop((left, top, left + side, top + side)).resize((SIZE, SIZE), Image.LANCZOS)


def wrap(draw: ImageDraw.ImageDraw, text: str, typeface, width: int) -> list[str]:
    lines, current = [], ""
    for word in text.split():
        candidate = f"{current} {word}".strip()
        if draw.textlength(candidate, font=typeface) <= width or not current:
            current = candidate
        else:
            lines.append(current)
            current = word
    if current:
        lines.append(current)
    return lines


def layout_title(draw: ImageDraw.ImageDraw, title: str):
    """Elige el tamaño más grande que entre en 3 líneas (o 4 si no hay forma)."""
    width = SIZE - 2 * MARGIN
    for max_lines in (3, 4):
        for size in range(100, 54, -4):
            typeface = font(size)
            lines = wrap(draw, title, typeface, width)
            if len(lines) <= max_lines and all(draw.textlength(l, font=typeface) <= width for l in lines):
                return typeface, size, lines
    return typeface, size, lines


def compose(background: Image.Image, episode: dict) -> Image.Image:
    image = square(background).convert("RGBA")
    draw = ImageDraw.Draw(image)
    typeface, size, lines = layout_title(draw, episode.get("title", "").strip())
    line_height = int(size * 1.12)
    text_top = SIZE - MARGIN - line_height * len(lines)
    label_top = text_top - 92

    # Degradé oscuro que arranca un poco arriba del texto, para que siempre se lea.
    start = max(0, label_top - 240)
    shade = Image.new("L", (1, SIZE))
    for y in range(SIZE):
        t = 0 if y < start else (y - start) / (SIZE - start)
        shade.putpixel((0, y), int(225 * min(1, t * 1.6) ** 1.2))
    overlay = Image.new("RGBA", (SIZE, SIZE), (8, 12, 20, 255))
    overlay.putalpha(shade.resize((SIZE, SIZE)))
    image = Image.alpha_composite(image, overlay)

    draw = ImageDraw.Draw(image)
    draw.rectangle([MARGIN, label_top, MARGIN + 64, label_top + 8], fill=YELLOW)
    draw.text((MARGIN, label_top + 26), episode.get("show_label") or "VEINTE MINUTOS", font=font(38), fill=YELLOW)
    y = text_top
    for line in lines:
        draw.text((MARGIN, y), line, font=typeface, fill=(255, 255, 255))
        y += line_height
    return image.convert("RGB")


def make_cover(episode: dict, out: Path) -> str:
    """Genera la portada en `out` (JPG) y devuelve qué método se usó."""
    method = "plantilla"
    background = None
    if CF_ACCOUNT and CF_TOKEN:
        idea = "idea de plantilla"
        scene = fallback_scene(episode)
        if TEXT_KEY:
            try:
                scene = scene_description(episode)
                idea = f"idea de Gemini ({TEXT_MODEL})"
            except Exception as error:  # noqa: BLE001
                print(f"::warning::Gemini no escribió la idea de la portada: {str(error).replace(chr(10), ' ')}", file=sys.stderr)
        print(f"Idea de la portada: {scene}", file=sys.stderr)
        seed = int(hashlib.md5(episode.get("slug", "").encode()).hexdigest()[:7], 16)
        try:
            background = flux_illustration(scene, seed)
            method = f"Cloudflare {CF_MODEL.rsplit('/', 1)[-1]}, {idea}"
        except Exception as error:  # noqa: BLE001
            print(f"::warning::Portada con Cloudflare falló: {str(error).replace(chr(10), ' ')}", file=sys.stderr)
    if background is None and KEY:
        try:
            background = gemini_illustration(episode)
            method = f"Gemini ({IMAGE_MODEL})"
        except Exception as error:  # noqa: BLE001
            print(f"::warning::Portada con IA falló, uso plantilla: {str(error).replace(chr(10), ' ')}", file=sys.stderr)
    if background is None:
        background = template_background(episode)
    compose(background, episode).save(out, "JPEG", quality=88, optimize=True)
    return method


if __name__ == "__main__":
    # Uso: python scripts/generate_cover.py episodes/<archivo>.md salida.jpg
    #      python scripts/generate_cover.py trail/episodes/<archivo>.md salida.jpg
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from generate_audio import parse_episode
    from shows import SHOWS

    source = Path(sys.argv[1])
    show = next((s for s in SHOWS[1:] if source.as_posix().startswith(s["episodes_dir"] + "/")), SHOWS[0])
    print(make_cover(parse_episode(source, show), Path(sys.argv[2])))
