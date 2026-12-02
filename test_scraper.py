"""Offline parser checks. The fixture is checked in; nothing is downloaded."""
import unittest

import requests
from pathlib import Path

from scraper import BASE_URL, fetch_page, get_next_page_url, parse_stories, scrape_pages

FIXTURE = Path(__file__).resolve().parent / "fixtures" / "hn_frontpage.html"


class ParseStoriesTests(unittest.TestCase):
    def setUp(self):
        self.html = FIXTURE.read_text(encoding="utf-8")

    def test_extracts_titles_and_links(self):
        stories = parse_stories(self.html)
        self.assertEqual(
            [story["title"] for story in stories],
            [
                "Offline parser keeps the title",
                "Ask HN: How does a saved fixture work?",
                "Third story link stays absolute",
            ],
        )
        self.assertEqual(
            [story["link"] for story in stories],
            [
                "https://example.com/offline-parser",
                BASE_URL + "item?id=1002",
                "https://example.org/third-story",
            ],
        )
        for story in stories:
            self.assertIn("scraped_at", story)
            self.assertTrue(story["scraped_at"])

    def test_more_link(self):
        self.assertEqual(get_next_page_url(self.html), BASE_URL + "news?p=2")


class ScrapeSafetyTests(unittest.TestCase):
    def test_external_pagination_link_is_rejected(self):
        html = '<a class="morelink" href="https://example.net/collect">More</a>'
        self.assertIsNone(get_next_page_url(html))

    def test_story_links_must_use_http_or_https(self):
        html = """
        <tr class="athing">
          <span class="titleline"><a href="javascript:alert(1)">unsafe</a></span>
        </tr>
        <tr class="athing">
          <span class="titleline"><a href="https://example.com/safe">safe</a></span>
        </tr>
        """
        stories = parse_stories(html)
        self.assertEqual([story["title"] for story in stories], ["safe"])
        self.assertEqual(stories[0]["link"], "https://example.com/safe")

    def test_fetch_rejects_non_string_urls_before_network_access(self):
        for url in (None, 123, object()):
            with self.subTest(url=url), self.assertRaises(ValueError):
                fetch_page(url)

    def test_fetch_refuses_non_hn_hosts_before_network_access(self):
        with self.assertRaises(ValueError):
            fetch_page("https://example.net/not-hn")

    def test_fetch_rejects_redirect_responses(self):
        class RedirectResponse:
            status_code = 302
            text = ""

            def raise_for_status(self):
                return None

        class RedirectSession:
            def get(self, url, **kwargs):
                self.allow_redirects = kwargs["allow_redirects"]
                return RedirectResponse()

        session = RedirectSession()
        with self.assertRaises(requests.HTTPError):
            fetch_page(BASE_URL, session=session)
        self.assertFalse(session.allow_redirects)

    def test_scrape_pages_validates_page_count_and_delay(self):
        with self.assertRaises(ValueError):
            scrape_pages(0, 0)
        with self.assertRaises(ValueError):
            scrape_pages(1, -0.1)
        with self.assertRaises(ValueError):
            scrape_pages(1, float("nan"))
        with self.assertRaises(ValueError):
            scrape_pages(1, True)

    def test_scrape_pages_reuses_injected_session_for_pagination(self):
        second_page = """
        <tr class="athing">
          <span class="titleline"><a href="https://example.com/second">Second page</a></span>
        </tr>
        """

        class Response:
            def __init__(self, text, status_code=200):
                self.text = text
                self.status_code = status_code

            def raise_for_status(self):
                return None

        class Session:
            def __init__(self):
                self.calls = []
                self.pages = [FIXTURE.read_text(encoding="utf-8"), second_page]

            def get(self, url, headers, timeout, allow_redirects):
                self.calls.append((url, headers, timeout, allow_redirects))
                return Response(self.pages.pop(0))

        session = Session()
        stories = scrape_pages(2, 0, session=session)

        self.assertEqual(len(session.calls), 2)
        self.assertEqual(session.calls[0][0], BASE_URL)
        self.assertEqual(session.calls[1][0], BASE_URL + "news?p=2")
        self.assertTrue(all(call[3] is False for call in session.calls))
        self.assertEqual(len(stories), 4)


if __name__ == "__main__":
    unittest.main()
