import json
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

import market_tracker


RSS = b"""<?xml version="1.0"?>
<rss><channel><item>
  <title>New mower &amp; mapping technology</title>
  <link>https://example.com/story</link>
  <pubDate>Mon, 01 Jan 2024 12:00:00 GMT</pubDate>
  <description><![CDATA[<p>New <b>navigation</b> features.</p>]]></description>
</item><item><title>Missing link</title></item></channel></rss>"""


class MarketTrackerTests(unittest.TestCase):
    def test_parse_feed_extracts_article_and_strips_markup(self):
        articles = market_tracker.parse_feed(RSS, "https://example.com/feed")

        self.assertEqual(len(articles), 1)
        self.assertEqual(articles[0].title, "New mower & mapping technology")
        self.assertEqual(articles[0].summary, "New navigation features.")
        self.assertEqual(articles[0].published, "Mon, 01 Jan 2024 12:00:00 GMT")

    def test_save_articles_deduplicates_by_url(self):
        article = market_tracker.parse_feed(RSS, "https://example.com/feed")[0]
        with sqlite3.connect(":memory:") as connection:
            market_tracker.initialize_database(connection)
            self.assertEqual(market_tracker.save_articles(connection, [article]), [article])
            self.assertEqual(market_tracker.save_articles(connection, [article]), [])
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM articles").fetchone()[0], 1)

    @patch("market_tracker.analyze_with_gemini", side_effect=["first analysis", "second analysis"])
    @patch("market_tracker.fetch_feed")
    def test_run_once_keeps_articles_over_limit_pending(self, mock_fetch, mock_analyze):
        first = market_tracker.parse_feed(RSS, "https://example.com/feed")[0]
        second = market_tracker.Article(
            title="Another mower launch",
            url="https://example.com/another",
            published="",
            summary="",
            feed_url=first.feed_url,
        )
        mock_fetch.return_value = [first, second]

        with tempfile.TemporaryDirectory() as directory:
            database = f"{directory}/market.sqlite3"
            first_run = market_tracker.run_once(["feed"], database, "key", "model", 1)
            second_run = market_tracker.run_once(["feed"], database, "key", "model", 1)
            third_run = market_tracker.run_once(["feed"], database, "key", "model", 1)

            self.assertEqual(len(first_run[1]), 1)
            self.assertEqual(len(second_run[1]), 1)
            self.assertNotEqual(first_run[1][0].url, second_run[1][0].url)
            self.assertEqual(third_run[1], [])
            self.assertIsNone(third_run[2])
            self.assertEqual(mock_analyze.call_count, 2)

    def test_gemini_requires_api_key(self):
        article = market_tracker.parse_feed(RSS, "https://example.com/feed")[0]
        with self.assertRaisesRegex(RuntimeError, "GEMINI_API_KEY"):
            market_tracker.analyze_with_gemini([article], None)

    @patch("market_tracker.urlopen")
    def test_gemini_sends_evidence_and_returns_generated_text(self, mock_urlopen):
        article = market_tracker.parse_feed(RSS, "https://example.com/feed")[0]
        response = mock_urlopen.return_value.__enter__.return_value
        response.read.return_value = json.dumps(
            {"candidates": [{"content": {"parts": [{"text": "市场趋势分析"}]}}]}
        ).encode()

        result = market_tracker.analyze_with_gemini([article], "test-key")

        request = mock_urlopen.call_args.args[0]
        self.assertEqual(request.get_header("X-goog-api-key"), "test-key")
        self.assertIn("https://example.com/story", request.data.decode())
        self.assertEqual(result, "市场趋势分析")

    @patch("market_tracker.urlopen")
    def test_feed_http_error_is_reported_without_response_body(self, mock_urlopen):
        from urllib.error import HTTPError

        mock_urlopen.side_effect = HTTPError(
            "https://example.com/feed", 503, "Unavailable", {}, None
        )

        with self.assertRaisesRegex(RuntimeError, "HTTP 503"):
            market_tracker.fetch_feed("https://example.com/feed")


if __name__ == "__main__":
    unittest.main()
