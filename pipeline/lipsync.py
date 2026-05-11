"""
Lip Sync — applies Jackson's audio to video clips using Weavy AI (Sora 2 Pro).
Requires: WEAVY_API_KEY in .env

STATUS: Stub — Weavy AI API endpoints to be confirmed.
Update WEAVY_API_BASE in .env if the base URL differs.
"""

import os
import requests
import time
import json


def run_lipsync(video_clips, audio_path):
    """
    Apply Jackson's voice audio to video clips via lip sync.
    video_clips: list of clip dicts (each has 'video_url')
    audio_path: local path to the generated .mp3 file

    Returns list of clip dicts with 'synced_url' added.
    """
    api_key = os.environ.get("WEAVY_API_KEY")
    api_base = os.environ.get("WEAVY_API_BASE", "https://api.weavy.ai")

    if not api_key:
        raise ValueError("WEAVY_API_KEY not set in .env")

    # First, upload the audio file to get a URL Weavy can reference
    audio_url = upload_audio(audio_path, api_key, api_base)

    submitted = []

    for clip in video_clips:
        video_url = clip.get("video_url", "")
        if not video_url:
            print(f"[LipSync] Skipping clip {clip['segment']} — no video_url")
            continue

        print(f"[LipSync] Submitting clip {clip['segment']+1} for lip sync...")

        try:
            response = requests.post(
                f"{api_base}/v1/lipsync",
                headers={
                    "Authorization": f"Bearer {api_key}",
                    "Content-Type": "application/json",
                },
                json={
                    "video_url": video_url,
                    "audio_url": audio_url,
                    "model": "sora-2-pro",
                    "output_format": "mp4",
                },
                timeout=30,
            )

            if response.status_code in (200, 201):
                data = response.json()
                job_id = data.get("job_id") or data.get("task_id")
                submitted.append({**clip, "lipsync_job_id": job_id})
                print(f"[LipSync] Clip {clip['segment']+1} submitted, job: {job_id}")
            else:
                raise Exception(
                    f"Weavy AI error on clip {clip['segment']}: "
                    f"{response.status_code} {response.text[:200]}"
                )

        except requests.RequestException as e:
            raise Exception(f"Network error submitting lip sync for clip {clip['segment']}: {e}")

    print(f"[LipSync] {len(submitted)} clips submitted. Polling for completion...")
    return poll_lipsync_jobs(submitted, api_key, api_base)


def upload_audio(audio_path, api_key, api_base):
    """Upload local audio file and return a URL for Weavy to use."""
    print(f"[LipSync] Uploading audio: {audio_path}")

    with open(audio_path, "rb") as f:
        response = requests.post(
            f"{api_base}/v1/upload",
            headers={"Authorization": f"Bearer {api_key}"},
            files={"file": ("audio.mp3", f, "audio/mpeg")},
            timeout=60,
        )

    if response.status_code in (200, 201):
        data = response.json()
        url = data.get("url") or data.get("file_url")
        print(f"[LipSync] Audio uploaded: {url[:60]}")
        return url
    else:
        raise Exception(
            f"Audio upload failed: {response.status_code} {response.text[:200]}"
        )


def poll_lipsync_jobs(clips, api_key, api_base, max_wait=900):
    """Poll until all lip sync jobs complete."""
    completed = []
    pending = list(clips)
    start = time.time()

    while pending and (time.time() - start) < max_wait:
        time.sleep(20)
        still_pending = []

        for clip in pending:
            try:
                r = requests.get(
                    f"{api_base}/v1/lipsync/{clip['lipsync_job_id']}",
                    headers={"Authorization": f"Bearer {api_key}"},
                    timeout=15,
                )
                data = r.json()
                status = data.get("status", "")

                if status in ("completed", "done", "succeeded"):
                    clip["synced_url"] = data.get("output_url") or data.get("video_url", "")
                    clip["status"] = "synced"
                    completed.append(clip)
                    print(f"[LipSync] Clip {clip['segment']+1} synced: {clip['synced_url'][:60]}")

                elif status in ("failed", "error"):
                    raise Exception(
                        f"Lip sync failed for clip {clip['segment']}: {json.dumps(data)[:200]}"
                    )
                else:
                    still_pending.append(clip)

            except requests.RequestException as e:
                print(f"[LipSync] Poll error for clip {clip['segment']}: {e}")
                still_pending.append(clip)

        pending = still_pending

    if pending:
        raise Exception(
            f"Lip sync timed out — {len(pending)} clips did not complete within {max_wait}s"
        )

    return sorted(completed, key=lambda x: x["segment"])
