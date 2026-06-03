"""
Topic Scraper — pulls trending AI + Vibe Coding topics from Hacker News, Product Hunt, and (optionally) Reddit.

Hacker News and Product Hunt need NO keys.
Reddit now blocks anonymous access, so it's only used if you add free Reddit API
keys to your .env (REDDIT_CLIENT_ID + REDDIT_CLIENT_SECRET). Without them, Reddit
is skipped automatically and the other two sources are used.
"""

import os
import requests
import json
import re
from datetime import datetime, timedelta


HEADERS = {
    "User-Agent": "Jay-Content-Pipeline/1.0 (content research bot)"
}

AI_KEYWORDS = [
    # Core AI
    "ai", "artificial intelligence", "gpt", "llm", "claude", "openai", "anthropic",
    "gemini", "mistral", "agent", "automation", "machine learning", "neural",
    "copilot", "chatgpt", "model", "inference", "fine-tuning", "rag",
    "mcp", "sora", "midjourney", "stable diffusion", "hugging face",
    # Vibe Coding — AI-assisted development tools and culture
    "vibe coding", "vibe code", "ai coding", "ai-assisted", "ai pair programming",
    "claude code", "cursor ai", "cursor ide", "windsurf", "bolt.new", "v0.dev",
    "lovable", "replit agent", "code generation", "no-code", "low-code",
]


def is_ai_topic(text):
    text_lower = text.lower()
    return any(kw in text_lower for kw in AI_KEYWORDS)


def _reddit_token():
    """Get a Reddit app-only access token IF the user has added free Reddit keys.

    Returns None when keys are absent — in that case Reddit is simply skipped.
    """
    cid = os.environ.get("REDDIT_CLIENT_ID")
    csecret = os.environ.get("REDDIT_CLIENT_SECRET")
    if not cid or not csecret:
        return None
    try:
        r = requests.post(
            "https://www.reddit.com/api/v1/access_token",
            auth=(cid, csecret),
            data={"grant_type": "client_credentials"},
            headers=HEADERS,
            timeout=12,
        )
        if r.status_code == 200:
            return r.json().get("access_token")
        print(f"[Scraper] Reddit auth failed: HTTP {r.status_code}")
    except Exception as e:
        print(f"[Scraper] Reddit auth error: {e}")
    return None


def scrape_reddit():
    """Scrape Reddit — only runs if Reddit API keys are configured (it's free to set up).

    Reddit blocks anonymous .json access now, so without keys this returns nothing
    and the pipeline relies on Hacker News + Product Hunt instead.
    """
    token = _reddit_token()
    if not token:
        print("[Scraper] Reddit skipped (no REDDIT_CLIENT_ID/SECRET in .env)")
        return []

    auth_headers = {**HEADERS, "Authorization": f"bearer {token}"}
    topics = []
    # Each tuple: (subreddit, sort, timeframe, min_upvotes).
    # Smaller subs get a lower upvote threshold; huge subs get a stricter one.
    subreddits = [
        # Core AI news
        ("artificial", "top", "day", 50),
        ("AItools", "top", "day", 30),
        ("OpenAI", "hot", "day", 50),
        ("technology", "top", "day", 100),
        # Vibe Coding builder communities
        ("cursor", "top", "day", 20),
        ("ClaudeAI", "top", "day", 20),
        ("ChatGPTCoding", "top", "day", 20),
        # SME / builder audience subs
        ("IndieHackers", "top", "day", 30),
        ("SaaS", "top", "day", 30),
        ("Entrepreneur", "top", "day", 50),
    ]

    for sub, sort, timeframe, min_upvotes in subreddits:
        try:
            # oauth.reddit.com is the authenticated host that still serves listings
            url = f"https://oauth.reddit.com/r/{sub}/{sort}?t={timeframe}&limit=8"
            r = requests.get(url, headers=auth_headers, timeout=12)
            if r.status_code != 200:
                continue

            data = r.json()
            posts = data.get("data", {}).get("children", [])

            for post in posts:
                p = post["data"]
                title = p.get("title", "")
                score = p.get("score", 0)
                comments = p.get("num_comments", 0)

                if score < min_upvotes:
                    continue
                if not is_ai_topic(title):
                    continue

                topics.append({
                    "title": title,
                    "source": f"Reddit r/{sub}",
                    "url": f"https://reddit.com{p.get('permalink', '')}",
                    "engagement": score + (comments * 3),
                    "upvotes": score,
                    "comments": comments,
                    "text": p.get("selftext", "")[:400].strip(),
                })
        except Exception as e:
            print(f"[Scraper] Reddit r/{sub} error: {e}")

    return topics


# Hacker News is searched one keyword at a time and the results merged.
# (Searching all keywords at once makes the API require EVERY word in one story,
#  which matches almost nothing.)
HN_QUERIES = [
    "AI", "LLM", "GPT", "Claude", "AI agent",
    "Cursor", "vibe coding", "AI coding", "open source AI", "Anthropic",
]


def scrape_hackernews():
    topics = []
    seen_ids = set()
    since = int((datetime.utcnow() - timedelta(hours=48)).timestamp())

    for q in HN_QUERIES:
        try:
            url = (
                "https://hn.algolia.com/api/v1/search"
                f"?query={requests.utils.quote(q)}"
                "&tags=story"
                f"&numericFilters=created_at_i>{since},points>25"
                "&hitsPerPage=15"
            )
            r = requests.get(url, timeout=12)
            if r.status_code != 200:
                continue

            for hit in r.json().get("hits", []):
                oid = hit.get("objectID")
                if oid in seen_ids:
                    continue

                title = hit.get("title", "")
                points = hit.get("points", 0)
                comments = hit.get("num_comments", 0)

                if not title or points < 25:
                    continue
                if not is_ai_topic(title):
                    continue

                seen_ids.add(oid)
                topics.append({
                    "title": title,
                    "source": "Hacker News",
                    "url": hit.get("url") or f"https://news.ycombinator.com/item?id={oid}",
                    "engagement": points + (comments * 3),
                    "upvotes": points,
                    "comments": comments,
                    "text": "",
                })
        except Exception as e:
            print(f"[Scraper] HackerNews query '{q}' error: {e}")

    return topics


def scrape_producthunt():
    topics = []
    try:
        import feedparser
        # Product Hunt's feed lives at /feed now (the old /feed.xml returns 404).
        feed = feedparser.parse("https://www.producthunt.com/feed")
        for entry in feed.entries[:25]:
            title = entry.get("title", "")
            summary = entry.get("summary", "")
            combined = f"{title} {summary}"

            if not is_ai_topic(combined):
                continue

            topics.append({
                "title": title,
                "source": "Product Hunt",
                "url": entry.get("link", ""),
                "engagement": 80,
                "upvotes": 0,
                "comments": 0,
                "text": re.sub(r"<[^>]+>", "", summary)[:300].strip(),
            })
    except Exception as e:
        print(f"[Scraper] Product Hunt error: {e}")

    return topics


def deduplicate(topics):
    seen = set()
    unique = []
    for t in topics:
        # Normalize title for dedup
        key = re.sub(r"[^a-z0-9]", "", t["title"].lower())[:50]
        if key and key not in seen:
            seen.add(key)
            unique.append(t)
    return unique


def scrape_topics():
    """Main entry point — scrape all sources and return combined list."""
    print("[Scraper] Starting topic scrape...")

    all_topics = []

    reddit = scrape_reddit()
    all_topics.extend(reddit)
    print(f"[Scraper] Reddit: {len(reddit)} topics")

    hn = scrape_hackernews()
    all_topics.extend(hn)
    print(f"[Scraper] HN: {len(hn)} topics")

    ph = scrape_producthunt()
    all_topics.extend(ph)
    print(f"[Scraper] Product Hunt: {len(ph)} topics")

    unique = deduplicate(all_topics)
    print(f"[Scraper] Total unique AI topics found: {len(unique)}")

    # Sort by raw engagement before handing to scorer
    unique.sort(key=lambda x: x["engagement"], reverse=True)
    return unique[:30]  # Pass top 30 to scorer
