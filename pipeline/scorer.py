"""
Topic Scorer — uses Claude to score and rank topics for a 60-second CEO-focused Reel.
Returns the top 3 topics with hooks and reasoning.
"""

import anthropic
import os
import json
import re


def score_topics(topics):
    """
    Score a list of raw topics using Claude and return the top 3.
    Each topic gets scored on: timeliness, CEO resonance, 60s format fit, viral potential.
    """
    if not topics:
        return []

    client = anthropic.Anthropic(api_key=os.environ["ANTHROPIC_API_KEY"])

    # Build topic list for the prompt
    topic_lines = "\n".join([
        f"{i+1}. [{t['source']}] {t['title']} (engagement score: {t['engagement']})"
        for i, t in enumerate(topics)
    ])

    prompt = f"""You are the content strategist for Jackson Yew, an AI business advisor with a growing Instagram audience of CEOs and business owners. Jackson posts daily 60-second Reels in a punchy, news-driven format with a clear business angle.

Today's trending AI topics (scraped from Reddit, Hacker News, Product Hunt):
{topic_lines}

Score the top 5 topics on these 4 criteria (1–10 each):

1. **Timeliness** — Is this genuinely new/breaking in the last 24–48h? (not old news repackaged)
2. **CEO Resonance** — Does this directly affect how business leaders think about or use AI? Would a busy CEO stop scrolling for this?
3. **60-Second Format Fit** — Can this be told as a sharp hook + story + insight in 60 seconds? (avoid deeply technical or niche topics)
4. **Viral Potential** — Does it have a surprising, counterintuitive, or alarming angle that makes people want to share it?

For each topic also write:
- A **hook line** — the very first sentence Jackson would say (one shocking/surprising statement, no intro fluff)
- A **brief reason** for the score

Return ONLY a valid JSON array with the top 5 topics, sorted by total score descending. No markdown, no explanation outside the JSON.

Format:
[
  {{
    "title": "original title exactly as given",
    "source": "source name",
    "timeliness": 8,
    "ceo_resonance": 9,
    "format_fit": 8,
    "viral_potential": 9,
    "total": 34,
    "hook": "The one sentence Jackson opens with",
    "reason": "One sentence explaining why this scored well"
  }}
]"""

    try:
        response = client.messages.create(
            model="claude-opus-4-6",
            max_tokens=1500,
            messages=[{"role": "user", "content": prompt}],
        )

        text = response.content[0].text.strip()

        # Extract JSON array from response
        match = re.search(r"\[[\s\S]*\]", text)
        if not match:
            print(f"[Scorer] No JSON found in response: {text[:200]}")
            return _fallback_top3(topics)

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
        print(f"[Scorer] Claude scoring error: {e}")
        return _fallback_top3(topics)


def _fallback_top3(topics):
    """Fallback: return top 3 by engagement with placeholder scores."""
    top = topics[:3]
    result = []
    for t in top:
        result.append({
            **t,
            "timeliness": 7,
            "ceo_resonance": 7,
            "format_fit": 7,
            "viral_potential": 7,
            "total": 28,
            "hook": t["title"],
            "reason": "Auto-selected by engagement score (Claude scoring unavailable)",
        })
    return result
