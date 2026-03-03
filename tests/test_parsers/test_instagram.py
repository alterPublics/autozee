"""Instagram parser unit tests."""

import json
from pathlib import Path

from autozee.scraper.platforms.instagram import InstagramScraper

FIXTURES = Path(__file__).parent.parent / "fixtures" / "instagram"


def _load(name: str) -> str:
    return (FIXTURES / name).read_text()


def test_parse_feed():
    scraper = InstagramScraper()
    body = _load("feed.json")
    items = scraper.parse_response(
        body,
        "https://www.instagram.com/",
        "https://www.instagram.com/api/v1/feed/timeline/",
    )

    # Should get 3 items:
    # - post 1: normal media
    # - post 2: video media
    # - post 3: explore_story suggested post
    # - post 4: ad (filtered out)
    # - post 5: null user (filtered out)
    assert len(items) == 3

    assert items[0]["id"] == "3300000000000001"
    assert items[0]["_zs_instagram_view"] == "frontpage"
    assert items[0]["_zs_partial"] is False  # has caption, video_versions, media_type

    assert items[1]["id"] == "3300000000000002"
    assert items[1]["_zs_partial"] is False

    # Suggested post via explore_story
    assert items[2]["id"] == "3300000000000003"


def test_partial_items():
    scraper = InstagramScraper()
    body = _load("partial.json")
    items = scraper.parse_response(
        body,
        "https://www.instagram.com/explore/",
        "https://www.instagram.com/api/v1/clips/music/123",
    )

    assert len(items) == 1
    assert items[0]["_zs_partial"] is True


def test_should_replace_upgrades_partial():
    scraper = InstagramScraper()
    existing = {"_zs_partial": True, "id": "1", "media_type": 1}
    incoming_full = {"_zs_partial": False, "id": "1", "media_type": 1, "caption": {}, "video_versions": []}
    incoming_partial = {"_zs_partial": True, "id": "1", "media_type": 1}

    assert scraper.should_replace(incoming_full, existing) is True
    assert scraper.should_replace(incoming_partial, existing) is False


def test_filters_ads():
    scraper = InstagramScraper()
    body = json.dumps({
        "items": [
            {
                "id": "ad1",
                "media_type": 1,
                "user": {"username": "aduser"},
                "product_type": "ad",
                "caption": {"text": "Buy now"},
                "video_versions": [],
                "taken_at": 1704067200,
            },
            {
                "id": "real1",
                "media_type": 1,
                "user": {"username": "realuser"},
                "caption": {"text": "Real post"},
                "video_versions": [],
                "taken_at": 1704067200,
            },
        ]
    })
    items = scraper.parse_response(
        body,
        "https://www.instagram.com/explore/",
        "https://www.instagram.com/api/v1/discover/web/explore_grid/",
    )
    assert len(items) == 1
    assert items[0]["id"] == "real1"


def test_strips_csrf_prefix():
    scraper = InstagramScraper()
    inner = {
        "items": [
            {
                "id": "csrf1",
                "media_type": 2,
                "user": {"username": "testuser"},
                "caption": {"text": "test"},
                "video_versions": [{"url": "https://example.com/vid.mp4"}],
                "taken_at": 1704067200,
            }
        ]
    }
    body = "for (;;);" + json.dumps(inner)
    items = scraper.parse_response(
        body,
        "https://www.instagram.com/explore/",
        "https://www.instagram.com/api/v1/discover/web/explore_grid/",
    )
    assert len(items) == 1
    assert items[0]["id"] == "csrf1"


def test_ignores_logging_urls():
    scraper = InstagramScraper()
    items = scraper.parse_response(
        "{}",
        "https://www.instagram.com/",
        "https://www.instagram.com/logging_client_events",
    )
    assert items == []


def test_ignores_highlight_reels():
    scraper = InstagramScraper()
    items = scraper.parse_response(
        "{}",
        "https://www.instagram.com/stories/highlights/123/",
        "https://www.instagram.com/api/v1/something",
    )
    assert items == []
