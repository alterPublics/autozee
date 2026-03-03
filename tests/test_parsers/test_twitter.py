"""X/Twitter parser unit tests."""

import json
from pathlib import Path

from autozee.scraper.platforms.twitter import TwitterScraper

FIXTURES = Path(__file__).parent.parent / "fixtures" / "twitter"


def _load(name: str) -> str:
    return (FIXTURES / name).read_text()


def test_parse_search_timeline():
    scraper = TwitterScraper()
    body = _load("search_timeline.json")
    items = scraper.parse_response(
        body,
        "https://x.com/search?q=climate",
        "https://x.com/i/api/graphql/abc123/SearchTimeline",
    )

    # Should get 2 tweets: one normal, one promoted
    # Cursor and TweetUnavailable should be skipped
    assert len(items) == 2

    tweet1 = items[0]
    assert tweet1["id"] == "1750000000000001"
    assert tweet1["promoted"] is False

    tweet2 = items[1]
    assert tweet2["id"] == "1750000000000002"
    assert tweet2["promoted"] is True


def test_parse_adaptive_json():
    scraper = TwitterScraper()
    body = _load("adaptive.json")
    items = scraper.parse_response(
        body,
        "https://x.com/search",
        "https://x.com/i/api/2/search/adaptive.json?q=test",
    )

    assert len(items) == 2

    # Format C: tweet-{id} entry
    tweet1 = items[0]
    assert tweet1["id"] == "8800000001"
    assert tweet1["type"] == "adaptive"
    assert tweet1["legacy"]["full_text"] == "Legacy adaptive tweet about policy"
    assert tweet1["user"]["screen_name"] == "legacyuser1"

    # Format C: sq-I-t-{id} entry
    tweet2 = items[1]
    assert tweet2["id"] == "8800000002"


def test_ignores_non_allowlisted_urls():
    scraper = TwitterScraper()
    body = _load("search_timeline.json")
    items = scraper.parse_response(
        body,
        "https://x.com/home",
        "https://x.com/i/api/graphql/abc/UnknownEndpoint",
    )
    assert items == []


def test_handles_invalid_json():
    scraper = TwitterScraper()
    items = scraper.parse_response(
        "not json", "https://x.com/", "https://x.com/i/api/graphql/abc/SearchTimeline"
    )
    assert items == []
