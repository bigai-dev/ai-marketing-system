"""
Audio Generator — converts the full script VO to Jackson's voice using ElevenLabs TTS.
Saves one MP3 file covering the entire script.

Also provides Speech-to-Speech (STS) conversion: takes any audio (e.g. Kling's
American voice from a generated clip) and converts it to Jackson's voice while
preserving timing and pacing. Used so Kling-generated clips with proper lipsync
can have Jackson's voice swapped in without breaking the lipsync.

Requires in .env:
  ELEVENLABS_API_KEY
  ELEVENLABS_VOICE_ID  — Jackson's trained voice ID
"""

import os
import subprocess
import requests
import time
from pathlib import Path

FFMPEG = os.environ.get("FFMPEG_PATH", "/opt/homebrew/bin/ffmpeg")


def generate_audio(script, output_dir=None):
    """
    Generate the full script as a single audio file using Jackson's ElevenLabs voice.
    Returns the path to the saved .mp3 file.
    """
    api_key = os.environ.get("ELEVENLABS_API_KEY")
    voice_id = os.environ.get("ELEVENLABS_VOICE_ID")

    if not api_key:
        raise ValueError("ELEVENLABS_API_KEY not set in .env")
    if not voice_id:
        raise ValueError("ELEVENLABS_VOICE_ID not set in .env")

    segments = script.get("script_table", [])
    full_text = " ".join(s.get("vo", "") for s in segments).strip()

    if not full_text:
        raise ValueError("Script has no VO text to convert to audio")

    print(f"[Audio] Generating Jackson's voice ({len(full_text)} characters)...")

    response = requests.post(
        f"https://api.elevenlabs.io/v1/text-to-speech/{voice_id}",
        headers={
            "xi-api-key": api_key,
            "Content-Type": "application/json",
            "Accept": "audio/mpeg",
        },
        json={
            "text": full_text,
            "model_id": "eleven_multilingual_v2",
            "voice_settings": {
                "stability": 0.50,
                "similarity_boost": 0.85,
                "style": 0.25,
                "use_speaker_boost": True,
            },
        },
        timeout=90,
    )

    if response.status_code != 200:
        raise Exception(
            f"ElevenLabs error: {response.status_code} — {response.text[:300]}"
        )

    if output_dir is None:
        output_dir = Path(os.environ.get(
            "GOOGLE_DRIVE_OUTPUT",
            str(Path.home() / "Library/CloudStorage/GoogleDrive-charlotte@funnelduo.com"
                "/My Drive/Charlotte claude")
        )) / "Jackson Pipeline Output" / "temp"

    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    audio_path = output_dir / f"jackson_voice_{int(time.time())}.mp3"
    audio_path.write_bytes(response.content)

    print(f"[Audio] Saved: {audio_path.name}")
    return str(audio_path)


# How many seconds to drop from the start of each clip — Kling generates a breath/sigh
# at the very beginning that we don't want bleeding into the final video.
# 1.0s reliably removes the breath; 0.6s sometimes leaves a tail.
CLIP_HEAD_TRIM = 1.0


def convert_clip_to_jackson_voice(input_clip_path, output_clip_path):
    """
    Take a video clip with audio (Kling-generated American voice + lipsync), then:
      1. Extract audio
      2. Clean: highpass filter (cut < 100Hz mic-pop rumble) + FFT denoise
      3. Trim first CLIP_HEAD_TRIM seconds (skip the breath/sigh at clip start)
      4. STS convert to Jackson's voice (high stability for consistent voice)
      5. Trim same amount from video → re-mux audio + video, lengths matched
    Returns True on success, False on failure.
    """
    api_key = os.environ.get("ELEVENLABS_API_KEY")
    voice_id = os.environ.get("ELEVENLABS_VOICE_ID")
    if not api_key or not voice_id:
        print("[STS] ELEVENLABS_API_KEY or ELEVENLABS_VOICE_ID not set")
        return False

    input_path = Path(input_clip_path)
    output_path = Path(output_clip_path)
    tmp_dir = output_path.parent
    cleaned_audio = tmp_dir / f".{input_path.stem}_cleaned.mp3"
    jackson_audio = tmp_dir / f".{input_path.stem}_jackson.mp3"

    try:
        # Step 1+2+3: Extract → clean → trim head, all in one ffmpeg pass
        # highpass=f=100  → cut low-frequency rumble / mic-pop boom
        # afftdn=nf=-25   → FFT denoiser, removes background noise
        # afade           → quick fade-in to avoid audio click after head trim
        # loudnorm        → normalize loudness so all clips end up at similar volume
        r = subprocess.run(
            [FFMPEG, "-y",
             "-ss", str(CLIP_HEAD_TRIM),
             "-i", str(input_path),
             "-vn",
             # Heavier audio cleanup chain:
             # highpass=f=120 → cut more low rumble + mic-pop boom
             # afftdn=nf=-40 → stronger FFT denoiser (was -25)
             # compand → soft-clip plosives (the "p"/"b" mic-pop sounds)
             # afade=in 0.05s → avoid click at head-trim cut
             # loudnorm → consistent volume across clips
             "-af", "highpass=f=120,afftdn=nf=-40,"
                    "compand=attacks=0.05:decays=0.2:points=-80/-80|-30/-15|-15/-10|0/-5,"
                    "afade=t=in:st=0:d=0.05,"
                    "loudnorm=I=-16:TP=-1.5:LRA=11",
             "-acodec", "libmp3lame", "-q:a", "3",
             str(cleaned_audio)],
            capture_output=True, text=True, timeout=60,
        )
        if r.returncode != 0:
            print(f"[STS] ffmpeg audio prep failed: {r.stderr[:200]}")
            return False
        if not cleaned_audio.exists() or cleaned_audio.stat().st_size < 100:
            print(f"[STS] Cleaned audio is empty — clip has no audio track?")
            return False

        # Step 4: ElevenLabs STS — high stability for voice consistency across clips,
        # zero style for restrained delivery (no over-emotional swings).
        with open(cleaned_audio, "rb") as f:
            sts_response = requests.post(
                f"https://api.elevenlabs.io/v1/speech-to-speech/{voice_id}",
                headers={"xi-api-key": api_key, "Accept": "audio/mpeg"},
                files={"audio": ("clip.mp3", f, "audio/mpeg")},
                data={
                    "model_id": "eleven_multilingual_sts_v2",
                    "voice_settings": '{"stability":0.75,"similarity_boost":0.95,"style":0.0,"use_speaker_boost":true}',
                    "remove_background_noise": "true",
                },
                timeout=180,
                verify=False,
            )

        if sts_response.status_code != 200:
            print(f"[STS] ElevenLabs error {sts_response.status_code}: {sts_response.text[:200]}")
            return False

        jackson_audio.write_bytes(sts_response.content)

        # Step 5: Mux — trim head from video to match audio trim, re-encode video
        # so we can do precise frame-level trim.
        r = subprocess.run(
            [FFMPEG, "-y",
             "-ss", str(CLIP_HEAD_TRIM), "-i", str(input_path),  # video, head-trimmed
             "-i", str(jackson_audio),                            # cleaned + STS audio
             "-c:v", "libx264", "-preset", "fast", "-crf", "23",
             "-c:a", "aac",
             "-map", "0:v:0", "-map", "1:a:0",
             "-shortest", str(output_path)],
            capture_output=True, text=True, timeout=60,
        )
        if r.returncode != 0:
            print(f"[STS] ffmpeg final mux failed: {r.stderr[:200]}")
            return False

        return True

    except Exception as e:
        print(f"[STS] Exception: {e}")
        return False
    finally:
        for f in (cleaned_audio, jackson_audio):
            try:
                f.unlink(missing_ok=True)
            except Exception:
                pass
