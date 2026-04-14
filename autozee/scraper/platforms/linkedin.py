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

        # Comment API responses
        if "voyagerSocialDashComments" in source_url:
            return self._parse_comments(data_chunks)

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

    def _parse_comments(self, data_chunks: list[dict]) -> list[dict[str, Any]]:
        """Extract comment items from voyagerSocialDashComments responses."""
        import copy

        items: list[dict[str, Any]] = []
        for data_bit in data_chunks:
            if not isinstance(data_bit, dict):
                continue
            if "included" not in data_bit:
                continue

            # Build lookup: entityUrn → object
            mapped_objects: dict[str, Any] = {}
            for obj in data_bit["included"]:
                if isinstance(obj, dict) and "entityUrn" in obj:
                    mapped_objects[obj["entityUrn"]] = obj

            for obj in data_bit["included"]:
                if not isinstance(obj, dict):
                    continue
                if obj.get("$type") != "com.linkedin.voyager.dash.social.Comment":
                    continue

                comment = _recursively_enrich(
                    copy.deepcopy(obj), mapped_objects
                )
                comment["id"] = comment.get("entityUrn", "")
                comment["_autozee_item_type"] = "comment"
                items.append(comment)

        return items

    async def login(self, page: Page, credentials: dict[str, str]) -> bool:
        await page.goto("https://www.linkedin.com/login", wait_until="domcontentloaded")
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
        *,
        language: str | None = None,
        collect_mode: str = "posts",
        max_posts: int | None = None,
        max_comments: int | None = None,
    ) -> None:
        from urllib.parse import quote

        effective_max_posts = max_posts if max_posts is not None else max_items
        effective_max_comments = max_comments if max_comments is not None else max_items

        url = f"https://www.linkedin.com/search/results/all/?keywords={quote(query)}&origin=GLOBAL_SEARCH_HEADER"
        await page.goto(url, wait_until="domcontentloaded")
        await asyncio.sleep(random.uniform(2.0, 4.0))

        # Phase 1: scroll to load posts
        # For "comments" mode, still scroll to populate DOM with posts (limited rounds)
        scroll_max = effective_max_posts if collect_mode in ("posts", "both") else None
        scroll_round_limit = 10 if collect_mode == "comments" else None

        prev_count = 0
        stale_rounds = 0
        rounds = 0
        while stale_rounds < 5:
            if scroll_max is not None and len(collected_items) >= scroll_max:
                break
            if scroll_round_limit is not None and rounds >= scroll_round_limit:
                break

            await page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
            await asyncio.sleep(random.uniform(2.0, 4.0))
            rounds += 1

            if len(collected_items) == prev_count:
                stale_rounds += 1
            else:
                stale_rounds = 0
                prev_count = len(collected_items)

        # Phase 2: collect comments
        if collect_mode in ("comments", "both"):
            await self._collect_comments(page, collected_items, effective_max_comments)

    @staticmethod
    def _count_comments(collected_items: dict[str, dict]) -> int:
        """Count items tagged as comments in the collected items dict."""
        return sum(
            1 for v in collected_items.values()
            if v.get("_autozee_item_type") == "comment"
        )

    async def _collect_comments(
        self,
        page: Page,
        collected_items: dict[str, dict],
        max_comments: int,
    ) -> None:
        """Open comment sections on loaded posts and capture comment API responses."""
        import logging

        logger = logging.getLogger(__name__)

        posts = await page.query_selector_all(".feed-shared-update-v2")
        logger.info("Found %d posts for comment collection", len(posts))

        for i, post in enumerate(posts):
            if self._count_comments(collected_items) >= max_comments:
                break

            # Find the comments button — skip posts with 0 comments
            comment_btn = await post.query_selector('button[aria-label*="comment"]')
            if not comment_btn:
                logger.debug("Post %d: no comment button found", i)
                continue

            btn_label = await comment_btn.get_attribute("aria-label") or ""
            logger.info("Post %d: clicking comment button '%s'", i, btn_label)

            try:
                await comment_btn.scroll_into_view_if_needed()
                await comment_btn.click()
                await asyncio.sleep(random.uniform(2.0, 3.0))
                logger.info("Post %d: comments so far: %d", i, self._count_comments(collected_items))

                # Load more top-level comments
                for _ in range(20):
                    load_more = await post.query_selector(
                        'button:has-text("Load more comments"), '
                        'button[aria-label="Load more comments"]'
                    )
                    if not load_more:
                        break
                    try:
                        await load_more.click()
                        await asyncio.sleep(random.uniform(1.5, 3.0))
                    except Exception:
                        break

                # Load previous replies
                for _ in range(20):
                    prev_replies = await post.query_selector(
                        'button[aria-label*="Load previous replies"], '
                        'button:has-text("See previous replies")'
                    )
                    if not prev_replies:
                        break
                    try:
                        await prev_replies.click()
                        await asyncio.sleep(random.uniform(1.5, 3.0))
                    except Exception:
                        break

            except Exception as exc:
                logger.info("Post %d: failed to open comments: %s", i, exc)

            if self._count_comments(collected_items) >= max_comments:
                break

            await asyncio.sleep(random.uniform(2.0, 4.0))
