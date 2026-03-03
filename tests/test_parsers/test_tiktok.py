"""TikTok parser unit tests."""

import json
from pathlib import Path

from autozee.scraper.platforms.tiktok import TikTokScraper

FIXTURES = Path(__file__).parent.parent / "fixtures" / "tiktok"


def _load(name: str) -> str:
    return (FIXTURES / name).read_text()


def test_parse_item_list():
    scraper = TikTokScraper()
    body = _load("item_list.json")
    items = scraper.parse_response(body, "https://www.tiktok.com/search", "https://www.tiktok.com/api/search/general/full/")

    # Should get 2 items — livestream filtered out
    assert len(items) == 2
    assert items[0]["id"] == "7300000000000001"
    assert items[1]["id"] == "7300000000000002"


def test_parse_item_module():
    scraper = TikTokScraper()
    body = _load("item_module.json")
    items = scraper.parse_response(body, "https://www.tiktok.com/@user", "https://www.tiktok.com/node/share/discover")

    assert len(items) == 2
    ids = {item["id"] for item in items}
    assert "7300000000000010" in ids
    assert "7300000000000011" in ids


def test_ignores_preload():
    scraper = TikTokScraper()
    body = _load("item_list.json")
    items = scraper.parse_response(body, "https://www.tiktok.com/", "https://www.tiktok.com/api/preload/item_list")
    assert items == []


def test_handles_invalid_json():
    scraper = TikTokScraper()
    items = scraper.parse_response("not json at all", "https://www.tiktok.com/", "https://www.tiktok.com/api/search/")
    assert items == []


def test_parse_item_list_alt_key():
    """Test item_list (underscore) key variant."""
    scraper = TikTokScraper()
    body = json.dumps({
        "item_list": [
            {"id": "1", "desc": "test", "createTime": "100", "music": {}},
            {"id": "2", "desc": "test2", "createTime": "200", "music": {}, "liveRoomInfo": {}},
        ]
    })
    items = scraper.parse_response(body, "https://www.tiktok.com/", "https://www.tiktok.com/api/post/")
    assert len(items) == 1
    assert items[0]["id"] == "1"
