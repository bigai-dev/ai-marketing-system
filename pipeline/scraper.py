"""
Topic Scraper — pulls trending AI topics from Reddit, Hacker News, and Product Hunt.
No API keys required for any of these sources.
"""

import requests
import json
import re
from datetime import datetime, timedelta


HEADERS = {
    "User-Agent": "Jackson-Content-Pipeline/1.0 (content research bot)"
}

AI_KEYWORDS = [
    "ai", "artificial intelligence", "gpt", "llm", "claude", "openai", "anthropic",
    "gemini", "mistral", "agent", "automation", "machine learning", "neural",
    "copilot", "chatgpt", "model", "inference", "fine-tuning", "rag",
    "mcp", "sora", "midjourney", "stable diffusion", "hugging face"
]


def is_ai_topic(text):
    text_lower = text.lower()
    return any(kw in text_lower for kw in AI_KEYWORDS)


def scrape_reddit():
    topics = []
    subreddits = [
        ("artificial", "top", "day"),
        ("AItools", "top", "day"),
        ("OpenAI", "hot", "day"),
        ("MachineLearning", "top", "day"),
        ("singularity", "top", "day"),
        ("technology", "top", "day"),
    ]

    for sub, sort, timeframe in subreddits:
        try:
            url = f"https://www.reddit.com/r/{sub}/{sort}.json?t={timeframe}&limit=8"
            r = requests.get(url, headers=HEADERS, timeout=12)
            if r.status_code != 200:
                continue

            data = r.json()
            posts = data.get("data", {}).get("children", [])

            for post in posts:
                p = post["data"]
                title = p.get("title", "")
                score = p.get("score", 0)
                comments = p.get("num_comments", 0)

                if score < 50:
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


def scrape_hackernews():
    topics = []
    try:
        since = int((datetime.utcnow() - timedelta(hours=36)).timestamp())
        url = (
            "https://hn.algolia.com/api/v1/search"
            "?query=AI+artificial+intelligence+LLM"
            "&tags=story"
            f"&numericFilters=created_at_i>{since},points>30"
            "&hitsPerPage=15"
        )
        r = requests.get(url, timeout=12)
        if r.status_code != 200:
            return topics

        for hit in r.json().get("hits", []):
            title = hit.get("title", "")
            points = hit.get("points", 0)
            comments = hit.get("num_comments", 0)

            if not title or points < 30:
                continue
            if not is_ai_topic(title):
                continue

            topics.append({
                "title": title,
                "source": "Hacker News",
                "url": hit.get("url") or f"https://news.ycombinator.com/item?id={hit.get('objectID')}",
                "engagement": points + (comments * 3),
                "upvotes": points,
                "comments": comments,
                "text": "",
            })
    except Exception as e:
        print(f"[Scraper] HackerNews error: {e}")

    return topics


def scrape_producthunt():
    topics = []
    try:
        import feedparser
        feed = feedparser.parse("https://www.producthunt.com/feed.xml")
        for entry in feed.entries[:15]:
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
    all_topics.extend(scrape_reddit())
    print(f"[Scraper] Reddit: {len(all_topics)} topics")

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
