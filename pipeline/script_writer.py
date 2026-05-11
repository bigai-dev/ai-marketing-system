"""
Script Writer — generates a 60-second Reel script in the host's brand voice,
using a reference-creator format learned from sample transcripts.
Loads reference transcripts and the brand-voice guide at runtime.
"""

import anthropic
import os
import json
import re
import requests
from pathlib import Path


# Hardcoded CTA — always replaces the last segment's VO. Edit this line to change the wording.
CTA_TEMPLATE = "Follow along for more AI updates like this."


def load_transcripts():
    """Load all reference-creator transcripts from the configured folder."""
    transcript_dir = Path(
        os.environ.get(
            "TRANSCRIPTS_DIR",
            str(Path.home() / "reference_transcripts")
        )
    )

    transcripts = []

    if not transcript_dir.exists():
        print(f"[ScriptWriter] Transcripts folder not found: {transcript_dir}")
        return ""

    try:
        from pdfminer.high_level import extract_text as pdf_extract

        for pdf in sorted(transcript_dir.glob("*.pdf")):
            try:
                raw = pdf_extract(str(pdf))
                # Remove TurboScribe watermark
                raw = raw.replace(
                    "Transcribed by TurboScribe. Go Unlimited to remove this message.", ""
                ).strip()
                # Keep first 1000 chars per transcript (enough to capture style)
                title = pdf.stem[:70]
                transcripts.append(f"=== {title} ===\n{raw[:1000]}")
            except Exception as e:
                print(f"[ScriptWriter] Error reading {pdf.name}: {e}")

    except ImportError:
        print("[ScriptWriter] pdfminer not installed — transcript loading skipped")

    if transcripts:
        print(f"[ScriptWriter] Loaded {len(transcripts)} reference transcripts")

    return "\n\n".join(transcripts)


def load_brand_voice():
    """Load Jackson's brand voice guide."""
    voice_path = Path(
        os.environ.get(
            "BRAND_VOICE_PATH",
            str(Path.home() / "Library/CloudStorage/GoogleDrive-charlotte@funnelduo.com"
                "/My Drive/Charlotte claude/Framework"
                "/Jackson — Brand Voice (Observed Patterns).md")
        )
    )

    if voice_path.exists():
        return voice_path.read_text()

    print("[ScriptWriter] Brand voice file not found")
    return ""


def fetch_url_content(url, max_chars=1500):
    """Fetch article text from URL for topics that have no body text."""
    if not url:
        return ""
    try:
        r = requests.get(url, headers={"User-Agent": "Mozilla/5.0"}, timeout=10)
        if r.status_code != 200:
            return ""
        # Strip HTML tags
        text = re.sub(r"<[^>]+>", " ", r.text)
        # Collapse whitespace
        text = re.sub(r"\s+", " ", text).strip()
        return text[:max_chars]
    except Exception as e:
        print(f"[ScriptWriter] URL fetch failed ({url[:60]}): {e}")
        return ""


def generate_script(topic):
    """
    Generate a complete 60-second Reel script for Jackson.
    Returns a dict with title, hook_line, script_table, caption, cta_keyword.
    """
    client = anthropic.Anthropic(api_key=os.environ["ANTHROPIC_API_KEY"])

    transcripts = load_transcripts()
    brand_voice = load_brand_voice()

    topic_title = topic.get("title", "")
    topic_hook = topic.get("hook", "")
    topic_source = topic.get("source", "")
    topic_text = topic.get("text", "")

    # If we have no body text (common for HackerNews), fetch the article URL
    if not topic_text.strip():
        topic_url = topic.get("url", "")
        print(f"[ScriptWriter] No body text — fetching article: {topic_url[:80]}")
        topic_text = fetch_url_content(topic_url)

    prompt = f"""You are writing a 60-second Instagram Reel script for Jackson Yew.

Jackson is an AI business advisor. His audience: CEOs and founders who want to lead with AI, not follow it. His positioning: calm authority, practical insight, no hype.

━━━━━━━━━━━━━━━━━━━━━━━━
STEP 1 — STUDY THE REFERENCE FORMAT
━━━━━━━━━━━━━━━━━━━━━━━━
Below are real reference transcripts. Study the STRUCTURE and PACING — not the exact words.
Notice:
- Opens with ONE shocking/surprising fact. No intro. No "Hey guys." Cold start.
- Explains what happened in short, punchy sentences.
- Finds the non-obvious business angle — the thing nobody else is saying.
- Ends with a specific, actionable takeaway or prediction.
- Never uses jargon. Speaks to smart non-technical people.

{transcripts}

━━━━━━━━━━━━━━━━━━━━━━━━
STEP 2 — APPLY JACKSON'S BRAND VOICE (STRICT)
━━━━━━━━━━━━━━━━━━━━━━━━
{brand_voice}

━━━━━━━━━━━━━━━━━━━━━━━━
STEP 3 — TODAY'S TOPIC
━━━━━━━━━━━━━━━━━━━━━━━━
Title: {topic_title}
Source: {topic_source}
Hook suggestion: {topic_hook}
Context: {topic_text}

━━━━━━━━━━━━━━━━━━━━━━━━
YOUR TASK
━━━━━━━━━━━━━━━━━━━━━━━━
Write a 60-second Reel script using the reference FORMAT but Jackson's VOICE.

Structure (follow this timing exactly):
- 0:00–0:06: HOOK — One sentence. Surprising fact or shocking statement about what just happened. Cold start.
- 0:06–0:22: SITUATION — What exactly happened. Short punchy sentences. Facts only.
- 0:22–0:42: INSIGHT — The non-obvious angle. What this actually means for CEOs. The thing nobody else is saying.
- 0:42–0:55: ACTION — What a smart CEO should do about this. Specific. Practical. Confident.
- 0:55–1:00: CTA — Simple. "Follow for more." or similar.

Jackson voice rules (every rule must be followed):
- Short standalone fragments. Period between them. No em-dashes.
- No exclamation marks. No emoji. No rhetorical questions.
- Specific numbers and exact names always. Never vague ("a few companies" → name them).
- Starts cold. No "Today I want to tell you about" preambles.
- Sounds like he's recalling something out loud, not reading a script.
- CEO-positioned: not a hacker tip, a business insight.

CRITICAL LENGTH CONSTRAINT:
- TOTAL VO across all segments must be 140-160 words MAX.
- This is a 60-second reel — at natural TTS pace (~150 wpm), 150 words is the limit.
- Do NOT exceed this — Jackson should sound calm and unhurried, not rushed.
- Each segment word budget:
  · 0:00–0:06 HOOK: 14-18 words (one sentence)
  · 0:06–0:22 SITUATION: 35-45 words
  · 0:22–0:42 INSIGHT: 50-60 words (this is the meat — densest)
  · 0:42–0:55 ACTION: 30-35 words
  · 0:55–1:00 CTA: do not write (will be auto-filled)

Visual instructions: suggest practical, filmable B-roll for a solo creator. Think screen recordings, close-ups, Jackson talking to camera. No expensive studio shots.

Return ONLY valid JSON. No markdown fences. No explanation.

{{
  "title": "Short punchy video title (for Google Drive filing)",
  "hook_line": "The exact first sentence Jackson says",
  "duration_seconds": 60,
  "script_table": [
    {{
      "time": "0:00–0:06",
      "vo": "Exact words Jackson speaks",
      "visual": "What the viewer sees on screen"
    }}
  ],
  "caption": "Instagram caption in Jackson's voice (3–6 short paragraphs, no bullet points, ends with CTA keyword prompt)",
  "cta_keyword": "ONE WORD for DM automation (e.g. STRATEGY, CEO, AI, AGENT)"
}}"""

    response = client.messages.create(
        model="claude-opus-4-6",
        max_tokens=3000,
        messages=[{"role": "user", "content": prompt}],
    )

    text = response.content[0].text.strip()

    # Extract JSON
    match = re.search(r"\{[\s\S]*\}", text)
    if match:
        try:
            result = json.loads(match.group())

            # Force the last script segment's VO to be the CTA template
            table = result.get("script_table") or []
            if table:
                table[-1]["vo"] = CTA_TEMPLATE
                print(f"[ScriptWriter] CTA replaced with template: \"{CTA_TEMPLATE}\"")

            print(f"[ScriptWriter] Script generated: {result.get('title', '?')}")
            return result
        except json.JSONDecodeError as e:
            print(f"[ScriptWriter] JSON parse error: {e}")
            return {"raw": text, "title": topic_title, "error": str(e)}

    return {"raw": text, "title": topic_title}


# ── Update visuals + timing after user edits the VO ───────────────────────────

def update_visuals_and_timing(script, topic):
    """
    Given a script with user-edited VO text, regenerate ONLY the time + visual
    columns to match. User's VO, hook_line, caption, cta_keyword are untouched.

    Total duration is recomputed proportionally to word count (target 60s).
    Visuals are rewritten by Claude to be practical, filmable cutaway descriptions
    that match each segment's new VO content.
    """
    client = anthropic.Anthropic(api_key=os.environ["ANTHROPIC_API_KEY"])

    table = script.get("script_table") or []
    if not table:
        return script

    # Recompute timing first (proportional to word count, target ~60s total)
    target_duration = 60
    word_counts = [max(1, len((seg.get("vo") or "").split())) for seg in table]
    total_words = sum(word_counts)
    durations = [round(target_duration * w / total_words) for w in word_counts]
    # Adjust so durations sum to target exactly
    diff = target_duration - sum(durations)
    if diff != 0:
        durations[-1] += diff
    if durations[-1] < 3:
        durations[-2] += durations[-1] - 3
        durations[-1] = 3

    cursor = 0
    new_times = []
    for d in durations:
        start, end = cursor, cursor + d
        new_times.append(f"{start//60}:{start%60:02d}–{end//60}:{end%60:02d}")
        cursor = end

    # Now ask Claude to write fresh visuals for each segment based on the new VO
    topic_title = (script.get("title") or topic.get("title") or "").strip()
    segments_for_prompt = "\n".join(
        f"  Segment {i+1} ({new_times[i]}, {durations[i]}s): \"{seg.get('vo', '')}\""
        for i, seg in enumerate(table)
    )

    prompt = f"""For this 60-second Reel script, write a fresh "visual" description for each segment.

Topic: {topic_title}

Segments (with user-edited VO):
{segments_for_prompt}

Rules for each visual description:
- Practical, filmable B-roll for a solo creator
- Match the segment's VO content closely
- Avoid mentioning "Jackson" or "the presenter" by name — describe scenes / objects / actions
- Examples: "Close-up of hands typing on a laptop, code visible on screen", "Aerial shot of a city skyline at dusk", "Slow pan over a desk with notebook and coffee"
- Keep each visual description under 120 characters

Return ONLY valid JSON. No markdown, no explanation. Format:
{{
  "visuals": [
    "visual description for segment 1",
    "visual description for segment 2",
    ...
  ]
}}
"""

    response = client.messages.create(
        model="claude-opus-4-6",
        max_tokens=1500,
        messages=[{"role": "user", "content": prompt}],
    )
    text = response.content[0].text.strip()
    match = re.search(r"\{[\s\S]*\}", text)
    visuals = []
    if match:
        try:
            visuals = json.loads(match.group()).get("visuals", [])
        except json.JSONDecodeError:
            visuals = []

    # Merge new time + visual back into the original script_table (keep VO untouched)
    new_table = []
    for i, seg in enumerate(table):
        new_table.append({
            **seg,
            "time": new_times[i],
            "visual": visuals[i] if i < len(visuals) else seg.get("visual", ""),
        })

    updated = dict(script)
    updated["script_table"] = new_table
    print(f"[ScriptWriter] Updated visuals + timing for {len(new_table)} segments")
    return updated
