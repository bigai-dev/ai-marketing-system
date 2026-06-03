"""
Topic Scorer — uses DeepSeek to score and rank topics for a 60-second CEO-focused Reel.
Returns the top 3 topics with hooks and reasoning.
"""

from openai import OpenAI
import os
import json
import re


def score_topics(topics):
    """
    Score a list of raw topics using DeepSeek and return the top 3.
    Each topic gets scored on: timeliness, CEO resonance, 60s format fit, viral potential.
    """
    if not topics:
        return []

    client = OpenAI(
        api_key=os.environ["DEEPSEEK_API_KEY"],
        base_url=os.environ.get("DEEPSEEK_BASE_URL") or "https://api.deepseek.com",
    )

    creator_name = os.environ.get("CREATOR_NAME") or "the creator"
    creator_bio = os.environ.get("CREATOR_BIO") or "an Instagram content creator"
    creator_audience = os.environ.get("CREATOR_AUDIENCE") or "viewers interested in AI and technology"

    # Build topic list for the prompt
    topic_lines = "\n".join([
        f"{i+1}. [{t['source']}] {t['title']} (engagement score: {t['engagement']})"
        for i, t in enumerate(topics)
    ])

    prompt = f"""You are the content strategist for {creator_name}, {creator_bio}, with a growing Instagram audience of {creator_audience}. {creator_name} posts daily 15-second short-form Reels — quick AI × Vibe Coding tips with a clear takeaway for the audience.

{creator_name}'s niche is AI × Vibe Coding — AI-assisted development tools (Cursor, Claude Code, Windsurf, v0, Lovable, Bolt.new, Replit Agent), no-code/low-code AI builders, and the broader culture of non-developers shipping software through AI. STRONGLY PREFER topics at this intersection over pure AI research, generic tech news, or topics that don't connect to building/shipping with AI.

Today's trending topics (scraped from Reddit, Hacker News, Product Hunt):
{topic_lines}

Score the top 5 topics on these 4 criteria (1–10 each):

1. **Timeliness** — Is this genuinely new/breaking in the last 24–48h? (not old news repackaged)
2. **Audience Resonance** — Does this resonate with {creator_audience} interested in AI × Vibe Coding? Penalize topics that don't connect to building/shipping with AI tools.
3. **15-Second Format Fit** — Can this be told as a sharp hook + one valuable nugget in 15 seconds? Penalize topics needing extensive setup or context.
4. **Viral Potential** — Does it have a surprising, counterintuitive, or alarming angle that makes people want to share it?

For each topic also write:
- A **hook line** — the very first sentence {creator_name} would say (one shocking/surprising statement, no intro fluff)
- A **brief reason** for the score

Return ONLY a valid JSON array with EXACTLY 5 topic entries (no more, no less), sorted by total score descending. Keep each "hook" under 25 words and each "reason" under 25 words. No markdown, no explanation outside the JSON.

Format:
[
  {{
    "title": "original title exactly as given",
    "source": "source name",
    "timeliness": 8,
    "audience_resonance": 9,
    "format_fit": 8,
    "viral_potential": 9,
    "total": 34,
    "hook": "The one sentence {creator_name} opens with",
    "reason": "One sentence explaining why this scored well"
  }}
]"""

    try:
        response = client.chat.completions.create(
            model=os.environ.get("DEEPSEEK_MODEL") or "deepseek-v4-flash",
            max_tokens=6000,
            messages=[{"role": "user", "content": prompt}],
        )

        text = response.choices[0].message.content.strip()
        finish_reason = response.choices[0].finish_reason
        print(f"[Scorer] DeepSeek finished: {finish_reason} ({len(text)} chars)")

        # Extract JSON array from response
        match = re.search(r"\[[\s\S]*\]", text)
        if not match:
            # Show start AND end of response so we can see where it cut off
            print(f"[Scorer] No JSON array found. First 200: {text[:200]!r}")
            print(f"[Scorer] Last 200 chars: {text[-200:]!r}")
            reason = "DeepSeek response truncated" if finish_reason == "length" else "DeepSeek returned malformed JSON"
            return _fallback_top3(topics, reason)

        scored = json.loads(match.group())

        # Re-attach original URL and engagement data
        title_map = {t["title"]: t for t in topics}
        for s in scored:
            orig = title_map.get(s["title"], {})
            s["url"] = orig.get("url", "")
            s["engagement"] = orig.get("engagement", 0)
            s["text"] = orig.get("text", "")

        return scored[:3]

    except Exception as e:
        print(f"[Scorer] DeepSeek scoring error: {e}")
        return _fallback_top3(topics, f"DeepSeek {type(e).__name__}")


def _fallback_top3(topics, error_reason="DeepSeek scoring unavailable"):
    """Fallback: return top 3 by engagement with placeholder scores.

    error_reason is surfaced in the UI 'reason' field so the user knows WHY
    scoring fell back (e.g. 'DeepSeek RateLimitError', 'malformed JSON').
    """
    top = topics[:3]
    result = []
    for t in top:
        result.append({
            **t,
            "timeliness": 7,
            "audience_resonance": 7,
            "format_fit": 7,
            "viral_potential": 7,
            "total": 28,
            "hook": t["title"],
            "reason": f"Auto-selected by engagement score ({error_reason})",
        })
    return result
