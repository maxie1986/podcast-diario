# Veinte Minutos

A daily podcast, about 20 minutes long, on a different topic every day. Episodes are in Spanish.

- **Feed for podcast apps:** https://maxie1986.github.io/podcast-diario/feed.xml
- **Episode page:** https://maxie1986.github.io/podcast-diario/

## How it works

1. A scheduled task writes a script in `episodes/` following [GUIA.md](GUIA.md) and pushes it to `main`.
2. The `.github/workflows/podcast.yml` Action converts new episodes to MP3 (`scripts/generate_audio.py`) and publishes each one as an `ep-*` release.
3. The same Action rebuilds `feed.xml` and `index.html` from the releases (`scripts/build_feed.py`) and publishes them to GitHub Pages.

MP3s are stored as release assets, so the repo doesn't grow with audio files. On publish, the latest 30 are copied to the Pages site (`audio/`) and the feed points there: GitHub serves release assets as `application/octet-stream`, and Apple Podcasts won't play them.

## Cover art

Each episode gets its own cover (`scripts/generate_cover.py`): an illustration generated with Gemini from the title, description and topic, with the title overlaid. It uses the same Google API key (or the `GEMINI_API_KEY` secret if present) and the model set in the `IMAGE_MODEL` variable (default `gemini-2.5-flash-image`). If generation fails, it builds a template cover, so an episode is never left without an image. Typeface: Archivo Black (SIL Open Font License).

To test a cover without publishing anything: Actions → Prueba de portada (cover test) → Run workflow.

## Voice

Engines are tried in this order, and one episode always uses a single voice:

1. **Gemini TTS** (`GEMINI_TTS_API_KEY` secret). The most natural option: it reads with intonation and pauses guided by a style prompt. Use a key from [Google AI Studio](https://aistudio.google.com/apikey) on a project **without billing**, so it stays on the free tier and can never charge. Don't reuse the Cloud TTS key: that project has billing enabled, and Gemini would bill it. The free tier allows only a few requests per day (about 10), so an episode is sent in about 5 large blocks, one minute apart.
2. **Google Cloud TTS** with `es-US-Chirp3-HD-Charon` (`GOOGLE_TTS_API_KEY` secret; free tier of 1 million characters per month for Chirp 3 HD voices, and an episode is about 18,500 characters).
3. **[edge-tts](https://github.com/rany2/edge-tts)**, with no key.

If Gemini fails or runs out of daily quota, the whole episode falls back to Chirp 3. Voices can be changed without touching code through repo variables (Settings → Secrets and variables → Actions → Variables):

| Variable | Default | Example |
|---|---|---|
| `GEMINI_VOICE` | `es-419-tutor-11` (Argentine accent) | `Charon` |
| `GEMINI_TTS_MODEL` | `gemini-3.8-flash-tts` | `gemini-3.8-flash-lite-tts` |
| `GEMINI_STYLE` | warm, relaxed podcast host | any description of tone and pace |
| `GOOGLE_VOICE` | `es-US-Chirp3-HD-Charon` | `es-US-Chirp3-HD-Kore` |
| `EDGE_VOICE` | `es-AR-TomasNeural` | `es-AR-ElenaNeural` |
| `EDGE_RATE` | `+0%` | `+8%` |

To compare voices or test a full episode without touching the feed: Actions → Muestras de voces (voice samples) → Run workflow. With the Gemini key set, the log also lists the Spanish voices in Gemini's voice library (look for a Rioplatense accent). Each Gemini sample uses one of the day's free requests, so avoid running it many times the same day as an episode.

## Regenerating an episode

Delete the `ep-<name>` release and its tag, then run the Action manually (Actions → Generar episodio y publicar feed → Run workflow).
