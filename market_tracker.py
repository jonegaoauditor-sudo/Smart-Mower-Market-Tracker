import argparse
import html
from html.parser import HTMLParser
import json
import os
import sqlite3
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode
from urllib.request import Request, urlopen
import xml.etree.ElementTree as ET


DEFAULT_FEEDS = [
    "https://news.google.com/rss/search?"
    + urlencode({"q": '"robotic lawn mower" OR "smart mower"', "hl": "en-US", "gl": "US", "ceid": "US:en"}),
    "https://news.google.com/rss/search?"
    + urlencode({"q": '"autonomous lawn mower" OR "robot lawn mower"', "hl": "en-US", "gl": "US", "ceid": "US:en"}),
]
USER_AGENT = "SmartMowerMarketTracker/1.0"


@dataclass(frozen=True)
class Article:
    title: str
    url: str
    published: str
    summary: str
    feed_url: str


class _TextExtractor(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []

    def handle_data(self, data):
        self.parts.append(data)


def _plain_text(value):
    parser = _TextExtractor()
    parser.feed(value or "")
    return " ".join(" ".join(parser.parts).split())


def parse_feed(xml_data, feed_url):
    root = ET.fromstring(xml_data)
    articles = []
    for item in root.iter():
        fields = {}
        for child in item:
            name = child.tag.rsplit("}", 1)[-1].lower()
            if name in {"title", "link", "pubdate", "published", "updated", "description", "summary"}:
                fields[name] = child.attrib.get("href", "") or "".join(child.itertext())
        url = fields.get("link", "").strip()
        title = _plain_text(fields.get("title", ""))
        if not url or not title:
            continue
        articles.append(
            Article(
                title=title,
                url=url,
                published=(
                    fields.get("pubdate")
                    or fields.get("published")
                    or fields.get("updated")
                    or ""
                ).strip(),
                summary=_plain_text(fields.get("description") or fields.get("summary", "")),
                feed_url=feed_url,
            )
        )
    return articles


def fetch_feed(feed_url, timeout=20):
    request = Request(feed_url, headers={"User-Agent": USER_AGENT})
    try:
        with urlopen(request, timeout=timeout) as response:
            return parse_feed(response.read(), feed_url)
    except HTTPError as exc:
        raise RuntimeError(f"Feed request failed with HTTP {exc.code}: {feed_url}") from None
    except (URLError, TimeoutError) as exc:
        raise RuntimeError(f"Feed request failed: {feed_url} ({exc})") from None
    except ET.ParseError as exc:
        raise RuntimeError(f"Feed returned invalid XML: {feed_url} ({exc})") from None


def initialize_database(connection):
    connection.executescript(
        """
        CREATE TABLE IF NOT EXISTS articles (
            url TEXT PRIMARY KEY,
            title TEXT NOT NULL,
            published TEXT NOT NULL,
            summary TEXT NOT NULL,
            feed_url TEXT NOT NULL,
            collected_at TEXT NOT NULL,
            analyzed INTEGER NOT NULL DEFAULT 0
        );
        CREATE TABLE IF NOT EXISTS analyses (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            created_at TEXT NOT NULL,
            article_count INTEGER NOT NULL,
            model TEXT NOT NULL,
            content TEXT NOT NULL
        );
        """
    )


def save_articles(connection, articles):
    now = datetime.now(timezone.utc).isoformat()
    new_articles = []
    for article in articles:
        cursor = connection.execute(
            """
            INSERT OR IGNORE INTO articles
                (url, title, published, summary, feed_url, collected_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (article.url, article.title, article.published, article.summary, article.feed_url, now),
        )
        if cursor.rowcount:
            new_articles.append(article)
    connection.commit()
    return new_articles


def analyze_with_gemini(articles, api_key, model="gemini-2.5-flash", timeout=45):
    if not api_key:
        raise RuntimeError("Set GEMINI_API_KEY to enable market analysis.")
    if not articles:
        raise ValueError("At least one article is required for analysis.")

    evidence = [
        {
            "title": article.title,
            "url": article.url,
            "published": article.published,
            "summary": article.summary,
        }
        for article in articles
    ]
    prompt = (
        "You are an analyst tracking the global smart and robotic lawn mower market. "
        "Analyze only the evidence below. Write in Chinese. Distinguish facts from "
        "inferences, cite source URLs, and cover market/competitor moves, product or "
        "technology trends, regional signals, risks, and unanswered questions. "
        "Do not invent facts when evidence is insufficient.\n\n"
        + json.dumps(evidence, ensure_ascii=False)
    )
    body = json.dumps(
        {"contents": [{"parts": [{"text": prompt}]}]},
        ensure_ascii=False,
    ).encode("utf-8")
    endpoint = (
        "https://generativelanguage.googleapis.com/v1beta/models/"
        + quote(model, safe="._-")
        + ":generateContent"
    )
    request = Request(
        endpoint,
        data=body,
        headers={"Content-Type": "application/json", "x-goog-api-key": api_key},
        method="POST",
    )
    try:
        with urlopen(request, timeout=timeout) as response:
            result = json.loads(response.read())
    except HTTPError as exc:
        raise RuntimeError(f"Gemini request failed with HTTP {exc.code}.") from None
    except (URLError, TimeoutError) as exc:
        raise RuntimeError(f"Gemini request failed: {exc}") from None
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise RuntimeError(f"Gemini returned invalid JSON: {exc}") from None

    try:
        return "".join(part["text"] for part in result["candidates"][0]["content"]["parts"])
    except (KeyError, IndexError, TypeError):
        raise RuntimeError("Gemini response did not contain generated text.") from None


def run_once(feed_urls, database_path, api_key, model, limit):
    articles = []
    failures = []
    for feed_url in feed_urls:
        try:
            articles.extend(fetch_feed(feed_url))
        except RuntimeError as exc:
            failures.append(str(exc))

    with sqlite3.connect(database_path) as connection:
        initialize_database(connection)
        save_articles(connection, articles)
        pending = connection.execute(
            """
            SELECT title, url, published, summary, feed_url
            FROM articles
            WHERE analyzed = 0
            ORDER BY collected_at, url
            LIMIT ?
            """,
            (limit,),
        ).fetchall()
        new_articles = [Article(*row) for row in pending]
        analysis = None
        if new_articles:
            analysis = analyze_with_gemini(new_articles, api_key, model)
            connection.execute(
                "INSERT INTO analyses (created_at, article_count, model, content) VALUES (?, ?, ?, ?)",
                (datetime.now(timezone.utc).isoformat(), len(new_articles), model, analysis),
            )
            connection.executemany(
                "UPDATE articles SET analyzed = 1 WHERE url = ?",
                [(article.url,) for article in new_articles],
            )
            connection.commit()

    return len(articles), new_articles, analysis, failures


def main(argv=None):
    parser = argparse.ArgumentParser(description="Monitor and analyze smart mower market news.")
    parser.add_argument("--db", default="market_tracker.sqlite3", help="SQLite database path.")
    parser.add_argument("--feed", action="append", help="RSS feed URL; repeat to configure multiple feeds.")
    parser.add_argument("--model", default=os.environ.get("GEMINI_MODEL", "gemini-2.5-flash"))
    parser.add_argument("--interval", type=int, default=0, help="Repeat collection every N seconds; 0 runs once.")
    parser.add_argument("--limit", type=int, default=30, help="Maximum new articles per analysis.")
    args = parser.parse_args(argv)
    if args.interval < 0 or args.limit < 1:
        parser.error("--interval must be non-negative and --limit must be at least 1.")

    feeds = args.feed or DEFAULT_FEEDS
    while True:
        try:
            total, new_articles, analysis, failures = run_once(
                feeds,
                args.db,
                os.environ.get("GEMINI_API_KEY"),
                args.model,
                args.limit,
            )
            print(f"Fetched {total} articles; {len(new_articles)} new.")
            if analysis:
                print(f"\n{analysis}")
            elif not new_articles:
                print("No new articles to analyze.")
            for failure in failures:
                print(f"Warning: {failure}")
        except (OSError, sqlite3.Error, RuntimeError) as exc:
            print(f"Error: {exc}")
        if not args.interval:
            return
        time.sleep(args.interval)


if __name__ == "__main__":
    main()
