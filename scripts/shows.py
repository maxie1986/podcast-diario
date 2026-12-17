"""Los podcasts que se generan en este repo. Cada uno tiene sus guiones, sus
releases (con su propio prefijo de tag) y su propio feed en GitHub Pages."""

import os

SHOWS = [
    {
        "id": "veinte-minutos",
        "title": "Veinte Minutos",
        "label": "VEINTE MINUTOS",
        "description": (
            "Un tema distinto cada día, contado en unos veinte minutos: ciencia, tecnología, "
            "naturaleza, historia, salud, finanzas y más. Los guiones los escribe una inteligencia "
            "artificial (Claude) y la voz es sintética (Google Cloud Text-to-Speech)."
        ),
        "episodes_dir": "episodes",
        "tag_prefix": "ep-",
        "site_dir": "",  # raíz de GitHub Pages: feed.xml, index.html, audio/, covers/
        "cover": "assets/cover.png",
        "category": "Education",
        "subcategory": None,
        "gemini_key_env": "GEMINI_TTS_API_KEY",
        # Chirp 3 tiene facturación habilitada: solo lo usa este podcast, que entra solo
        # en el millón de caracteres gratis por mes.
        "google_fallback": True,
        "latest_release": True,
    },
    {
        "id": "trail",
        "title": "20 minutos de trail",
        "label": "20 MINUTOS DE TRAIL",
        "description": (
            "Un episodio por día de unos veinte minutos sobre trail y running: entrenamiento, "
            "nutrición, lesiones, técnica, equipo y carreras de Argentina y del mundo. Información "
            "general, no reemplaza a un entrenador ni a un médico. Los guiones los escribe una "
            "inteligencia artificial (Claude) y la voz es sintética (Gemini)."
        ),
        "episodes_dir": "trail/episodes",
        "tag_prefix": "trail-",
        "site_dir": "trail/",
        "cover": "assets/trail-cover.png",
        "category": "Sports",
        "subcategory": "Running",
        # Clave propia opcional (otro proyecto gratis de AI Studio, para duplicar la cuota);
        # si no está, usa la misma de Veinte Minutos.
        "gemini_key_env": "GEMINI_TRAIL_API_KEY",
        # Sin Chirp 3 de respaldo, para que nunca se pase del nivel gratuito: si Gemini
        # falla, el episodio sale con edge-tts, que no tiene costo.
        "google_fallback": False,
        "latest_release": False,
    },
]


def gemini_key(show: dict) -> str:
    return (os.environ.get(show["gemini_key_env"], "").strip()
            or os.environ.get("GEMINI_TTS_API_KEY", "").strip())


def by_id(show_id: str) -> dict:
    return next(s for s in SHOWS if s["id"] == show_id)
