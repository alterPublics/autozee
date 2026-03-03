"""LinkedIn parser — Python port of Zeeschuimer's modules/linkedin.js."""

from __future__ import annotations

import asyncio
import json
import random
import re
from datetime import datetime
from typing import Any

from playwright.async_api import Page

from autozee.scraper.base import BasePlatformScraper
from autozee.scraper.utils import decode_html_entities

# Feed/search data types that contain post lists
_ELIGIBLE_LIST_TYPES = (
    "feedDashMainFeedByMainFeed",
    "feedDashInterestUpdatesByInterestFeedByKeywords",
    "feedDashProfileUpdatesByMemberShareFeed",
    "searchDashClustersByAll",
    "feedDashUpdatesByPostSlug",
)


def _recursively_enrich(
    obj: Any, mapped_objects: dict[str, Any], _seen: set | None = None
) -> Any:
    """Resolve *-prefixed URN reference fields against mapped_objects.

    Deep-copies resolved objects to avoid mutating shared entries in
    mapped_objects (two posts may reference the same author).  The *_seen*
    set prevents infinite recursion from circular references.
    """
    import copy

    if not isinstance(obj, dict):
        return obj

    if _seen is None:
        _seen = set()

    obj_id = id(obj)
    if obj_id in _seen:
        return obj  # break circular reference
    _seen.add(obj_id)

    for field in list(obj.keys()):
        value = obj[field]
        if isinstance(field, str) and field.startswith("*"):
            if isinstance(value, str) and value.startswith("urn:"):
                resolved = mapped_objects.get(value)
                if resolved is not None:
                    obj[field] = _recursively_enrich(
                        copy.deepcopy(resolved), mapped_objects, _seen
                    )
            elif isinstance(value, list):
                for i, item in enumerate(value):
                    if isinstance(item, str) and item.startswith("urn:"):
                        resolved = mapped_objects.get(item)
                        if resolved is not None:
                            value[i] = _recursively_enrich(
                                copy.deepcopy(resolved), mapped_objects, _seen
                            )
        else:
            obj[field] = _recursively_enrich(value, mapped_objects, _seen)

    return obj


class LinkedInScraper(BasePlatformScraper):
    platform = "linkedin"

    def parse_response(
        self, body: str, page_url: str, source_url: str
    ) -> list[dict[str, Any]]:
        items: list[dict[str, Any]] = []
        data_chunks: list[dict] = []

        # Path A: pure JSON response
        if "<!DOCTYPE html>" not in body:
            try:
                data_chunks.append(json.loads(body))
            except (json.JSONDecodeError, ValueError):
                pass

        # Path B: HTML with JSON embedded in <code> tags
        if not data_chunks:
            for match in re.finditer(r"<code[^>]*>([^<]+)</code>", body):
                try:
                    decoded = decode_html_entities(match.group(1).strip())
                    data_chunks.append(json.loads(decoded))
                except (json.JSONDecodeError, ValueError):
                    continue

        for data_bit in data_chunks:
            if not isinstance(data_bit, dict):
                continue
            if "data" not in data_bit or "included" not in data_bit:
                continue

            item_index: list = []
            data_section = data_bit["data"]

            if "*elements" in data_section:
                item_index = data_section["*elements"]

            elif "results" in data_section:
                item_index = data_section["results"]

            elif "data" in data_section and isinstance(data_section["data"], dict):
                inner = data_section["data"]
                found = False
                for eligible_type in _ELIGIBLE_LIST_TYPES:
                    if eligible_type in inner:
                        container = inner[eligible_type]
                        elements_key = (
                            "*elements" if "*elements" in container else "elements"
                        )
                        item_index = container.get(elements_key, [])

                        # Embedded search results
                        if (
                            item_index
                            and isinstance(item_index[0], dict)
                            and "items" in item_index[0]
                        ):
                            item_index = [
                                i["item"]["searchFeedUpdate"]["*update"]
                                for i in item_index[0]["items"]
                                if isinstance(i, dict)
                                and "item" in i
                                and isinstance(i["item"], dict)
                                and "searchFeedUpdate" in i["item"]
                                and "*update" in i["item"]["searchFeedUpdate"]
                            ]
                        found = True
                        break
                if not found:
                    continue
            else:
                continue

            # Build lookup: entityUrn → object
            mapped_objects: dict[str, Any] = {}
            for obj in data_bit["included"]:
                if isinstance(obj, dict) and "entityUrn" in obj:
                    mapped_objects[obj["entityUrn"]] = obj

            # Walk item references
            for ref in item_index:
                if not isinstance(ref, str):
                    continue

                # Only keep activity posts
                if not (
                    ref.startswith("urn:li:fs_updateV2:(urn:li:activity:")
                    or ref.startswith("urn:li:fsd_update:(urn:li:activity:")
                ):
                    continue

                result_object = mapped_objects.get(ref)
                if result_object is None:
                    continue

                import copy
                result_object = _recursively_enrich(
                    copy.deepcopy(result_object), mapped_objects
                )
                result_object["id"] = ref
                items.append(result_object)

        return items

    async def login(self, page: Page, credentials: dict[str, str]) -> bool:
        await page.goto("https://www.linkedin.com/login", wait_until="networkidle")
        await asyncio.sleep(random.uniform(0.5, 1.5))

        await page.fill("#username", credentials["username"])
        await page.fill("#password", credentials["password"])
        await page.click('button[type="submit"]')

        try:
            await page.wait_for_url("**/feed/**", timeout=15000)
            return True
        except Exception:
            return "/feed" in page.url

    async def search(
        self,
        page: Page,
        query: str,
        start_dt: datetime | None,
        end_dt: datetime | None,
        max_items: int,
        collected_items: dict[str, dict],
    ) -> None:
        from urllib.parse import quote

        url = f"https://www.linkedin.com/search/results/content/?keywords={quote(query)}"
        await page.goto(url, wait_until="networkidle")
        await asyncio.sleep(random.uniform(2.0, 4.0))

        prev_count = 0
        stale_rounds = 0
        while len(collected_items) < max_items and stale_rounds < 5:
            await page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
            await asyncio.sleep(random.uniform(2.0, 4.0))

            if len(collected_items) == prev_count:
                stale_rounds += 1
            else:
                stale_rounds = 0
                prev_count = len(collected_items)
