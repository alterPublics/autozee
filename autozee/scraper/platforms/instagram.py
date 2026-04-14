"""Instagram parser — Python port of Zeeschuimer's modules/instagram.js.

This is the most complex parser: handles multiple response formats,
embedded JSON extraction from HTML, view detection, partial→full item
upgrades, and extensive ad filtering.
"""

from __future__ import annotations

import asyncio
import json
import random
import re
from datetime import datetime
from typing import Any
from urllib.parse import urlparse

from playwright.async_api import Page

from autozee.scraper.base import BasePlatformScraper

# Item list property names to look for during traversal
_POSSIBLE_ITEM_LISTS = (
    "items",
    "edges",
    "repost_grid_items",
    "medias",
    "feed_items",
    "fill_items",
    "two_by_two_item",
)

# Prefixes for embedded JSON extraction from HTML
_JS_PREFIXES = [
    '{"require":[["ScheduledServerJS","handle",null,[{"__bbox":{"require":[["RelayPrefetchedStreamCache","next",[],[',
    '{"require":[["ScheduledServerJS","handle",null,[{"__bbox":{"require":[["PolarisQueryPreloaderCache","add",[],[',
]


def _detect_view(page_url: str) -> str:
    """Determine the Instagram view type from the page URL path."""
    parsed = urlparse(page_url)
    path = [p for p in parsed.path.split("/") if p]

    if not path:
        return "frontpage"

    if path[0] in ("direct", "account", "directory", "lite", "legal"):
        return ""
    if path[0] == "static_resources":
        return ""

    if path[0] == "explore":
        if len(path) > 1 and path[1] == "locations":
            return "location"
        if len(path) > 1 and path[1] == "search":
            return "search"
        return "explore"

    if path[0] == "popular":
        return "popular"

    if path[0] == "reels":
        if len(path) > 1 and path[1] == "audio":
            return "reels_audio"
        return "reels"

    if path[0] == "stories":
        if len(path) > 1 and path[1] == "highlights":
            return "highlight_reels"
        return ""

    if path[0] == "reel":
        return "single_reel"
    if path[0] == "p":
        return "single_post"

    # User pages
    if len(path) == 1:
        return "user_posts"
    if len(path) > 1:
        sub = path[1]
        view_map = {
            "tagged": "user_tagged",
            "reels": "user_reels",
            "reposts": "user_reposts",
            "saved": "user_saved",
            "p": "single_post",
            "reel": "single_reel",
        }
        return view_map.get(sub, "unknown")

    return "unknown"


def _extract_embedded_json(response: str) -> list[dict]:
    """Extract JSON blobs from Instagram HTML pages (RelayPrefetchedStreamCache, etc.)."""
    datas: list[dict] = []

    for prefix in _JS_PREFIXES:
        for line in response.split("\n"):
            if prefix not in line:
                continue

            json_bit = line.split(prefix[:-1])[1].split("</script>")[0].strip()
            if json_bit.endswith(";"):
                json_bit = json_bit[:-1]

            if "adp_PolarisDesktopPostPageRelatedMediaGrid" in json_bit:
                continue

            # Truncate at known boundaries
            json_bit = json_bit.split(']]}}')[0]
            json_bit = json_bit.split('],["CometResourceScheduler"')[0]

            try:
                extracted = json.loads(json_bit)
                # Check for explorer pages: {result: {response: "..."}}
                explorer_json = _traverse_for_explorer(extracted)
                if explorer_json is not None:
                    datas.append(explorer_json)
                else:
                    datas.append(extracted)
            except (json.JSONDecodeError, ValueError):
                continue

    return datas


def _traverse_for_explorer(obj: Any) -> dict | None:
    """Look for {result: {response: "..."}} pattern and parse the response string."""
    if not isinstance(obj, dict):
        return None
    for key, value in obj.items():
        if key == "result" and isinstance(value, dict) and "response" in value:
            try:
                return json.loads(value["response"])
            except (json.JSONDecodeError, ValueError):
                pass
        elif isinstance(value, (dict, list)):
            if isinstance(value, dict):
                result = _traverse_for_explorer(value)
                if result is not None:
                    return result
            elif isinstance(value, list):
                for item in value:
                    if isinstance(item, dict):
                        result = _traverse_for_explorer(item)
                        if result is not None:
                            return result
    return None


def _is_valid_item(item: dict) -> bool:
    """Validate an item has required fields and is not an ad."""
    if not isinstance(item, dict):
        return False
    if "id" not in item:
        return False
    if "media_type" not in item:
        typename = item.get("__typename", "")
        if typename not in ("XIGPolarisVideoMedia", "XIGPolarisImageMedia"):
            return False
    if "user" not in item or not item["user"]:
        return False
    if item.get("is_seen") is False:
        return False
    if item.get("product_type") == "ad":
        return False
    link = item.get("link")
    if link and isinstance(link, str) and link.startswith("https://www.facebook.com/ads/"):
        return False
    return True


class InstagramScraper(BasePlatformScraper):
    platform = "instagram"

    def parse_response(
        self, body: str, page_url: str, source_url: str
    ) -> list[dict[str, Any]]:
        # Source URL exclusions
        source_parts = [p for p in urlparse(source_url).path.split("/") if p] if source_url else []

        if source_parts and source_parts[0] == "logging_client_events":
            return []
        if "injected_story_units" in source_url:
            return []

        view = _detect_view(page_url)
        if not view:
            return []
        if view == "highlight_reels":
            return []

        # Background/cache exclusions
        if (
            ("reels/audio" in page_url or "/explore/" in page_url)
            and "/locations/" not in page_url
            and (source_url.endswith("graphql") or source_url.endswith("graphql/query"))
        ):
            return []

        if "/api/v1/discover/web/explore_grid/" in source_url and view != "explore":
            return []

        # Parse response
        datas: list[dict] = []
        response_is_json = False

        try:
            cleaned = body
            if cleaned.startswith("for (;;);"):
                cleaned = cleaned[len("for (;;);"):]
            datas.append(json.loads(cleaned))
            response_is_json = True
        except (json.JSONDecodeError, ValueError):
            try:
                datas.extend(_extract_embedded_json(body))
            except Exception:
                return []

        if not datas:
            return []

        # Filter out lightspeed background GraphQL
        if (
            len(datas) == 1
            and isinstance(datas[0], dict)
            and "lightspeed_web_request_for_igd" in datas[0]
            and source_url.endswith("graphql")
        ):
            datas = []

        # Traverse to find items
        edges: list[dict] = []

        for data in datas:
            if data:
                self._traverse(data, edges, view, source_url, response_is_json)

        if not edges:
            return []

        # Enrich: mark partial items, add view metadata
        enriched = []
        for edge in edges:
            # An item is partial if it's missing caption or media_type.
            # video_versions is only expected for videos (media_type=2),
            # so its absence alone does not indicate a partial image post.
            is_partial = (
                "caption" not in edge
                or "media_type" not in edge
                or (
                    edge.get("media_type") == 2
                    and "video_versions" not in edge
                )
            )
            edge = {
                **edge,
                "_zs_partial": is_partial,
                "_zs_instagram_view": view,
                "_zs_html_embedded_json": not response_is_json,
            }
            enriched.append(edge)

        # Final ad filter
        return [e for e in enriched if e.get("product_type") != "ad"]

    def _traverse(
        self,
        obj: Any,
        edges: list[dict],
        view: str,
        source_url: str,
        response_is_json: bool,
    ) -> None:
        """Recursively find item lists in Instagram's nested response structures."""
        if not isinstance(obj, dict):
            return

        for prop, value in obj.items():
            if value is None:
                continue

            # Personal feed (frontpage)
            if prop == "xdt_api__v1__feed__timeline__connection":
                if view == "frontpage" and isinstance(value, dict):
                    for edge in value.get("edges", []):
                        if not isinstance(edge, dict) or "node" not in edge:
                            continue
                        node = edge["node"]
                        # Include suggested posts
                        if (
                            node.get("media") is None
                            and node.get("explore_story")
                            and isinstance(node["explore_story"], dict)
                            and node["explore_story"].get("media")
                        ):
                            node = node["explore_story"]
                        media = node.get("media") if isinstance(node, dict) else None
                        if (
                            media
                            and isinstance(media, dict)
                            and "id" in media
                            and "user" in media
                            and media["user"]
                        ):
                            edges.append(media)
                continue

            # User profile and location pages
            if prop in (
                "xdt_api__v1__feed__user_timeline_graphql_connection",
                "xdt_location_get_web_info_tab",
            ):
                if isinstance(value, dict):
                    for edge in value.get("edges", []):
                        if not isinstance(edge, dict) or "node" not in edge:
                            continue
                        node = edge["node"]
                        if (
                            node
                            and isinstance(node, dict)
                            and "id" in node
                            and "user" in node
                            and node["user"]
                            and node.get("product_type") != "ad"
                            and not node.get("ad_action")
                            and not (
                                isinstance(node.get("link"), str)
                                and node["link"].startswith("https://www.facebook.com/ads/")
                            )
                        ):
                            edges.append(node)
                continue

            # Known item list properties
            if prop in _POSSIBLE_ITEM_LISTS:
                if isinstance(value, list) and len(value) == 0:
                    continue

                items: list[dict] | None = None

                if prop in ("edges", "repost_grid_items"):
                    nodes = [
                        (e.get("node") if isinstance(e, dict) and "node" in e else e)
                        for e in (value or [])
                        if isinstance(e, dict)
                    ]
                    medias = [
                        n["media"]
                        for n in nodes
                        if isinstance(n, dict)
                        and "media" in n
                        and n["media"]
                    ]
                    if medias:
                        items = medias
                    else:
                        node_media_like = [
                            n
                            for n in nodes
                            if isinstance(n, dict)
                            and "id" in n
                            and (
                                "media_type" in n
                                or n.get("__typename")
                                in ("XIGPolarisVideoMedia", "XIGPolarisImageMedia")
                            )
                        ]
                        items = node_media_like if node_media_like else value

                elif prop in ("medias", "fill_items"):
                    if view in ("explore", "search"):
                        items = [
                            m["media"]
                            for m in value
                            if isinstance(m, dict) and "media" in m
                        ]
                    else:
                        continue

                elif prop == "feed_items":
                    items = [
                        m["media_or_ad"]
                        for m in value
                        if isinstance(m, dict) and "media_or_ad" in m
                    ]

                elif prop == "items":
                    if isinstance(value, list) and all(
                        isinstance(i, dict) and "media" in i for i in value
                    ):
                        if view == "explore" or any(
                            ep in source_url
                            for ep in ("api/v1/clips/music/", "api/v1/feed/saved/")
                        ):
                            items = [
                                m["media"]
                                for m in value
                                if isinstance(m, dict) and "media" in m
                            ]
                        else:
                            continue
                    else:
                        items = value

                elif prop == "two_by_two_item":
                    if isinstance(value, dict):
                        channel = value.get("channel", {})
                        media = channel.get("media") if isinstance(channel, dict) else None
                        if media:
                            items = [media]

                else:
                    items = value if isinstance(value, list) else None

                if items:
                    edges.extend(item for item in items if _is_valid_item(item))

                continue

            # Recurse into nested objects
            if isinstance(value, dict):
                self._traverse(value, edges, view, source_url, response_is_json)
            elif isinstance(value, list):
                for item in value:
                    if isinstance(item, dict):
                        self._traverse(
                            item, edges, view, source_url, response_is_json
                        )

    def should_replace(
        self, incoming: dict[str, Any], existing: dict[str, Any]
    ) -> bool:
        """Upgrade partial items to full items (Instagram's key dedup logic)."""
        existing_partial = existing.get("_zs_partial") is True
        incoming_partial = incoming.get("_zs_partial") is True
        if existing_partial and not incoming_partial:
            return True  # upgrade partial → full
        return False

    async def login(self, page: Page, credentials: dict[str, str]) -> bool:
        await page.goto("https://www.instagram.com/accounts/login/", wait_until="networkidle")
        await asyncio.sleep(random.uniform(1.0, 2.5))

        await page.fill('input[name="username"]', credentials["username"])
        await page.fill('input[name="password"]', credentials["password"])
        await asyncio.sleep(random.uniform(0.5, 1.0))
        await page.click('button[type="submit"]')

        try:
            await page.wait_for_url("**/", timeout=15000)
            return "login" not in page.url
        except Exception:
            return "login" not in page.url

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

        url = f"https://www.instagram.com/explore/search/keyword/?q={quote(query)}"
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
