"""Gab parser unit tests."""

import json
from pathlib import Path

from autozee.scraper.platforms.gab import GabScraper

FIXTURES = Path(__file__).parent.parent / "fixtures" / "gab"


def _load(name: str) -> str:
    return (FIXTURES / name).read_text()


def test_parse_feed():
    scraper = GabScraper()
    body = _load("feed.json")
    items = scraper.parse_response(body, "https://gab.com/explore", "https://gab.com/api/v1/timelines/explore?limit=20")

    assert len(items) == 2

    # First post: enriched with author, card, and media
    post = items[0]
    assert post["id"] == "111222333"
    assert "<" not in post["c"]  # HTML stripped
    assert "test post" in post["c"]
    assert post["author_info"]["un"] == "testuser1"
    assert "<" not in post["author_info"]["nt"]  # Author HTML stripped
    assert post["link_info"]["url"] == "https://example.com"
    assert len(post["image_info"]) == 2

    # Second post: no card or media
    post2 = items[1]
    assert post2["id"] == "111222334"
    assert post2["link_info"] is None
    assert post2["image_info"] is None


def test_parse_search():
    scraper = GabScraper()
    body = _load("search.json")
    items = scraper.parse_response(body, "https://gab.com/search", "https://gab.com/api/v2/search?q=climate&type=statuses")

    assert len(items) == 2
    assert items[0]["id"] == "444555666"
    assert "<" not in items[0]["c"]
    assert "climate change" in items[0]["c"]


def test_ignores_unknown_urls():
    scraper = GabScraper()
    body = _load("feed.json")
    # URL doesn't match any allowed pattern
    items = scraper.parse_response(body, "https://gab.com", "https://gab.com/api/v1/something_else")
    assert items == []


def test_handles_invalid_json():
    scraper = GabScraper()
    items = scraper.parse_response("not json", "https://gab.com", "https://gab.com/api/v2/search?q=test")
    assert items == []
