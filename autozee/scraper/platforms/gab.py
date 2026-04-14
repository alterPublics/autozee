"""Gab parser — Python port of Zeeschuimer's modules/gab.js."""

from __future__ import annotations

import asyncio
import json
from datetime import datetime
from typing import Any

from playwright.async_api import Page

from autozee.scraper.base import BasePlatformScraper
from autozee.scraper.utils import strip_html


class GabScraper(BasePlatformScraper):
    platform = "gab"

    def parse_response(
        self, body: str, page_url: str, source_url: str
    ) -> list[dict[str, Any]]:
        # URL filter — only intercept known API patterns
        if not any(
            pattern in source_url
            for pattern in ("explore?", "timelines/group/", "accounts/", "search?")
        ):
            return []

        try:
            data = json.loads(body)
        except (json.JSONDecodeError, ValueError):
            return []

        items: list[dict[str, Any]] = []

        # Feed format: {s: posts, a: authors, pc: cards, ma: media}
        if (
            any(p in source_url for p in ("explore?", "timelines/group/", "accounts/"))
            and isinstance(data.get("s"), list)
        ):
            authors = data.get("a", [])
            cards = data.get("pc", [])
            media = data.get("ma", [])

            for post in data["s"]:
                post["id"] = post.get("i")
                post["c"] = strip_html(post.get("c", ""))
                post["link_info"] = None
                post["image_info"] = None

                # Join author
                for author in authors:
                    if author.get("i") == post.get("ai"):
                        if author.get("nt"):
                            author["nt"] = strip_html(author["nt"])
                        post["author_info"] = author
                        break

                # Join preview card
                if post.get("pci"):
                    for card in cards:
                        if post["pci"] == card.get("id"):
                            post["link_info"] = card
                            break

                # Join media attachments
                if post.get("mai"):
                    images = []
                    for attachment_id in post["mai"]:
                        for img in media:
                            if attachment_id == img.get("i"):
                                images.append(img)
                                break
                    post["image_info"] = images

                items.append(post)

        # Search format: {statuses: [...]}
        elif "search?" in source_url and isinstance(data.get("statuses"), list):
            for post in data["statuses"]:
                post["id"] = post.get("id")
                post["c"] = strip_html(post.get("content", ""))
                items.append(post)

        return items

    async def login(self, page: Page, credentials: dict[str, str]) -> bool:
        await page.goto("https://gab.com/auth/sign_in", wait_until="networkidle")
        await page.fill('input[name="user[email]"]', credentials["username"])
        await page.fill('input[name="user[password]"]', credentials["password"])
        await page.click('button[type="submit"]')
        await page.wait_for_load_state("networkidle")
        # Check we landed on the home feed
        return "/home" in page.url or "/feed" in page.url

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

        url = f"https://gab.com/search?q={quote(query)}&type=statuses"
        await page.goto(url, wait_until="networkidle")

        # Scroll to load more results
        prev_count = 0
        stale_rounds = 0
        while len(collected_items) < max_items and stale_rounds < 5:
            await page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
            await asyncio.sleep(random.uniform(1.5, 3.0))

            if len(collected_items) == prev_count:
                stale_rounds += 1
            else:
                stale_rounds = 0
                prev_count = len(collected_items)
