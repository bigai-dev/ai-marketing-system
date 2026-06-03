"""
Video Generator — creates talking head clips using Kling 3.0 via Higgsfield CLI.
Uses Jay's reference photo (image-to-video) so every clip looks consistent.
Each script segment becomes a separate clip.

Requires:
  - higgsfield CLI authenticated (run: higgsfield auth login)
  - jay_reference.jpg in the Jay Pipeline folder (or JAY_PHOTO_PATH in .env)

Optional .env:
  JAY_PHOTO_PATH  — path to reference photo
  KLING_DURATION      — clip duration in seconds (default: 10)
  KLING_MODE          — "pro" or "std" (default: pro)
"""

import os
import re
import math
import json
import subprocess
import shutil
from pathlib import Path


# Per-clip prompt: Kling 3.0 with --sound on generates American English speech +
# lipsync. STS later swaps voice to Jay while preserving timing → lipsync stays.
# Strict expression constraints: keep face minimal so Jay looks like himself.
PROMPT_TEMPLATE = (
    "Person speaks directly to camera in clear American English, calm and deadpan. "
    "Says these exact words: \"{chunk}\". "
    "MINIMAL facial expression throughout — restrained delivery, low energy. "
    "Mouth opens only slightly while speaking, like quiet conversation. "
    "Eyebrows completely still. NO eyebrow raises. NO forehead wrinkles. "
    "No emotional emphasis. No surprise. No frowning. No big smiles. "
    "First frame shows mouth already in normal speaking position, NO sigh, NO breath, NO inhale at start. "
    "One hand holds a microphone at chest level, steady. "
    "Free hand makes small subtle gestures while speaking — minimal movement, natural and gentle. "
    "Locked camera, no zoom or pan. "
    "Looks like a calm experienced presenter recording professionally — controlled, neutral, confident."
)

# Each Kling clip is 10 seconds. 30 words / 10s ≈ 180 wpm — slightly faster than
# calm conversational pace but still natural. Tuned for 15s short-form reels where
# we want exactly 1 Kling clip per script segment (no further chunking).
MAX_WORDS_PER_CLIP = 30

# Add one extra clip as buffer so the video is always slightly longer than the audio
CLIP_BUFFER = 1

# Kling adds ~1.5s of "preparing to speak" at the start of every clip — we strip that
# at the merge step. So the EFFECTIVE usable duration per clip is shorter.
# (Storage layer trims the same number of seconds — keep these in sync.)
CLIP_LEAD_IN_TRIM = 1.5

CLIP_DURATION = int(os.environ.get("KLING_DURATION", "10"))
KLING_MODE = os.environ.get("KLING_MODE", "std")
FFMPEG = os.environ.get("FFMPEG_PATH", "/opt/homebrew/bin/ffmpeg")


def _find_higgsfield():
    """Locate the higgsfield binary."""
    candidates = [
        Path.home() / ".local/bin/higgsfield",
        Path("/usr/local/bin/higgsfield"),
        Path("/opt/homebrew/bin/higgsfield"),
    ]
    for p in candidates:
        if p.exists():
            return str(p)
    found = shutil.which("higgsfield")
    if found:
        return found
    raise FileNotFoundError(
        "higgsfield CLI not found. Install it and run 'higgsfield auth login'."
    )


def _get_photos():
    """
    Return ordered list of photo paths to rotate across clips.
    Looks in: Jay Pipeline/photos/ folder first.
    Falls back to JAY_PHOTO_PATH or jay_reference.jpg.
    """
    script_dir = Path(__file__).parent.parent
    photos_dir = script_dir / "photos"

    if photos_dir.exists():
        photos = sorted([
            p for p in photos_dir.iterdir()
            if p.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp")
        ])
        if photos:
            print(f"[Video] Found {len(photos)} photos in photos/ folder — will rotate.")
            return photos

    # Fallback to single reference photo
    photo_env = os.environ.get("JAY_PHOTO_PATH", "").strip()
    fallback = Path(photo_env) if photo_env else (script_dir / "jay_reference.jpg")

    if not fallback.exists():
        raise FileNotFoundError(
            f"No photos found in photos/ folder and no jay_reference.jpg found.\n"
            f"Add at least one photo to the photos/ folder."
        )
    return [fallback]


def _split_segment_into_chunks(vo_text, max_words=MAX_WORDS_PER_CLIP):
    """
    Split a segment's VO text into chunks that fit one Kling clip each.
    NEVER splits inside a sentence or phrase mid-word. Prefers sentence boundaries;
    falls back to clause boundaries (commas, semicolons). If a single phrase is
    longer than max_words it stays as one chunk rather than being chopped mid-word
    (better to have a slightly long clip than "pick / up" split across two clips).
    """
    text = vo_text.strip()
    if not text:
        return []

    # Atomic units: sentences first. If a sentence is too long, we'll further
    # split it ONLY at clause-level punctuation (, ; : —) — never mid-word.
    sentences = [s.strip() for s in re.split(r'(?<=[.!?])\s+', text) if s.strip()]

    def split_long_sentence(sentence):
        """Split a too-long sentence at clause boundaries only. Returns list of pieces."""
        if len(sentence.split()) <= max_words:
            return [sentence]
        # Split on commas, semicolons, colons, em-dashes (keep the punctuation with the left piece)
        clauses = re.split(r'(?<=[,;:—–])\s+', sentence)
        pieces = []
        current = []
        current_count = 0
        for clause in clauses:
            words = clause.split()
            if not words:
                continue
            if current_count + len(words) > max_words and current:
                pieces.append(" ".join(current))
                current = words[:]
                current_count = len(words)
            else:
                current.extend(words)
                current_count += len(words)
        if current:
            pieces.append(" ".join(current))
        # If clause splitting still produced too-long pieces (no commas), accept
        # them as-is — never break mid-phrase.
        return pieces

    chunks = []
    current = []
    current_count = 0

    for sentence in sentences:
        sub_pieces = split_long_sentence(sentence)
        for piece in sub_pieces:
            piece_words = piece.split()
            # If adding this piece would overflow AND we already have content, flush.
            if current_count + len(piece_words) > max_words and current:
                chunks.append(" ".join(current))
                current = piece_words[:]
                current_count = len(piece_words)
            else:
                current.extend(piece_words)
                current_count += len(piece_words)

    if current:
        chunks.append(" ".join(current))

    return chunks


def generate_video_clips(script, output_folder, audio_duration=None):
    """
    v3.7 architecture (Kling-with-sound + STS):
    1. Split each segment's VO into chunks (max ~22 words = ~10s of natural speech)
    2. For each chunk: generate Kling clip with --sound on (Kling synthesizes
       American English speech AND lipsyncs the mouth to that audio)
    3. Download the clip
    4. Run audio through ElevenLabs Speech-to-Speech to convert American voice
       → Jay's voice (timing preserved → lipsync stays correct)
    5. Save final clip with Jay's voice baked in

    Returns list of clip dicts with local_path (clips already have Jay's voice).
    """
    from pipeline.audio import convert_clip_to_jay_voice
    import requests as _req

    hf = _find_higgsfield()
    photos = _get_photos()
    output_folder = Path(output_folder)
    output_folder.mkdir(parents=True, exist_ok=True)

    segments = script.get("script_table", [])
    if not segments:
        raise ValueError("Script has no segments.")

    # Build the clip plan
    clip_plan = []
    for seg_idx, seg in enumerate(segments):
        vo = seg.get("vo", "").strip()
        chunks = _split_segment_into_chunks(vo, MAX_WORDS_PER_CLIP)
        for chunk in chunks:
            clip_plan.append({
                "chunk": chunk,
                "segment": seg_idx,
                "time": seg.get("time", ""),
                "segment_vo": vo,
            })

    print(f"[Video] Plan: {len(segments)} script segments → {len(clip_plan)} Kling clips (with sound + STS)")
    for i, c in enumerate(clip_plan):
        print(f"  Clip {i+1}: seg{c['segment']+1} ({c['time']}) — \"{c['chunk'][:60]}{'...' if len(c['chunk']) > 60 else ''}\"")

    completed = []

    for i, plan in enumerate(clip_plan):
        clip_num = i + 1
        photo_path = str(photos[i % len(photos)])
        prompt = PROMPT_TEMPLATE.format(chunk=plan["chunk"])
        final_clip_path = output_folder / f"clip_{clip_num:02d}.mp4"
        kling_raw_path = output_folder / f".clip_{clip_num:02d}_kling_raw.mp4"

        print(f"[Video] Clip {clip_num}/{len(clip_plan)} using {Path(photo_path).name}: \"{plan['chunk'][:50]}...\"")

        # Step 1: Generate Kling clip WITH SOUND (Kling will lipsync to its own American voice)
        cmd = [
            hf, "generate", "create", "kling3_0",
            "--start-image", photo_path,
            "--prompt", prompt,
            "--aspect_ratio", "9:16",
            "--duration", str(CLIP_DURATION),
            "--mode", KLING_MODE,
            "--sound", "on",                  # ← key change: let Kling generate audio + lipsync
            "--wait",
            "--wait-timeout", "15m",
            "--json",
        ]
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=960)
        if result.returncode != 0:
            raise Exception(f"Kling clip {clip_num} failed (exit {result.returncode}):\n{result.stderr[:400]}")
        video_url = _extract_video_url(result.stdout, clip_num)
        print(f"[Video] Clip {clip_num} Kling done ✓  {video_url}")

        # Step 2: Download Kling clip locally (so we can extract audio)
        try:
            with _req.get(video_url, stream=True, timeout=120) as r:
                r.raise_for_status()
                with open(kling_raw_path, "wb") as f:
                    shutil.copyfileobj(r.raw, f)
        except Exception as e:
            raise Exception(f"Clip {clip_num} download failed: {e}")

        # Step 3: STS-convert audio to Jay's voice (preserves timing → lipsync stays correct)
        print(f"[Video] Clip {clip_num} → ElevenLabs STS (American → Jay)...")
        ok = convert_clip_to_jay_voice(kling_raw_path, final_clip_path)
        if not ok:
            print(f"[Video] STS failed for clip {clip_num} — keeping Kling raw clip with American voice")
            shutil.copy2(kling_raw_path, final_clip_path)

        # Cleanup raw Kling clip
        try:
            kling_raw_path.unlink(missing_ok=True)
        except Exception:
            pass

        size_kb = final_clip_path.stat().st_size // 1024
        print(f"[Video] Clip {clip_num} done ({size_kb} KB) ✓  {final_clip_path.name}")

        completed.append({
            "segment": plan["segment"],
            "time": plan["time"],
            "vo": plan["chunk"],
            "local_path": str(final_clip_path),
            "video_url": video_url,
            "status": "done",
        })

    return completed


def _extract_video_url(stdout, clip_num):
    """Parse video URL out of higgsfield --wait --json output."""
    try:
        data = json.loads(stdout.strip())
        if isinstance(data, list):
            data = data[0]
        url = (
            data.get("result_url")
            or (data.get("output") or {}).get("url")
            or data.get("url")
            or data.get("video_url")
        )
        if url:
            return url
    except (json.JSONDecodeError, IndexError, AttributeError):
        pass

    # Fallback: first https .mp4 line in raw stdout
    for line in stdout.splitlines():
        line = line.strip()
        if line.startswith("https://") and ".mp4" in line:
            return line

    raise Exception(
        f"Could not extract video URL from Higgsfield output for clip {clip_num}.\n"
        f"Raw output:\n{stdout[:400]}"
    )
