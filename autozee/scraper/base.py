"""Abstract base class for platform scrapers."""

from __future__ import annotations

import abc
from datetime import datetime
from typing import Any

from playwright.async_api import Page


class BasePlatformScraper(abc.ABC):
    """Every platform scraper must implement these three methods."""

    # Subclasses set this to their platform name (e.g. "twitter")
    platform: str = ""

    @abc.abstractmethod
    def parse_response(
        self,
        body: str,
        page_url: str,
        source_url: str,
    ) -> list[dict[str, Any]]:
        """Parse a captured HTTP response body and return extracted items.

        This is a pure function — no browser interaction.  It is the Python
        equivalent of the Zeeschuimer module callback.
        """
        ...

    @abc.abstractmethod
    async def login(self, page: Page, credentials: dict[str, str]) -> bool:
        """Automate platform login.  Return True on success."""
        ...

    @abc.abstractmethod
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
        """Navigate to search, scroll to trigger API calls.

        *collected_items* is the interceptor's item dict — the method can
        check ``len(collected_items)`` to decide when to stop scrolling.

        *language* is an optional ISO 639-1 code (e.g. ``"da"``).
        Platform scrapers that support language filtering should use it.

        *collect_mode* is one of ``"posts"``, ``"comments"``, or ``"both"``.
        Only LinkedIn currently acts on this; other platforms accept and ignore it.
        """
        ...

    def get_item_id(self, item: dict[str, Any]) -> str | None:
        """Extract the platform-native ID from a parsed item.

        Returns None if the item has no usable ID (should be skipped).
        """
        return str(item.get("id")) if "id" in item else None

    def should_replace(
        self, incoming: dict[str, Any], existing: dict[str, Any]
    ) -> bool:
        """Decide whether *incoming* should replace *existing* (dedup logic).

        Default: never replace.  Instagram overrides this for partial→full
        upgrades.
        """
        return False
