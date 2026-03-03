"""Tests for scraper/interceptor.py — ResponseInterceptor deduplication logic."""

from autozee.scraper.interceptor import ResponseInterceptor
from autozee.scraper.platforms.instagram import InstagramScraper
from autozee.scraper.platforms.gab import GabScraper


class FakeScraper:
    """Minimal scraper for testing the interceptor."""

    platform = "fake"

    def parse_response(self, body, page_url, source_url):
        return []

    def get_item_id(self, item):
        return str(item.get("id")) if "id" in item else None

    def should_replace(self, incoming, existing):
        return False


def test_items_stored_by_id():
    interceptor = ResponseInterceptor(FakeScraper())
    interceptor.items["1"] = {"id": "1", "text": "first"}
    interceptor.items["2"] = {"id": "2", "text": "second"}

    assert len(interceptor.items) == 2
    assert interceptor.items["1"]["text"] == "first"


def test_dedup_does_not_replace_by_default():
    scraper = FakeScraper()
    interceptor = ResponseInterceptor(scraper)

    # Simulate two items with same ID
    interceptor.items["1"] = {"id": "1", "text": "original", "_autozee_source_url": "u1"}

    # Try to add a new version — should_replace returns False
    item2 = {"id": "1", "text": "updated", "_autozee_source_url": "u2"}
    item_id = scraper.get_item_id(item2)
    if item_id in interceptor.items:
        if scraper.should_replace(item2, interceptor.items[item_id]):
            interceptor.items[item_id] = item2

    assert interceptor.items["1"]["text"] == "original"


def test_instagram_partial_upgrade():
    scraper = InstagramScraper()
    interceptor = ResponseInterceptor(scraper)

    partial = {
        "id": "100",
        "media_type": 2,
        "user": {"username": "test"},
        "_zs_partial": True,
        "_autozee_source_url": "url1",
    }
    full = {
        "id": "100",
        "media_type": 2,
        "user": {"username": "test"},
        "caption": {"text": "hello"},
        "video_versions": [{"url": "vid.mp4"}],
        "_zs_partial": False,
        "_autozee_source_url": "url2",
    }

    # Store partial first
    interceptor.items["100"] = partial

    # Now attempt upgrade
    item_id = scraper.get_item_id(full)
    if item_id in interceptor.items:
        if scraper.should_replace(full, interceptor.items[item_id]):
            interceptor.items[item_id] = full

    # Should have been upgraded
    assert interceptor.items["100"]["_zs_partial"] is False
    assert interceptor.items["100"]["caption"]["text"] == "hello"


def test_instagram_no_downgrade():
    scraper = InstagramScraper()
    interceptor = ResponseInterceptor(scraper)

    full = {
        "id": "200",
        "media_type": 1,
        "user": {"username": "test"},
        "caption": {"text": "full post"},
        "video_versions": [],
        "_zs_partial": False,
    }
    partial = {
        "id": "200",
        "media_type": 1,
        "user": {"username": "test"},
        "_zs_partial": True,
    }

    interceptor.items["200"] = full
    item_id = scraper.get_item_id(partial)
    if item_id in interceptor.items:
        if scraper.should_replace(partial, interceptor.items[item_id]):
            interceptor.items[item_id] = partial

    # Full should NOT be replaced by partial
    assert interceptor.items["200"]["_zs_partial"] is False
