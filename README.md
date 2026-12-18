# Veinte Minutos

A daily podcast, about 20 minutes long, on a different topic every day. Episodes are in Spanish.

- **Feed for podcast apps:** https://maxie1986.github.io/podcast-diario/feed.xml
- **Episode page:** https://maxie1986.github.io/podcast-diario/

## Second podcast: 20 minutos de trail

A daily episode about trail and running, built with the same engine and published in the same Action.

- **Feed:** https://maxie1986.github.io/podcast-diario/trail/feed.xml
- **Episode page:** https://maxie1986.github.io/podcast-diario/trail/
- Scripts go in `trail/episodes/` following [trail/GUIA.md](trail/GUIA.md); releases are tagged `trail-*`, so they never appear in the Veinte Minutos feed. Show settings (title, description, category, cover) live in `scripts/shows.py`.
- Same random Gemini voice per episode and the same AI cover per episode, with "20 MINUTOS DE TRAIL" over the title. Show cover: `assets/trail-cover.png`.
- **Free quota:** both podcasts share the `GEMINI_TTS_API_KEY` free tier (about 10 requests per day, about 5 per episode), and Veinte Minutos is always generated first. To give this podcast its own quota, create a key in a second Google AI Studio project, also without billing, and save it as the `GEMINI_TRAIL_API_KEY` secret.
- If Gemini fails, this podcast falls back to edge-tts, never to Chirp 3, so the two podcasts together can't go over Cloud TTS's free tier.
- GitHub Pages is shared: Veinte Minutos keeps its latest 80 MP3s there, and this podcast uses what's left up to `PAGES_BUDGET_MB` (950 MB by default). Older trail episodes point to their release asset.

## How it works

1. A scheduled task writes a script in `episodes/` following [GUIA.md](GUIA.md) and pushes it to `main`.
2. The `.github/workflows/podcast.yml` Action converts new episodes to MP3 (`scripts/generate_audio.py`) and publishes each one as an `ep-*` release.
3. The same Action rebuilds `feed.xml` and `index.html` from the releases (`scripts/build_feed.py`) and publishes them to GitHub Pages.

MP3s are stored as release assets, so the repo doesn't grow with audio files. The feed lists every episode, so apps never drop old ones. On publish, the latest 80 (`PAGES_AUDIO_MAX`, to stay under the 1 GB Pages limit) are copied to the Pages site (`audio/`) and the feed points there, because GitHub serves release assets as `application/octet-stream` and Apple Podcasts won't play them. Older episodes point to their release asset.

## Cover art

Each episode gets its own cover (`scripts/generate_cover.py`), free of charge: Gemini (free tier, the `GEMINI_TTS_API_KEY` key) reads the episode and writes a description of the illustration, and FLUX.1 schnell on Cloudflare Workers AI draws it (free plan: 10,000 neurons per day, and a cover uses about 100). The title is overlaid on top. It needs two secrets from a free Cloudflare account: `CLOUDFARE_ACCOUNT_ID` and `CLOUDFARE_API_TOKEN` (a token with the Workers AI permission; the `CLOUDFLARE_` spelling also works). Gemini's own image models have no free tier, so they are not used. If generation fails, it builds a template cover, so an episode is never left without an image. Typeface: Archivo Black (SIL Open Font License).

To test a cover without publishing anything: Actions → Prueba de portada (cover test) → Run workflow.

## Voice

Engines are tried in this order, and one episode always uses a single voice:

1. **Gemini TTS** (`GEMINI_TTS_API_KEY` secret). The most natural option: it reads with intonation and pauses guided by a style prompt. Use a key from [Google AI Studio](https://aistudio.google.com/apikey) on a project **without billing**, so it stays on the free tier and can never charge. Don't reuse the Cloud TTS key: that project has billing enabled, and Gemini would bill it. The free tier allows only a few requests per day (about 10), so an episode is sent in about 5 large blocks, one minute apart.
2. **Google Cloud TTS** with `es-US-Chirp3-HD-Charon` (`GOOGLE_TTS_API_KEY` secret; free tier of 1 million characters per month for Chirp 3 HD voices, and an episode is about 18,500 characters).
3. **[edge-tts](https://github.com/rany2/edge-tts)**, with no key.

Each episode uses a random Gemini voice from `GEMINI_VOICES`, never the same as the day before. If Gemini fails or runs out of daily quota, the whole episode falls back to Chirp 3. Voices can be changed without touching code through repo variables (Settings → Secrets and variables → Actions → Variables):

| Variable | Default | Example |
|---|---|---|
| `GEMINI_VOICES` | `es-419-tutor-11,es-419-training-2,es-419-podcaster-12,es-419-advisor-10,Charon` | any comma-separated list |
| `GEMINI_VOICE` | not set (random voice) | `es-419-tutor-11` to always use one voice |
| `GEMINI_TTS_MODEL` | `gemini-3.8-flash-tts` | `gemini-3.8-flash-lite-tts` |
| `GEMINI_STYLE` | warm, relaxed podcast host | any description of tone and pace |
| `GOOGLE_VOICE` | `es-US-Chirp3-HD-Charon` | `es-US-Chirp3-HD-Kore` |
| `EDGE_VOICE` | `es-AR-TomasNeural` | `es-AR-ElenaNeural` |
| `EDGE_RATE` | `+0%` | `+8%` |

To compare voices or test a full episode without touching the feed: Actions → Muestras de voces (voice samples) → Run workflow. With the Gemini key set, the log also lists the Spanish voices in Gemini's voice library (look for a Rioplatense accent). Each Gemini sample uses one of the day's free requests, so avoid running it many times the same day as an episode.

## Regenerating an episode

Delete the `ep-<name>` release and its tag, then run the Action manually (Actions → Generar episodio y publicar feed → Run workflow).

## Redoing old episodes

`Rehacer episodios viejos` (`scripts/redo_old.py`) gives old Veinte Minutos episodes a Cloudflare cover and a Gemini voice, for free and a little at a time. Covers: Actions → Rehacer episodios viejos → Run workflow with `modo` = `portadas`. Every day at 03:35 Tucumán it also makes up to 15 pending covers (a cover uses about 270 of Cloudflare's 10,000 free daily neurons) and redoes one episode's audio (edge-tts ones first) with whatever Gemini quota the daily episode left over. It only redoes audio when the trail podcast has its own key (`GEMINI_TRAIL_API_KEY`), so it never takes quota from the daily episodes, and it never falls back to Chirp 3 or edge-tts. After any change it republishes the feed.
