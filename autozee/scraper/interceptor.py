"""Network response interceptor — the core of Autozee.

Attaches to ``page.on("response")`` and delegates parsing to the
platform-specific scraper.
"""

from __future__ import annotations

import logging
from typing import Any

from playwright.async_api import Page, Response

from autozee.scraper.base import BasePlatformScraper

logger = logging.getLogger(__name__)


class ResponseInterceptor:
    """Captures and parses API responses flowing through the browser."""

    def __init__(self, scraper: BasePlatformScraper) -> None:
        self.scraper = scraper
        # item_id → item dict  (deduplication by platform-native ID)
        self.items: dict[str, dict[str, Any]] = {}

    def attach(self, page: Page) -> None:
        """Register the response handler on *page*."""
        page.on("response", self._on_response)

    async def _on_response(self, response: Response) -> None:
        """Handle every HTTP response the browser receives."""
        source_url = response.url
        content_type = response.headers.get("content-type", "")

        # Log LinkedIn API calls for debugging
        source_lower = source_url.lower()
        if "voyager" in source_lower or "graphql" in source_lower:
            logger.info("LinkedIn API call: %s (ct=%s, status=%d)",
                       source_url[:200], content_type[:50], response.status)

        # Only process JSON and HTML responses
        if not any(
            ct in content_type
            for ct in ("application/json", "text/html", "text/javascript")
        ):
            return

        try:
            body = await response.text()
        except Exception:
            return

        if not body:
            return

        page_url = response.request.frame.url if response.request.frame else ""

        try:
            parsed = self.scraper.parse_response(body, page_url, source_url)
        except Exception:
            logger.debug("Parser error for %s", source_url, exc_info=True)
            return

        if parsed:
            logger.info(
                "Interceptor parsed %d item(s) from %s (total: %d)",
                len(parsed), source_url[:120], len(self.items),
            )

        for item in parsed:
            item_id = self.scraper.get_item_id(item)
            if not item_id:
                continue

            # Store source URL on the item for provenance
            item["_autozee_source_url"] = source_url

            if item_id in self.items:
                if self.scraper.should_replace(item, self.items[item_id]):
                    self.items[item_id] = item
            else:
                self.items[item_id] = item
