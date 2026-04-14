"""Playwright browser lifecycle and stealth helpers."""

from __future__ import annotations

from playwright.async_api import Browser, BrowserContext, Page, async_playwright

from autozee.config import settings


async def launch_browser() -> tuple:
    """Launch a Playwright Chromium browser with stealth tweaks.

    Returns (playwright, browser, context, page).  Caller is responsible
    for closing via ``close_browser``.
    """
    pw = await async_playwright().start()

    launch_kwargs: dict = {
        "headless": settings.playwright_headless,
        "args": [
            "--disable-blink-features=AutomationControlled",
            "--disable-automation",
            "--no-sandbox",
            "--disable-dev-shm-usage",
            "--disable-infobars",
            "--disable-background-networking",
            "--disable-extensions",
        ],
    }
    if settings.proxy_url:
        launch_kwargs["proxy"] = {"server": settings.proxy_url}

    browser: Browser = await pw.chromium.launch(**launch_kwargs)

    context: BrowserContext = await browser.new_context(
        user_agent=(
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/131.0.0.0 Safari/537.36"
        ),
        viewport={"width": 1920, "height": 1080},
        locale="en-US",
        timezone_id="America/New_York",
    )

    # Basic stealth: remove webdriver flag
    await context.add_init_script("""
        Object.defineProperty(navigator, 'webdriver', {get: () => undefined});
    """)

    page: Page = await context.new_page()
    return pw, browser, context, page


async def close_browser(
    pw, browser: Browser, context: BrowserContext
) -> None:
    """Tear down browser resources."""
    try:
        await context.close()
    except Exception:
        pass
    try:
        await browser.close()
    except Exception:
        pass
    try:
        await pw.stop()
    except Exception:
        pass
