"""
B-roll Generator — finds or creates cutaway footage for each script segment.

Priority order per slot:
  1. Real Jay footage (from JAY_BROLL_DIR — best, free, authentic)
  2. Higgsfield Veo 3.1 Lite (AI-generated, no people/no text)
  3. Pexels free stock footage (final fallback)

Real footage matching: scans JAY_BROLL_DIR for .mp4 files, scores filenames
against the segment's keywords, picks best match. To use, name files descriptively:
  jay_typing_laptop.mp4
  jay_walking_street.mp4
  jay_drinking_coffee.mp4
  hands_on_keyboard.mp4
  office_desk_setup.mp4

Requires in .env:
  PEXELS_API_KEY        — free from pexels.com/api (fallback)
  JAY_BROLL_DIR     — path to real Jay footage folder (optional)
  (Higgsfield auth via CLI — already set up)
"""

import os
import re
import json
import shutil
import subprocess
import requests
from pathlib import Path


PEXELS_API = "https://api.pexels.com/videos/search"

# How many B-roll clips per script segment, per source.
# Light config for 15s reels (3 segments → 3 B-roll total): free Pexels only.
# Veo (Higgsfield AI B-roll) is DISABLED per user requirement — do NOT raise
# HIGGSFIELD_BROLL_PER_SEGMENT above 0 without explicit user approval. The REAL
# slot's fallback chain has also been edited to skip Veo (goes real→Pexels).
REAL_BROLL_PER_SEGMENT = 0       # Skip real-footage slot (user has no real B-roll configured)
HIGGSFIELD_BROLL_PER_SEGMENT = 0 # Veo DISABLED — do not enable
PEXELS_BROLL_PER_SEGMENT = 1     # 1 free Pexels cutaway per segment = 3 total for a 15s reel
HIGGSFIELD_CREDITS_PER_CLIP = 20

# Words to strip from B-roll queries — referring to a specific person makes Higgsfield
# generate random foreign actors that don't look like Jay.
PERSON_WORDS = {
    "jay", "person", "presenter", "host", "speaker", "man", "guy",
    "him", "his", "he", "actor", "performer", "anchor", "narrator",
    "talking", "speaking", "looks", "look", "looking", "nodding", "smiling",
    "tight", "frame", "camera", "shot", "close-up", "closeup", "medium",
}


def fetch_broll(script, output_folder):
    """
    Generate or download a B-roll clip for each segment that needs one.
    Saves broll_01.mp4, broll_02.mp4, etc. into output_folder.
    Returns list of result dicts.
    """
    segments = script.get("script_table", [])
    output_folder = Path(output_folder)
    output_folder.mkdir(parents=True, exist_ok=True)
    results = []
    used_real = set()
    _used_pexels_urls.clear()   # reset dedup tracker for this run

    # Scan real-footage folder once
    real_dir = _get_real_broll_dir()
    real_catalog = _scan_real_broll(real_dir)
    if real_catalog:
        print(f"[B-roll] Found {len(real_catalog)} real Jay clips in {real_dir}")
    else:
        print(f"[B-roll] No real-footage folder configured (set JAY_BROLL_DIR or create broll_real/)")

    per_segment = REAL_BROLL_PER_SEGMENT + HIGGSFIELD_BROLL_PER_SEGMENT + PEXELS_BROLL_PER_SEGMENT
    total = len(segments) * per_segment
    hf_total = len(segments) * HIGGSFIELD_BROLL_PER_SEGMENT
    credits = hf_total * HIGGSFIELD_CREDITS_PER_CLIP
    print(f"[B-roll] Plan: {REAL_BROLL_PER_SEGMENT} real + {HIGGSFIELD_BROLL_PER_SEGMENT} Veo + {PEXELS_BROLL_PER_SEGMENT} Pexels per segment × {len(segments)} = {total} clips")
    print(f"[B-roll] Higgsfield Veo credits: ~{credits} (~${credits * 0.015:.2f})")

    clip_num = 0

    def _save_real(dest, src_path):
        try:
            shutil.copy2(src_path, dest)
            return True
        except Exception as e:
            print(f"[B-roll] Failed to copy {src_path.name}: {e}")
            return False

    for i, segment in enumerate(segments):
        # Slot type 1: REAL FOOTAGE (priority — best quality, free, authentic Jay)
        for j in range(REAL_BROLL_PER_SEGMENT):
            clip_num += 1
            dest = output_folder / f"broll_{clip_num:02d}.mp4"
            query = _build_query(segment, script, variant=j)

            real_match = _find_real_broll(query, real_catalog, used_real)
            if real_match:
                used_real.add(str(real_match))
                if _save_real(dest, real_match):
                    size_kb = dest.stat().st_size // 1024
                    print(f"[B-roll] {clip_num}/{total} (seg {i+1}, real): \"{query}\" → {real_match.name} ({size_kb} KB) ✓")
                    results.append({"segment": i, "query": query, "local_path": str(dest), "status": "done", "source": "real"})
                    continue

            # No real match → fall back DIRECTLY to Pexels (Veo disabled per user)
            print(f"[B-roll] {clip_num}/{total} (seg {i+1}, real→Pexels fallback): \"{query}\"")
            success = _pexels_download(query, dest)
            source = "pexels-realfallback"
            if success:
                size_kb = dest.stat().st_size // 1024
                print(f"[B-roll] Saved: {dest.name} ({size_kb} KB, {source})")
                results.append({"segment": i, "query": query, "local_path": str(dest), "status": "done", "source": source})
            else:
                results.append({"segment": i, "query": query, "local_path": None, "status": "failed"})

        # Slot type 2: HIGGSFIELD VEO (AI-generated, no people, no text)
        for j in range(HIGGSFIELD_BROLL_PER_SEGMENT):
            clip_num += 1
            dest = output_folder / f"broll_{clip_num:02d}.mp4"
            query = _build_query(segment, script, variant=REAL_BROLL_PER_SEGMENT + j)
            print(f"[B-roll] {clip_num}/{total} (seg {i+1}, Veo): \"{query}\"")

            success = _generate_higgsfield(query, dest)
            source = "higgsfield"
            if not success:
                success = _pexels_download(query, dest)
                source = "pexels-fallback"
            if success:
                size_kb = dest.stat().st_size // 1024
                print(f"[B-roll] Saved: {dest.name} ({size_kb} KB, {source})")
                results.append({"segment": i, "query": query, "local_path": str(dest), "status": "done", "source": source})
            else:
                results.append({"segment": i, "query": query, "local_path": None, "status": "failed"})

        # Slot type 3: PEXELS filler
        for k in range(PEXELS_BROLL_PER_SEGMENT):
            clip_num += 1
            dest = output_folder / f"broll_{clip_num:02d}.mp4"
            variant_idx = REAL_BROLL_PER_SEGMENT + HIGGSFIELD_BROLL_PER_SEGMENT + k
            query = _build_query(segment, script, variant=variant_idx)
            print(f"[B-roll] {clip_num}/{total} (seg {i+1}, Pexels): \"{query}\"")

            success = _pexels_download(query, dest)
            if success:
                size_kb = dest.stat().st_size // 1024
                print(f"[B-roll] Saved: {dest.name} ({size_kb} KB, pexels)")
                results.append({"segment": i, "query": query, "local_path": str(dest), "status": "done", "source": "pexels"})
            else:
                results.append({"segment": i, "query": query, "local_path": None, "status": "failed"})

    done = sum(1 for r in results if r["status"] == "done")
    real_count = sum(1 for r in results if r.get("source") == "real")
    print(f"[B-roll] {done}/{total} clips ({real_count} real, {done - real_count} AI/stock)")
    return results


def _build_query(segment, script, variant=0):
    """
    Build a B-roll search/prompt query, biased toward objects, environments, and
    actions — NOT people. Strips person references so we don't generate fake actors
    that don't look like Jay.

    Multiple variants produce DIFFERENT queries so each B-roll slot searches for
    something distinct (avoids Pexels/real-clip duplication).
    """
    visual = segment.get("visual", "").strip()
    vo = segment.get("vo", "").strip()
    topic_title = (script.get("title") or "").strip()

    visual_keywords = _extract_keywords(visual, max_words=8) if visual else []
    vo_keywords = _extract_keywords(vo, max_words=16)
    topic_kw = _extract_keywords(topic_title, max_words=3)

    # Variants 0-6 each pull a DIFFERENT keyword slice so the 7 slots per segment
    # don't all search the same query.
    variants = [
        # 0: visual description's concrete words
        " ".join(visual_keywords[:5]) or " ".join(vo_keywords[:5]),
        # 1: first 5 VO keywords
        " ".join(vo_keywords[:5]),
        # 2: middle slice
        " ".join(vo_keywords[3:8]),
        # 3: end slice + topic
        " ".join((topic_kw + vo_keywords[-5:])[:6]),
        # 4: topic + first VO keyword
        " ".join((topic_kw + vo_keywords[:3])),
        # 5: visual keywords later half + topic
        " ".join((visual_keywords[3:] + topic_kw)[:5]),
        # 6: mid VO slice (offset)
        " ".join(vo_keywords[5:10]),
    ]
    fallbacks = ["modern office workspace", "office workplace minimal",
                 "technology innovation", "abstract gradient", "city skyline aerial",
                 "minimalist desk setup", "blurred motion lights"]

    q = variants[variant % len(variants)].strip()
    if not q:
        q = fallbacks[variant % len(fallbacks)]
    return q


def _extract_keywords(text, max_words=12):
    """Pull keywords from text. Strips stopwords AND person/camera-direction words."""
    stopwords = {"a", "an", "the", "and", "or", "but", "in", "on", "at", "to",
                 "for", "of", "with", "as", "it", "is", "are", "be", "most",
                 "still", "just", "that", "this", "they", "you", "we", "our",
                 "from", "have", "has", "was", "were", "will", "would", "their",
                 "what", "when", "where", "which", "while", "after", "before"}
    blocked = stopwords | PERSON_WORDS
    words = [w.lower() for w in re.sub(r"[^\w\s]", "", text).split()
             if w.lower() not in blocked and len(w) > 3]
    return words[:max_words]


# ── Real footage matching (highest priority) ──────────────────────────────────

def _get_real_broll_dir():
    """Return the configured Jay real-footage folder, or None if not set/missing."""
    env = os.environ.get("JAY_BROLL_DIR", "").strip()
    if env:
        p = Path(env)
        return p if p.exists() and p.is_dir() else None
    # Default: Jay Pipeline/broll_real/
    default = Path(__file__).parent.parent / "broll_real"
    return default if default.exists() and default.is_dir() else None


def _scan_real_broll(broll_dir):
    """Recursively scan the real-footage folder. Returns list of (path, keywords_set).
    Keywords come from BOTH the filename stem AND the parent folder names — so
    organising clips into folders like 'Jay on laptop/' is enough; you don't
    need to rename every file."""
    if not broll_dir:
        return []
    broll_dir = Path(broll_dir)
    catalog = []
    for p in sorted(broll_dir.rglob("*")):
        if not p.is_file():
            continue
        if p.suffix.lower() not in (".mp4", ".mov", ".m4v"):
            continue
        if p.name.startswith("."):
            continue

        # Collect keywords from filename + every parent folder up to (but not
        # including) broll_dir itself.
        sources = [p.stem]
        for parent in p.parents:
            if parent == broll_dir:
                break
            sources.append(parent.name)

        # Strip generic noise tokens that don't help matching (filenames + boilerplate)
        noise = {"img", "mov", "mp4", "the", "and", "video", "videos", "footage",
                 "clip", "clips", "jay", "dji", "mimo", "glamour", "raw",
                 "edited", "final"}
        tokens = set()
        for s in sources:
            for t in re.split(r"[_\-\s\(\)\.]+", s.lower()):
                # skip pure-numeric tokens like "20250212" or "1739387279571"
                if len(t) > 2 and not t.isdigit() and t not in noise:
                    tokens.add(t)
        if tokens:
            catalog.append((p, tokens))
    return catalog


def _find_real_broll(query, catalog, used):
    """Pick the best-matching real footage file for a query, that hasn't been used yet.
    Returns Path or None.
    Score = (overlap_count, -len(file_words)) — prefers more matches, then prefers
    folders with FEWER tags (more specific). E.g. 'Jay on laptop' (1 tag: laptop)
    beats 'Big Office Opening' (3 tags) when query has 'laptop office'."""
    if not catalog:
        return None
    query_words = set(_extract_keywords(query, max_words=15))
    if not query_words:
        return None

    best_path, best_key = None, (0, 0)
    for path, file_words in catalog:
        if str(path) in used:
            continue
        overlap = len(query_words & file_words)
        if overlap == 0:
            continue
        # Higher overlap is better; among ties, fewer tags = more specific match
        key = (overlap, -len(file_words))
        if key > best_key:
            best_key = key
            best_path = path
    return best_path


# ── Higgsfield Veo 3.1 Lite ───────────────────────────────────────────────────
# (Switched from minimax_hailuo because Higgsfield's Minimax 2.3 server is broken
#  — every request returns status:failed. Veo 3.1 Lite is text-to-video, fast,
#  and works reliably for batched B-roll generation.)

def _find_higgsfield():
    candidates = [
        Path.home() / ".local/bin/higgsfield",
        Path("/usr/local/bin/higgsfield"),
        Path("/opt/homebrew/bin/higgsfield"),
    ]
    for p in candidates:
        if p.exists():
            return str(p)
    return shutil.which("higgsfield")


def _generate_higgsfield(query, dest_path):
    """Generate a B-roll clip using Higgsfield Veo 3.1 Lite. Returns True on success.

    HARD-DISABLED: Veo is off by user request. Returns False immediately without
    making any Higgsfield CLI call. To re-enable: delete the early return below.
    """
    print(f"[B-roll] Veo skipped (disabled by user) for query: \"{query[:60]}\"")
    return False
    # --- unreachable below; preserved for if/when Veo is re-enabled ---
    hf = _find_higgsfield()
    if not hf:
        return False

    prompt = (
        f"Cinematic B-roll: {query}. "
        "NO PEOPLE visible. NO FACES. NO HUMAN HANDS unless explicitly required. "
        "Show ONLY: objects, environments, abstract scenes, textures, landscapes. "
        "NO TEXT, NO WRITING, NO LETTERS anywhere in frame — no signs, no documents, "
        "no whiteboards, no labels, no logos, no on-screen text, no subtitles, no books. "
        "If a screen, laptop, or phone is shown, it must be either off, or display only "
        "abstract colors/gradients (NO readable content, NO websites, NO code). "
        "Subtle camera motion only — slow push-in or gentle pan. Vertical 9:16 portrait. "
        "Professional cinematography, depth of field, clean composition. No watermarks."
    )

    cmd = [
        hf, "generate", "create", "veo3_1_lite",
        "--prompt", prompt,
        "--aspect_ratio", "9:16",
        "--duration", "6",
        "--wait", "--wait-timeout", "8m", "--json",
    ]

    try:
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=540)

        if result.returncode != 0:
            print(f"[B-roll] Higgsfield CLI error: {result.stderr[:200]}")
            return False

        data = json.loads(result.stdout.strip())
        if isinstance(data, list):
            data = data[0]

        if data.get("status") == "failed":
            print(f"[B-roll] Higgsfield Veo job failed (server-side, content moderation or quota)")
            return False

        video_url = data.get("result_url") or data.get("url")
        if not video_url:
            return False

        return _download_video(video_url, dest_path)

    except Exception as e:
        print(f"[B-roll] Higgsfield exception: {e}")
        return False


# ── Pexels fallback ───────────────────────────────────────────────────────────

# Track URLs used within a single pipeline run so we don't download the same
# clip twice when different queries happen to return the same generic result.
_used_pexels_urls = set()


def _pexels_download(query, dest_path):
    """Search Pexels and download the best portrait video clip. Returns True on success.
    Skips clips we've already downloaded earlier in this run."""
    api_key = os.environ.get("PEXELS_API_KEY")
    if not api_key:
        return False

    # Use the raw query as-is so different segments get different searches.
    # (Earlier we appended 'closeup object abstract' to every query — that made
    # every search nearly identical and Pexels kept returning the same clip.)
    short_query = " ".join(query.split()[:4])

    try:
        r = requests.get(
            PEXELS_API,
            headers={"Authorization": api_key},
            params={
                "query": short_query,
                "per_page": 15,                # Pull more, then filter
                "orientation": "portrait",
                "size": "medium",
                "min_duration": 5,             # Skip super-short flash clips
            },
            timeout=15,
        )
        r.raise_for_status()
        videos = r.json().get("videos", [])

        # Sort by duration (mid-length clips feel more substantive than 2-sec shots)
        # then by view count (popular = usually higher quality)
        def quality_score(v):
            duration = v.get("duration", 0)
            # Prefer clips 5-15 seconds (long enough to feel real, not too long to be noise)
            duration_score = 1.0 if 5 <= duration <= 15 else 0.5
            return duration_score

        videos.sort(key=quality_score, reverse=True)

        for video in videos:
            file_url = _pick_pexels_file(video.get("video_files", []))
            if not file_url:
                continue
            # Skip if we already used this exact clip in this run
            if file_url in _used_pexels_urls:
                continue
            if _download_video(file_url, dest_path):
                _used_pexels_urls.add(file_url)
                return True
            return False

        # Every candidate already used or failed — accept a reused one as last resort
        for video in videos:
            file_url = _pick_pexels_file(video.get("video_files", []))
            if file_url and _download_video(file_url, dest_path):
                return True
        return False

    except Exception as e:
        print(f"[B-roll] Pexels error: {e}")
        return False


def _pick_pexels_file(video_files):
    """Choose best quality portrait file from Pexels response."""
    portrait = [f for f in video_files if f.get("height", 0) >= f.get("width", 1)]
    candidates = portrait if portrait else video_files
    hd = [f for f in candidates if 720 <= f.get("height", 0) <= 1080]
    chosen = hd[0] if hd else (candidates[0] if candidates else None)
    return chosen.get("link") if chosen else None


# ── Shared download ───────────────────────────────────────────────────────────

def _download_video(url, dest_path):
    """Download a video URL to a local file. Returns True on success."""
    try:
        with requests.get(url, stream=True, timeout=120) as r:
            r.raise_for_status()
            with open(dest_path, "wb") as f:
                shutil.copyfileobj(r.raw, f)
        return True
    except Exception as e:
        print(f"[B-roll] Download error: {e}")
        return False
