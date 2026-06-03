# Jay Content Pipeline

Automated daily content pipeline for an AI advisor's Instagram Reels. Scrapes
trending AI topics → generates a 60-second script in the host's voice → produces
talking-head video clips → swaps the AI-generated voice to the host's real voice →
fetches B-roll → assembles a finished `final_video.mp4`. Runs locally via a small
Flask UI at `localhost:5001`.

## Architecture (v3.10)

```
┌────────────────────────────────────────────────────────────────────┐
│ 1. Scrape & score topics        (Reddit / HackerNews / ProductHunt)│
│ 2. Generate script              (DeepSeek — reference format)      │
│ 3. User reviews & edits in UI                                       │
│ 4. Generate Kling 3.0 clips     (with sound on, lipsynced to chunk)│
│ 5. ElevenLabs Speech-to-Speech  (American voice → host's voice)    │
│ 6. Fetch B-roll                 (real folder → Veo AI → Pexels)    │
│ 7. ffmpeg concat → final_video.mp4                                 │
└────────────────────────────────────────────────────────────────────┘
```

Key idea: Kling generates video WITH American-English audio so the mouth
lipsyncs to its own speech. ElevenLabs STS then replaces just the audio with
the host's voice while preserving timing → lipsync stays correct, voice sounds
authentic.

## Prerequisites

- macOS (the install script + paths are Mac-flavoured; Linux works with tweaks)
- Python 3.10+
- ffmpeg (`brew install ffmpeg`)
- A few API keys (see `.env.example`)

## Setup

```bash
# 1. Clone
git clone <repo-url>
cd "Jay Pipeline"

# 2. Configure secrets
cp .env.example .env
# Edit .env and fill in:
#   DEEPSEEK_API_KEY
#   ELEVENLABS_API_KEY  + ELEVENLABS_VOICE_ID
#   PEXELS_API_KEY
#   NOTION_API_KEY     (optional)
#   ...and update the path variables to match your local folders.

# 3. Install Higgsfield CLI for video generation
curl -fsSL https://raw.githubusercontent.com/higgsfield-ai/cli/main/install.sh | sh
higgsfield auth login

# 4. Add reference photos
# Drop 1-3 photos of the host into ./photos/ (e.g. Scene 1.jpg, Scene 2.jpg)
# These are used as the start frames for each Kling clip.

# 5. (Optional) Add real B-roll footage
# Either set JAY_BROLL_DIR in .env to point at your real-clips folder,
# or drop clips into ./broll_real/. Organise by subfolder
# (e.g. "On laptop/clip01.mov") — the pipeline uses folder names as keywords.

# 6. Run
./start.command        # Mac — double-click or run from terminal
# Opens http://localhost:5001 automatically
```

## How to use the UI

1. Click **Find Today's Topics** → top 3 trending AI topics appear
2. Click a topic → script generates
3. Edit any cell (VO, visual, hook, caption) directly in the table
4. Click **Approve Script — Run Pipeline →**
5. Watch the progress bar. Roughly 40-60 minutes end-to-end.
6. When done: open the dated folder in `OUTPUT_DIR/Jay Pipeline Output/YYYY-MM-DD/` (defaults to `./output/Jay Pipeline Output/YYYY-MM-DD/`)

You'll find:
- `final_video.mp4` — the finished reel (voice + lipsynced video)
- `clip_01.mp4 … clip_NN.mp4` — individual chunks with host's voice baked in
- `broll_01.mp4 … broll_MM.mp4` — cutaway footage (real / AI / stock mix)
- `jay_voice.mp3` — full voiceover as standalone audio
- `script.md` + `script_raw.json` + `EDITOR_README.md`

## Costs per run (approximate)

| Component | Quantity | Credits / cost |
|---|---|---|
| Kling 3.0 std (10s clip) | ~10-13 clips | ~350 credits (~$5) |
| ElevenLabs STS | ~2 min audio | ~$0.20 |
| Higgsfield Veo 3.1 Lite (B-roll) | 5 clips | ~100 credits (~$1.50) |
| Pexels stock | 5 clips | free |
| **Total per reel** | | **~$7** |

## Project structure

```
app.py                  Flask server + pipeline orchestration
start.command           Mac one-click launcher (venv + python3 app.py)
pipeline/
  scraper.py            Reddit/HN/ProductHunt topic scraping
  scorer.py             DeepSeek scores topics
  script_writer.py      DeepSeek writes the 60s script
  video.py              Kling 3.0 generation + STS conversion per clip
  audio.py              ElevenLabs TTS + STS helpers
  broll.py              Real-folder matching + Higgsfield Veo + Pexels
  storage.py            File layout, final ffmpeg concat, Notion push
templates/index.html    The UI
.env.example            Template for your API keys (copy to .env)
```

## Known limitations

- Kling 3.0 lipsync is approximate, not frame-perfect — the editor still typically
  cuts B-roll over the host's face during the bulk of each segment.
- Each Kling clip starts with a small "preparing to speak" pause (~0.6s).
  The pipeline auto-trims this when assembling `final_video.mp4`.
- Pexels stock footage is generic by nature. The pipeline biases queries toward
  "no people / no text" to avoid embarrassing AI-generated text, but quality varies.

## License

Private project. Don't redistribute the host's voice ID, photos, or B-roll without
permission.
