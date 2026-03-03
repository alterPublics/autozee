"""LinkedIn parser unit tests."""

import json
from pathlib import Path

from autozee.scraper.platforms.linkedin import LinkedInScraper

FIXTURES = Path(__file__).parent.parent / "fixtures" / "linkedin"


def _load(name: str) -> str:
    return (FIXTURES / name).read_text()


def test_parse_feed():
    scraper = LinkedInScraper()
    body = _load("feed.json")
    items = scraper.parse_response(
        body,
        "https://www.linkedin.com/feed/",
        "https://www.linkedin.com/voyager/api/feed/",
    )

    # Should get 2 activity posts — the job post URN doesn't match
    assert len(items) == 2

    item1 = items[0]
    assert item1["id"] == "urn:li:fs_updateV2:(urn:li:activity:7100000000000001,AGGREGATED_FEED)"
    assert "AI" in item1["commentary"]["text"]["text"]

    # Verify *actor was resolved to the actual member object
    actor = item1.get("*actor")
    assert isinstance(actor, dict)
    assert actor["firstName"] == "Jane"

    item2 = items[1]
    assert item2["id"] == "urn:li:fs_updateV2:(urn:li:activity:7100000000000002,AGGREGATED_FEED)"
    actor2 = item2.get("*actor")
    assert isinstance(actor2, dict)
    assert actor2["firstName"] == "John"


def test_ignores_non_activity_urns():
    """Non-activity URNs (jobs, ads) should be filtered out."""
    scraper = LinkedInScraper()
    body = json.dumps({
        "data": {
            "*elements": [
                "urn:li:fs_updateV2:(urn:li:jobPosting:12345,AGGREGATED_FEED)"
            ]
        },
        "included": [
            {
                "entityUrn": "urn:li:fs_updateV2:(urn:li:jobPosting:12345,AGGREGATED_FEED)",
                "title": "Software Engineer"
            }
        ]
    })
    items = scraper.parse_response(body, "https://www.linkedin.com/feed/", "https://www.linkedin.com/voyager/api/feed/")
    assert items == []


def test_handles_invalid_json():
    scraper = LinkedInScraper()
    items = scraper.parse_response("not json", "https://www.linkedin.com/feed/", "https://www.linkedin.com/voyager/api/feed/")
    assert items == []


def test_handles_html_with_no_code_tags():
    scraper = LinkedInScraper()
    items = scraper.parse_response(
        "<!DOCTYPE html><html><body>No data here</body></html>",
        "https://www.linkedin.com/feed/",
        "https://www.linkedin.com/voyager/api/feed/",
    )
    assert items == []
