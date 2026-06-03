# Jay Content Pipeline

An automated, local content studio that turns today's trending AI topics into a finished, ready-to-post Instagram Reel.

This tool scrapes trending AI and "vibe coding" topics, drafts a short-form video script in the creator's brand voice, generates talking-head clips, swaps in the creator's real voice, gathers B-roll stock footage, and stitches the clips into a single `final_video.mp4`. It is built for a solo creator who wants a hands-off daily Reels workflow they can review and approve from a simple web page.

## Features

- One-click topic discovery: scrapes trending AI and vibe-coding topics from Hacker News and Product Hunt (Reddit optional), then scores them with an LLM and surfaces the top picks.
- Script generation in your voice: writes a 15-second short-form Reel script (3 segments) using the DeepSeek model, shaped by reference transcripts and an optional brand-voice guide.
- Editable script table in the browser: review and edit voiceover, visuals, hook, and caption, and re-generate the timing and visual columns to match your edits.
- Talking-head video clips: generates per-segment clips with Kling 3.0 via the Higgsfield CLI, using a reference photo so every clip looks consistent.
- Real-voice swap: uses ElevenLabs Speech-to-Speech to replace the generated American voice with the creator's own voice while keeping the lipsync intact.
- B-roll cutaways: downloads one free Pexels stock clip per segment. The code also has slots for matching your own real footage folder and for AI-generated Veo clips, but both of those slots are disabled by default — only the Pexels stock path runs out of the box.
- Final assembly: concatenates the talking-head clips with ffmpeg into a finished `final_video.mp4`, plus a standalone voiceover MP3, a Markdown script, and an editor README. B-roll clips are saved as separate files (`broll_01.mp4`, etc.) for you to cut in manually — they are not merged into `final_video.mp4`.
- Background jobs with live status: the pipeline runs in the background and the UI polls a status endpoint so you can watch progress.
- History view: lists your recent output folders so you can find past Reels.
- Save and publish helpers: save the script on its own to a dated local folder, or push an approved script into a Notion database.

## Tech Stack

- Language: Python 3.10+
- Web framework: Flask (small local web UI and JSON API)
- Frontend: a single HTML template (`templates/index.html`)
- AI script + scoring: DeepSeek, accessed via the OpenAI Python SDK
- Voice: ElevenLabs (text-to-speech and speech-to-speech)
- Video generation: Kling 3.0 via the Higgsfield CLI (Veo 3.1 Lite B-roll generation is wired up but disabled by default)
- Stock footage: Pexels API (the default B-roll source)
- Media processing: ffmpeg / ffprobe
- Topic sources: Hacker News, Product Hunt, and optionally Reddit
- Optional publishing: Notion API
- Other libraries: requests, python-dotenv, feedparser, pdfminer.six

## Getting Started

### Prerequisites

- macOS (the launcher and default paths are Mac-flavoured; Linux works with tweaks)
- Python 3.10 or newer
- ffmpeg (`brew install ffmpeg`)
- The Higgsfield CLI, authenticated (used for video generation)
- API keys for the services you want to use (see Environment Variables)

### Installation

```bash
pip install -r requirements.txt
```

The included `start.command` launcher will also create a virtual environment and install these dependencies for you on first run.

To enable video generation, install and sign in to the Higgsfield CLI:

```bash
curl -fsSL https://raw.githubusercontent.com/higgsfield-ai/cli/main/install.sh | sh
higgsfield auth login
```

### Environment Variables

Copy `.env.example` to `.env` and fill in the values you need:

| Variable | Description |
|----------|-------------|
| DEEPSEEK_API_KEY | API key for DeepSeek (topic scoring and script generation) |
| DEEPSEEK_MODEL | Optional override for the DeepSeek model to use |
| DEEPSEEK_BASE_URL | Optional override for the DeepSeek API base URL |
| ELEVENLABS_API_KEY | API key for ElevenLabs voice conversion |
| ELEVENLABS_VOICE_ID | The creator's ElevenLabs voice ID |
| KLING_DURATION | Clip length in seconds (5 or 10) |
| KLING_MODE | Kling quality mode (`std` or `pro`) |
| PEXELS_API_KEY | Free Pexels API key for stock B-roll footage |
| NOTION_API_KEY | Optional Notion API key for pushing approved scripts |
| NOTION_SCRIPTS_DB_ID | Optional Notion database ID for scripts |
| REDDIT_CLIENT_ID | Optional Reddit app client ID to add Reddit as a topic source |
| REDDIT_CLIENT_SECRET | Optional Reddit app client secret |
| CREATOR_NAME | Optional creator name used in the script and scoring prompts |
| CREATOR_BIO | Optional one-line description of the creator |
| CREATOR_AUDIENCE | Optional description of the target audience |
| TRANSCRIPTS_DIR | Optional folder of reference transcript PDFs for style |
| BRAND_VOICE_PATH | Optional path to a brand-voice Markdown file |
| OUTPUT_DIR | Optional folder where daily output is written |
| JAY_BROLL_DIR | Optional folder of real B-roll footage to match against |

Do not commit your `.env` file or share any real keys, voice IDs, or tokens.

### Running Locally

```bash
python3 app.py
```

On macOS you can also double-click `start.command`, which sets up the environment, starts the app, and opens your browser automatically.

Then open http://localhost:5001 in your browser.

## Project Structure

- `app.py` — Flask server and pipeline orchestration (UI routes and JSON API)
- `start.command` — macOS one-click launcher (sets up the environment and starts the app)
- `pipeline/` — the core stages of the workflow:
  - `scraper.py` — pulls trending topics from Hacker News, Product Hunt, and optionally Reddit
  - `scorer.py` — scores topics with the LLM
  - `script_writer.py` — generates and refines the Reel script
  - `video.py` — Kling 3.0 clip generation plus per-clip voice conversion
  - `audio.py` — ElevenLabs text-to-speech and speech-to-speech helpers
  - `broll.py` — real-footage matching, AI B-roll, and Pexels fallback
  - `lipsync.py` — unused stub for an external lipsync service (the active pipeline gets lipsync from Kling-with-sound plus ElevenLabs speech-to-speech instead)
  - `storage.py` — output file layout, final ffmpeg assembly, and Notion push
- `templates/index.html` — the web UI
- `photos/` — reference photos used as start frames for clips
- `output/` — generated daily output folders
- `.env.example` — template for your environment variables

## Notes

This is a private, local-first project intended for a single creator's daily workflow. Output is written to dated folders (for example `output/Jay Pipeline Output/YYYY-MM-DD/`) and includes the finished `final_video.mp4`, individual clips, B-roll, a standalone voiceover MP3, and the script in Markdown. Do not redistribute the creator's voice ID, reference photos, or B-roll without permission.
