"""Genera el feed (RSS de podcast) e index.html de cada podcast a partir de sus releases.

Veinte Minutos (releases ep-*) va en la raíz de GitHub Pages y 20 minutos de trail
(releases trail-*) en trail/. Se arman los dos en cada corrida, porque cada
publicación reemplaza el sitio completo.
"""

import json
import os
import shutil
import subprocess
import sys
from datetime import datetime
from email.utils import format_datetime
from html import escape
from pathlib import Path
from urllib.parse import quote

sys.path.insert(0, str(Path(__file__).resolve().parent))
from shows import SHOWS  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
SITE = ROOT / "_site"

REPO = os.environ["GITHUB_REPOSITORY"]
OWNER, NAME = REPO.split("/")
SITE_URL = f"https://{OWNER}.github.io/{NAME}/"

OWNER_NAME = "Maximo"
OWNER_EMAIL = "maxie1986@gmail.com"  # Spotify manda acá el código de verificación
# El feed lleva todos los episodios, así ninguna app borra los viejos.
# Pages admite hasta 1 GB por sitio. Veinte Minutos sirve desde Pages sus últimos
# PAGES_AUDIO_MAX MP3 (unos 770 MB); 20 minutos de trail usa lo que queda hasta
# PAGES_BUDGET_MB. Los episodios que no entran se sirven desde su release.
PAGES_AUDIO_MAX = int(os.environ.get("PAGES_AUDIO_MAX") or 80)
PAGES_BUDGET_MB = int(os.environ.get("PAGES_BUDGET_MB") or 950)


def all_releases() -> list[dict]:
    result = subprocess.run(
        ["gh", "api", f"repos/{REPO}/releases", "--paginate"],
        capture_output=True, text=True, check=True,
    )
    return json.loads(result.stdout.replace("][", ","))


def releases(raw: list[dict], prefix: str = "ep-") -> list[dict]:
    items = []
    for release in raw:
        if not release["tag_name"].startswith(prefix):
            continue
        assets = [a for a in release["assets"] if a["name"].endswith(".mp3")]
        if not assets:
            continue
        covers = [a for a in release["assets"] if a["name"].endswith(".jpg")]
        try:
            notes = json.loads(release.get("body") or "{}")
        except json.JSONDecodeError:
            notes = {}
        items.append({"release": release, "asset": assets[0],
                      "cover": covers[0] if covers else None, "notes": notes})
    items.sort(key=lambda i: i["release"]["published_at"], reverse=True)
    return items


def hms(seconds: int) -> str:
    return f"{seconds // 3600:02d}:{seconds % 3600 // 60:02d}:{seconds % 60:02d}"


def item_bytes(item: dict) -> int:
    return item["asset"]["size"] + (item["cover"]["size"] if item["cover"] else 0)


def build_show(show: dict, episodes: list[dict], on_pages_count: int) -> None:
    site = SITE / show["site_dir"]
    base_url = SITE_URL + show["site_dir"]
    title, description_text = show["title"], show["description"]
    site.mkdir(parents=True, exist_ok=True)
    cover = ROOT / show["cover"]
    if cover.exists():
        shutil.copy(cover, site / "cover.png")

    # Apple Podcasts rechaza los assets de releases (se sirven como
    # application/octet-stream). Se copian los últimos PAGES_AUDIO_MAX MP3 al
    # sitio de Pages, que los sirve como audio/mpeg con soporte de rangos.
    audio_dir = site / "audio"
    audio_dir.mkdir(exist_ok=True)
    covers_dir = site / "covers"
    covers_dir.mkdir(exist_ok=True)
    entries, rows = [], []
    for index, item in enumerate(episodes):
        release, asset, notes = item["release"], item["asset"], item["notes"]
        on_pages = index < on_pages_count
        cover_url = f"{base_url}cover.png"
        if on_pages:
            subprocess.run(
                ["gh", "release", "download", release["tag_name"], "-R", REPO,
                 "-p", asset["name"], "-D", str(audio_dir), "--clobber"],
                check=True,
            )
            audio_url = f"{base_url}audio/{quote(asset['name'])}"
        else:
            audio_url = asset["browser_download_url"]
            if item["cover"]:
                cover_url = item["cover"]["browser_download_url"]
        if item["cover"] and on_pages:
            subprocess.run(
                ["gh", "release", "download", release["tag_name"], "-R", REPO,
                 "-p", item["cover"]["name"], "-D", str(covers_dir), "--clobber"],
                check=True,
            )
            cover_url = f"{base_url}covers/{quote(item['cover']['name'])}"
        published = datetime.fromisoformat(release["published_at"].replace("Z", "+00:00"))
        description = notes.get("description", "")
        duration = int(notes.get("duration", 0))
        item_image = (f'\n      <itunes:image href="{escape(cover_url)}"/>' if item["cover"] else "")
        entries.append(f"""    <item>
      <title>{escape(release["name"])}</title>
      <description>{escape(description)}</description>
      <guid isPermaLink="false">{escape(release["tag_name"])}</guid>
      <pubDate>{format_datetime(published)}</pubDate>
      <enclosure url="{escape(audio_url)}" length="{asset["size"]}" type="audio/mpeg"/>
      <itunes:duration>{hms(duration)}</itunes:duration>{item_image}
      <itunes:explicit>false</itunes:explicit>
    </item>""")
        rows.append(
            f'<li><img src="{escape(cover_url)}" alt="" loading="lazy">'
            f'<strong>{escape(release["name"])}</strong> '
            f'<span>{published:%d/%m/%Y} · {duration // 60} min</span>'
            f'<p>{escape(description)}</p>'
            f'<audio controls preload="none" src="{escape(audio_url)}"></audio></li>'
        )

    if show["subcategory"]:
        category = (f'<itunes:category text="{escape(show["category"])}">\n'
                    f'      <itunes:category text="{escape(show["subcategory"])}"/>\n'
                    f'    </itunes:category>')
    else:
        category = f'<itunes:category text="{escape(show["category"])}"/>'
    feed = f"""<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0" xmlns:itunes="http://www.itunes.com/dtds/podcast-1.0.dtd" xmlns:atom="http://www.w3.org/2005/Atom">
  <channel>
    <title>{escape(title)}</title>
    <link>{base_url}</link>
    <atom:link href="{base_url}feed.xml" rel="self" type="application/rss+xml"/>
    <description>{escape(description_text)}</description>
    <language>es-ar</language>
    <itunes:author>{escape(title)}</itunes:author>
    <itunes:owner>
      <itunes:name>{escape(OWNER_NAME)}</itunes:name>
      <itunes:email>{escape(OWNER_EMAIL)}</itunes:email>
    </itunes:owner>
    <itunes:type>episodic</itunes:type>
    <itunes:image href="{base_url}cover.png"/>
    {category}
    <itunes:explicit>false</itunes:explicit>
{chr(10).join(entries)}
  </channel>
</rss>
"""
    (site / "feed.xml").write_text(feed, encoding="utf-8")

    page = f"""<!doctype html>
<html lang="es"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{escape(title)}</title>
<link rel="alternate" type="application/rss+xml" href="feed.xml">
<style>
body{{font-family:system-ui,sans-serif;max-width:680px;margin:0 auto;padding:24px 16px;line-height:1.5}}
ul{{list-style:none;padding:0}} li{{padding:16px 0;border-bottom:1px solid #ddd}}
span{{color:#666;font-size:.9em}} li img{{width:120px;height:120px;float:right;margin:0 0 8px 12px;border-radius:8px}} li::after{{content:"";display:block;clear:both}} audio{{width:100%}} code{{word-break:break-all}}
</style></head><body>
<h1>{escape(title)}</h1><p>{escape(description_text)}</p>
<p>Feed para tu app de podcasts: <code>{base_url}feed.xml</code></p>
<ul>{"".join(rows)}</ul>
</body></html>
"""
    (site / "index.html").write_text(page, encoding="utf-8")
    print(f"{title}: feed con {len(episodes)} episodios, {min(on_pages_count, len(episodes))} servidos desde Pages.")


def build() -> None:
    SITE.mkdir(exist_ok=True)
    raw = all_releases()
    budget = PAGES_BUDGET_MB * 1024 * 1024
    for position, show in enumerate(SHOWS):
        episodes = releases(raw, show["tag_prefix"])
        if position == 0:
            count = min(PAGES_AUDIO_MAX, len(episodes))
        else:
            count = 0
            while count < len(episodes) and item_bytes(episodes[count]) <= budget:
                budget -= item_bytes(episodes[count])
                count += 1
        if position == 0:
            budget -= sum(item_bytes(i) for i in episodes[:count])
            # Se reserva lo que va a ocupar Veinte Minutos cuando llegue a PAGES_AUDIO_MAX,
            # así el otro podcast no le quita lugar más adelante.
            if episodes and count < PAGES_AUDIO_MAX:
                budget -= (PAGES_AUDIO_MAX - count) * max(item_bytes(i) for i in episodes)
        build_show(show, episodes, count)


if __name__ == "__main__":
    build()
