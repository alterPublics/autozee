"""TikTok parser — Python port of Zeeschuimer's modules/tiktok.js."""

from __future__ import annotations

import asyncio
import json
import random
import re
from datetime import datetime
from typing import Any

from playwright.async_api import Page

from autozee.scraper.base import BasePlatformScraper


def _is_valid_item(item: dict) -> bool:
    """Filter out livestreams."""
    return not isinstance(item, dict) or "liveRoomInfo" not in item


def _has_required_fields(item: dict) -> bool:
    """Validate search result items have expected TikTok fields."""
    required = ("id", "desc", "createTime", "music")
    bad = ("liveRoomInfo",)
    if not isinstance(item, dict):
        return False
    return all(k in item for k in required) and not any(k in item for k in bad)


class TikTokScraper(BasePlatformScraper):
    platform = "tiktok"

    def parse_response(
        self, body: str, page_url: str, source_url: str
    ) -> list[dict[str, Any]]:
        # Ignore preload endpoints
        if isinstance(source_url, str) and "/api/preload/" in source_url:
            return []

        from_embed = False

        # Strategy 1: SIGI_STATE embedded in HTML
        sigi_start = re.compile(
            r"(window\['SIGI_STATE']\s*=\s*|<script id=\"SIGI_STATE\" type=\"application/json\">)"
        )
        sigi_end = re.compile(
            r"(;\s*window\['SIGI_RETRY']\s*=\s*|</script>)"
        )
        if sigi_start.search(body):
            parts = sigi_start.split(body)
            if len(parts) > 2:
                rest = parts[2]
                end_parts = sigi_end.split(rest)
                if len(end_parts) > 0:
                    body = end_parts[0]
                    from_embed = True
                else:
                    return []

        # Strategy 2: __UNIVERSAL_DATA_FOR_REHYDRATION__ in HTML
        if not from_embed and isinstance(body, str) and "<script" in body:
            udr_match = re.search(
                r'<script[^>]+id="__UNIVERSAL_DATA_FOR_REHYDRATION__"[^>]*type=["\']application/json["\'][^>]*>([\s\S]*?)</script>',
                body,
                re.IGNORECASE,
            )
            if udr_match:
                try:
                    ud = json.loads(udr_match.group(1))
                    scope = ud.get("__DEFAULT_SCOPE__", {}) if ud else {}

                    # Feed/list pages
                    updated_items = scope.get("webapp.updated-items")
                    if isinstance(updated_items, list):
                        return [x for x in updated_items if _is_valid_item(x)]

                    # Single video page
                    video_detail = scope.get("webapp.video-detail", {})
                    item_info = video_detail.get("itemInfo", {}) if video_detail else {}
                    single_item = item_info.get("itemStruct") if item_info else None
                    if single_item:
                        return [single_item]
                except (json.JSONDecodeError, ValueError):
                    pass

        if not body:
            return []

        try:
            data = json.loads(body)
        except (json.JSONDecodeError, ValueError):
            return []

        # Strategy 3: SIGI_STATE parsed — keyed object of items
        if "ItemModule" in data:
            return [v for v in data["ItemModule"].values() if _is_valid_item(v)]

        # Strategy 4: API list responses
        if "itemList" in data:
            return [x for x in data["itemList"] if _is_valid_item(x)]
        if "item_list" in data:
            return [x for x in data["item_list"] if _is_valid_item(x)]

        # Strategy 5: Search top results — data.data is dict of {item, type}
        if "data" in data and isinstance(data["data"], dict):
            entries = data["data"].values()
            if not entries:
                return []
            items = [
                e["item"]
                for e in entries
                if isinstance(e, dict)
                and "item" in e
                and "type" in e
            ]
            return [i for i in items if _has_required_fields(i)]

        return []

    async def login(self, page: Page, credentials: dict[str, str]) -> bool:
        await page.goto("https://www.tiktok.com/login/phone-or-email/email", wait_until="networkidle")
        await asyncio.sleep(random.uniform(1.0, 2.0))

        await page.fill('input[name="username"]', credentials["username"])
        await page.fill('input[type="password"]', credentials["password"])
        await page.click('button[data-e2e="login-button"]')

        try:
            await page.wait_for_url("**/foryou**", timeout=15000)
            return True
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

        url = f"https://www.tiktok.com/search?q={quote(query)}"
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
