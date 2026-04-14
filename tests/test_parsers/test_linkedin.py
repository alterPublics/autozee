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


def test_parse_comments():
    """Comment API responses should produce items with _autozee_item_type='comment'."""
    scraper = LinkedInScraper()
    body = _load("comments.json")
    items = scraper.parse_response(
        body,
        "https://www.linkedin.com/feed/",
        "https://www.linkedin.com/voyager/api/graphql?variables=()&queryId=voyagerSocialDashComments.123",
    )

    assert len(items) == 2

    c1 = items[0]
    assert c1["id"] == "urn:li:comment:(activity:7100000000000001,7200000000000001)"
    assert c1["_autozee_item_type"] == "comment"
    assert c1["commentary"]["text"] == "Great insights on this topic!"
    assert c1["createdAt"] == 1704067200000
    # Verify *commenter was resolved
    commenter = c1.get("*commenter")
    assert isinstance(commenter, dict)
    assert commenter["firstName"] == "Alice"

    c2 = items[1]
    assert c2["id"] == "urn:li:comment:(activity:7100000000000001,7200000000000002)"
    assert c2["_autozee_item_type"] == "comment"
    # Verify *socialDetail was resolved
    social = c2.get("*socialDetail")
    assert isinstance(social, dict)
    assert social["totalSocialActivityCounts"]["numLikes"] == 3


def test_parse_comments_empty_included():
    """Comment URL with no Comment-typed objects should return empty list."""
    scraper = LinkedInScraper()
    body = json.dumps({
        "data": {},
        "included": [
            {
                "$type": "com.linkedin.voyager.dash.feed.Update",
                "entityUrn": "urn:li:update:123",
            }
        ],
    })
    items = scraper.parse_response(
        body,
        "https://www.linkedin.com/feed/",
        "https://www.linkedin.com/voyager/api/graphql?queryId=voyagerSocialDashComments.456",
    )
    assert items == []


def test_non_comment_url_skips_comment_parsing():
    """A regular feed URL should NOT trigger comment parsing even if included has Comment objects."""
    scraper = LinkedInScraper()
    body = _load("comments.json")
    # Use a non-comment source URL
    items = scraper.parse_response(
        body,
        "https://www.linkedin.com/feed/",
        "https://www.linkedin.com/voyager/api/feed/",
    )
    # Should not find activity posts (the fixture's data section has voyagerSocialDashComments structure, not *elements)
    # So we get 0 post items from the regular path
    assert all(item.get("_autozee_item_type") != "comment" for item in items)
