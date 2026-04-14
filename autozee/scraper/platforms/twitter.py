"""X/Twitter parser — Python port of Zeeschuimer's modules/twitter.js."""

from __future__ import annotations

import asyncio
import json
import random
from datetime import datetime
from typing import Any

from playwright.async_api import Page

from autozee.scraper.base import BasePlatformScraper

# Only intercept these URL patterns (Zeeschuimer allowlist)
_ALLOWED_PATTERNS = (
    "adaptive.json",
    "HomeLatestTimeline",
    "HomeTimeline",
    "ListLatestTweetsTimeline",
    "UserTweets",
    "Likes",
    "SearchTimeline",
    "TweetDetail",
)


class TwitterScraper(BasePlatformScraper):
    platform = "twitter"

    def parse_response(
        self, body: str, page_url: str, source_url: str
    ) -> list[dict[str, Any]]:
        # URL allowlist check
        if not any(p in source_url for p in _ALLOWED_PATTERNS):
            return []

        try:
            data = json.loads(body)
        except (json.JSONDecodeError, ValueError):
            return []

        tweets: list[dict[str, Any]] = []
        self._traverse(data, tweets, data)
        return tweets

    def _traverse(
        self,
        obj: Any,
        tweets: list[dict[str, Any]],
        root_data: dict[str, Any],
    ) -> None:
        """Recursively find TimelineAddEntries instructions and extract tweets.

        In JS, ``for (let property in obj)`` iterates both object keys and
        array indices.  So when a list element is a dict, JS checks it directly
        against the TimelineAddEntries pattern.  We replicate this by running
        ``_check_child`` on every dict we encounter — whether it's a dict
        value or a list element.
        """
        if isinstance(obj, list):
            for item in obj:
                if isinstance(item, dict):
                    self._check_child(item, tweets, root_data)
                elif isinstance(item, list):
                    self._traverse(item, tweets, root_data)
            return

        if not isinstance(obj, dict):
            return

        for key, child in obj.items():
            if not child:
                continue
            if isinstance(child, dict):
                self._check_child(child, tweets, root_data)
            elif isinstance(child, list):
                self._traverse(child, tweets, root_data)

    def _check_child(
        self,
        child: dict[str, Any],
        tweets: list[dict[str, Any]],
        root_data: dict[str, Any],
    ) -> None:
        """Check if *child* is a TimelineAddEntries node; if so, process it."""
        is_timeline_entries = (
            (child.get("type") == "TimelineAddEntries")
            or ("type" not in child and len(child) == 1)
        ) and "entries" in child

        if is_timeline_entries:
            self._process_entries(child["entries"], tweets, root_data)
        else:
            self._traverse(child, tweets, root_data)

    def _process_entries(
        self,
        entries: list[dict],
        tweets: list[dict[str, Any]],
        root_data: dict[str, Any],
    ) -> None:
        for entry in entries:
            if not isinstance(entry, dict):
                continue

            content = entry.get("content", {})
            if not isinstance(content, dict):
                continue

            # Format A: tweet embedded directly (itemContent)
            if "itemContent" in content:
                item_content = content["itemContent"]
                item_type = item_content.get("itemType", "")
                if "Cursor" in item_type:
                    continue
                tweet_results = item_content.get("tweet_results")
                if not tweet_results:
                    continue
                tweet = tweet_results.get("result")
                if not tweet or tweet.get("__typename") == "TweetUnavailable":
                    continue
                # Unwrap one level of nesting
                if "tweet" in tweet:
                    tweet = tweet["tweet"]
                # Set ID and promoted flag
                legacy = tweet.get("legacy", {})
                if legacy:
                    tweet["id"] = legacy.get("id_str")
                tweet["promoted"] = "promotedMetadata" in item_content
                tweets.append(tweet)

            # Format B: reply thread module
            elif (
                content.get("__typename") == "TimelineTimelineModule"
                and "items" in content
            ):
                for module_item in content["items"]:
                    if not isinstance(module_item, dict):
                        continue
                    item = module_item.get("item", {})
                    item_content = item.get("itemContent", {})
                    typename = item_content.get("__typename", "")
                    if typename not in ("Tweet", "TimelineTweet"):
                        continue
                    tweet_results = item_content.get("tweet_results", {})
                    reply_tweet = tweet_results.get("result")
                    if reply_tweet:
                        reply_tweet["id"] = reply_tweet.get("rest_id")
                        tweets.append(reply_tweet)

            # Format C: legacy adaptive.json — entry holds tweet ID reference
            else:
                entry_id = entry.get("entryId", "")
                tweet_id = None
                if entry_id.startswith("tweet-"):
                    tweet_id = entry_id.split("-")[1]
                elif entry_id.startswith("sq-I-t-"):
                    tweet_id = entry_id.split("-")[3]

                if not tweet_id:
                    continue

                global_objects = root_data.get("globalObjects", {})
                tweet_data = global_objects.get("tweets", {}).get(tweet_id)
                if not tweet_data:
                    continue

                tweet = {
                    "id": tweet_id,
                    "legacy": tweet_data,
                    "type": "adaptive",
                }
                user_id = tweet_data.get("user_id_str")
                if user_id:
                    tweet["user"] = global_objects.get("users", {}).get(user_id)
                tweets.append(tweet)

    async def login(self, page: Page, credentials: dict[str, str]) -> bool:
        await page.goto("https://x.com/i/flow/login", wait_until="networkidle")
        await asyncio.sleep(random.uniform(1.0, 2.0))

        # Enter username
        username_input = page.locator('input[autocomplete="username"]')
        await username_input.fill(credentials["username"])
        await page.keyboard.press("Enter")
        await asyncio.sleep(random.uniform(1.0, 2.0))

        # Enter password
        password_input = page.locator('input[type="password"]')
        await password_input.wait_for(timeout=10000)
        await password_input.fill(credentials["password"])
        await page.keyboard.press("Enter")

        try:
            await page.wait_for_url("**/home**", timeout=15000)
            return True
        except Exception:
            return "home" in page.url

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

        # X/Twitter supports since:/until:/lang: operators natively
        search_query = query
        if language:
            search_query += f" lang:{language}"
        if start_dt:
            search_query += f" since:{start_dt.strftime('%Y-%m-%d')}"
        if end_dt:
            search_query += f" until:{end_dt.strftime('%Y-%m-%d')}"

        url = f"https://x.com/search?q={quote(search_query)}&src=typed_query&f=live"
        await page.goto(url, wait_until="networkidle")
        await asyncio.sleep(random.uniform(2.0, 4.0))

        prev_count = 0
        stale_rounds = 0
        while len(collected_items) < max_items and stale_rounds < 7:
            await page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
            await asyncio.sleep(random.uniform(1.5, 3.5))

            if len(collected_items) == prev_count:
                stale_rounds += 1
            else:
                stale_rounds = 0
                prev_count = len(collected_items)
