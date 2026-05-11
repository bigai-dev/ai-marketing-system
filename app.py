"""
Jackson Content Pipeline — Flask Server
Run via start.command or: python3 app.py
Opens at http://localhost:5001
"""

import os
import json
import threading
from datetime import datetime
from pathlib import Path

from flask import Flask, render_template, jsonify, request, send_from_directory
from dotenv import load_dotenv

load_dotenv()

app = Flask(__name__)

# In-memory job store (resets on restart — that's fine for daily use)
jobs = {}


# ─────────────────────────────────────────────
#  Routes — UI
# ─────────────────────────────────────────────

@app.route("/")
def index():
    return render_template("index.html")


# ─────────────────────────────────────────────
#  Routes — API
# ─────────────────────────────────────────────

@app.route("/api/topics")
def get_topics():
    """Scrape and score today's trending AI topics. Returns top 3."""
    try:
        from pipeline.scraper import scrape_topics
        from pipeline.scorer import score_topics

        raw = scrape_topics()
        if not raw:
            return jsonify({"success": False, "error": "No topics found — check internet connection."})

        scored = score_topics(raw)
        return jsonify({"success": True, "topics": scored, "raw_count": len(raw)})

    except Exception as e:
        import traceback
        traceback.print_exc()
        return jsonify({"success": False, "error": str(e)}), 500


@app.route("/api/generate-script", methods=["POST"])
def generate_script():
    """Generate a 60-second Reel script for the selected topic."""
    try:
        data = request.get_json()
        topic = data.get("topic")
        if not topic:
            return jsonify({"success": False, "error": "No topic provided"}), 400

        from pipeline.script_writer import generate_script as gen
        script = gen(topic)
        return jsonify({"success": True, "script": script})

    except Exception as e:
        import traceback
        traceback.print_exc()
        return jsonify({"success": False, "error": str(e)}), 500


@app.route("/api/save-script", methods=["POST"])
def save_script():
    """Save the approved script to Google Drive (script only, no video)."""
    try:
        data = request.get_json()
        script = data.get("script")
        topic = data.get("topic")

        if not script or not topic:
            return jsonify({"success": False, "error": "Missing script or topic"}), 400

        from pipeline.storage import save_script_only
        folder = save_script_only(script, topic)

        return jsonify({"success": True, "folder": folder})

    except Exception as e:
        import traceback
        traceback.print_exc()
        return jsonify({"success": False, "error": str(e)}), 500


@app.route("/api/update-script-meta", methods=["POST"])
def update_script_meta():
    """Re-generate the time + visual columns to match user-edited VO content.
    User's VO/hook/caption is untouched — only the right two columns + timing get rebuilt."""
    try:
        data = request.get_json()
        script = data.get("script")
        topic = data.get("topic", {})
        if not script or not script.get("script_table"):
            return jsonify({"success": False, "error": "No script provided"}), 400

        from pipeline.script_writer import update_visuals_and_timing
        updated = update_visuals_and_timing(script, topic)
        return jsonify({"success": True, "script": updated})

    except Exception as e:
        import traceback
        traceback.print_exc()
        return jsonify({"success": False, "error": str(e)}), 500


@app.route("/api/run-pipeline", methods=["POST"])
def run_pipeline():
    """
    Trigger the full video pipeline in a background thread.
    Returns a job_id to poll for status.
    """
    try:
        data = request.get_json()
        script = data.get("script")
        topic = data.get("topic")

        if not script or not topic:
            return jsonify({"success": False, "error": "Missing script or topic"}), 400

        job_id = datetime.now().strftime("%Y%m%d_%H%M%S")
        jobs[job_id] = {
            "status": "running",
            "started_at": datetime.now().isoformat(),
            "steps": {
                "video": "pending",
                "audio": "pending",
                "broll": "pending" if os.environ.get("PEXELS_API_KEY") else "skipped",
                "drive": "pending",
            },
            "error": None,
            "folder": None,
        }

        thread = threading.Thread(
            target=_run_pipeline_thread,
            args=(job_id, script, topic),
            daemon=True,
        )
        thread.start()

        return jsonify({"success": True, "job_id": job_id})

    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 500


@app.route("/api/status/<job_id>")
def get_status(job_id):
    """Poll the status of a running pipeline job."""
    job = jobs.get(job_id)
    if not job:
        return jsonify({"success": False, "error": "Job not found"}), 404
    return jsonify({"success": True, "job": job})


@app.route("/api/history")
def get_history():
    """Return a list of past output folders from Google Drive."""
    try:
        drive_base = Path(
            os.environ.get(
                "GOOGLE_DRIVE_OUTPUT",
                str(Path.home() / "Library/CloudStorage/GoogleDrive-charlotte@funnelduo.com"
                    "/My Drive/Charlotte claude")
            )
        )
        output_dir = drive_base / "Jackson Pipeline Output"

        if not output_dir.exists():
            return jsonify({"success": True, "history": []})

        folders = sorted(
            [f for f in output_dir.iterdir() if f.is_dir()],
            key=lambda x: x.stat().st_mtime,
            reverse=True
        )[:10]

        history = []
        for folder in folders:
            script_path = folder / "script.md"
            history.append({
                "name": folder.name,
                "date": datetime.fromtimestamp(folder.stat().st_mtime).strftime("%b %d, %Y"),
                "has_script": script_path.exists(),
                "has_video": (folder / "video_clips.json").exists(),
            })

        return jsonify({"success": True, "history": history})

    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 500


@app.route("/api/push-to-notion", methods=["POST"])
def push_to_notion():
    """Push the approved script directly into Jackson's Notion Docs database."""
    try:
        data = request.get_json()
        script = data.get("script")
        topic = data.get("topic")

        if not script or not topic:
            return jsonify({"success": False, "error": "Missing script or topic"}), 400

        from pipeline.storage import push_to_notion as push
        page_url = push(script, topic)
        return jsonify({"success": True, "page_url": page_url})

    except Exception as e:
        import traceback
        traceback.print_exc()
        return jsonify({"success": False, "error": str(e)}), 500


@app.route("/api/check-config")
def check_config():
    """Check which API keys are configured."""
    config = {
        "anthropic": bool(os.environ.get("ANTHROPIC_API_KEY")),
        "elevenlabs": bool(os.environ.get("ELEVENLABS_API_KEY") and os.environ.get("ELEVENLABS_VOICE_ID")),
        "kling": _check_higgsfield_auth(),
        "weavy": bool(os.environ.get("WEAVY_API_KEY")),
        "whatsapp": bool(os.environ.get("WHATSAPP_TOKEN") and os.environ.get("EDITOR_PHONE_NUMBER")),
        "notion": bool(os.environ.get("NOTION_API_KEY")),
        "transcripts_found": _count_transcripts(),
    }
    return jsonify(config)


# ─────────────────────────────────────────────
#  Background pipeline thread
# ─────────────────────────────────────────────

def _run_pipeline_thread(job_id, script, topic):
    """Runs the full pipeline steps in a background thread."""
    job = jobs[job_id]

    def update(step, status):
        job["steps"][step] = status

    try:
        print(f"\n[Pipeline] ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━")
        print(f"[Pipeline] Job {job_id} starting — VERSION v3.7 (Kling sound + STS to Jackson)")
        print(f"[Pipeline] If you don't see this line, you're running OLD code — restart start.command")
        print(f"[Pipeline] ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n")

        from pipeline.storage import get_output_folder
        folder = get_output_folder()

        # Step 1: Generate Kling clips (with --sound on) AND STS-convert each to Jackson's voice.
        # Each clip ends up with Jackson's voice + Kling's lipsync intact.
        update("video", "running")
        update("audio", "running")
        from pipeline.video import generate_video_clips
        clips = generate_video_clips(script, output_folder=folder)
        update("video", "done")
        update("audio", "done")

        # Build a single jackson_voice.mp3 by concatenating all per-clip Jackson audios
        # (this file is for the editor's reference and for the final_video mux).
        import subprocess as _sp
        concat_audio = folder / "_audio_concat.txt"
        concat_audio.write_text("\n".join(f"file '{Path(c['local_path']).name}'" for c in clips))
        audio_path = str(folder / "jackson_voice.mp3")
        _r = _sp.run(
            ["/opt/homebrew/bin/ffmpeg", "-y", "-f", "concat", "-safe", "0",
             "-i", str(concat_audio), "-vn", "-c:a", "libmp3lame", "-q:a", "4", audio_path],
            capture_output=True, text=True, timeout=120,
        )
        if _r.returncode != 0:
            print(f"[Pipeline] jackson_voice.mp3 concat warning: {_r.stderr[:200]}")
        concat_audio.unlink(missing_ok=True)

        # Measure final audio duration for downstream merge -t cutoff
        _r = _sp.run(
            ["/opt/homebrew/bin/ffprobe", "-v", "quiet",
             "-show_entries", "format=duration", "-of", "csv=p=0", audio_path],
            capture_output=True, text=True, timeout=15,
        )
        audio_duration = float(_r.stdout.strip()) if _r.returncode == 0 and _r.stdout.strip() else 60.0
        print(f"[Pipeline] Final audio duration: {audio_duration:.1f}s")

        # Step 3: Fetch B-roll from Pexels
        if os.environ.get("PEXELS_API_KEY"):
            update("broll", "running")
            from pipeline.broll import fetch_broll
            broll_clips = fetch_broll(script, folder)
            update("broll", "done")
        else:
            update("broll", "skipped")
            broll_clips = []

        # Step 4: Save to Drive
        update("drive", "running")
        from pipeline.storage import save_full_package
        folder = save_full_package(script, topic, clips, audio_path, broll_clips, audio_duration=audio_duration)
        update("drive", "done")
        job["folder"] = folder
        job["status"] = "complete"
        print(f"[Pipeline] Job {job_id} complete. Folder: {folder}")

    except Exception as e:
        import traceback
        traceback.print_exc()
        job["status"] = "error"
        job["error"] = str(e)
        print(f"[Pipeline] Job {job_id} failed: {e}")


def _check_higgsfield_auth():
    """Return True if higgsfield CLI is installed and authenticated."""
    import shutil, subprocess
    candidates = [
        str(Path.home() / ".local/bin/higgsfield"),
        "/usr/local/bin/higgsfield",
        "/opt/homebrew/bin/higgsfield",
    ]
    hf = next((p for p in candidates if Path(p).exists()), shutil.which("higgsfield"))
    if not hf:
        return False
    try:
        r = subprocess.run([hf, "account", "status"], capture_output=True, text=True, timeout=5)
        return r.returncode == 0
    except Exception:
        return False


def _count_transcripts():
    """Count reference transcripts found on disk."""
    try:
        transcript_dir = Path(
            os.environ.get(
                "TRANSCRIPTS_DIR",
                str(Path.home() / "reference_transcripts")
            )
        )
        return len(list(transcript_dir.glob("*.pdf"))) if transcript_dir.exists() else 0
    except Exception:
        return 0


# ─────────────────────────────────────────────
#  Entry point
# ─────────────────────────────────────────────

if __name__ == "__main__":
    port = 5001
    print(f"\n━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━")
    print(f"  Jackson Content Pipeline  [v3.12 — privacy + chunking + audio + broll dedup]")
    print(f"  http://localhost:{port}")
    print(f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n")

    # Browser is opened by start.command (no need to do it twice)
    app.run(host="0.0.0.0", port=port, debug=False, use_reloader=False)
