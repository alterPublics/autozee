# QA Tester Agent Memory

## Project Overview
- **Autozee**: FastAPI + Celery + Playwright app for automated social media data collection
- Intercepts browser API responses (Zeeschuimer-style) for 5 platforms: TikTok, Instagram, Twitter/X, LinkedIn, Gab
- Stack: Python 3.12, FastAPI, Celery (Redis), SQLAlchemy (async, SQLite/aiosqlite), Playwright, Pydantic v2
- Testing: pytest + pytest-asyncio, httpx for API tests, JSON fixture files for parser tests

## Project Structure
- `autozee/config.py` - Pydantic Settings (reads .env)
- `autozee/database.py` - SQLAlchemy async engine + session factory
- `autozee/api/scrape.py` - FastAPI endpoints (CRUD for scrape jobs)
- `autozee/tasks/scrape_task.py` - Celery task with sync DB engine + asyncio.run bridge
- `autozee/scraper/interceptor.py` - Playwright response interceptor (core)
- `autozee/scraper/platforms/*.py` - 5 platform parsers (parse_response, login, search)
- Tests: `tests/test_api.py` (6 API tests), `tests/test_parsers/` (5 parser test files)

## Testing Patterns
- `asyncio_mode = "auto"` in pytest config
- In-memory SQLite for API tests, dependency override pattern
- Parser tests use JSON fixture files in `tests/fixtures/{platform}/`
- API tests mock Celery task dispatch with `unittest.mock.patch`

## Key Issues Found (2026-03-03 review)
See `review-findings.md` for full details. Critical items:
1. Credentials transmitted plaintext via Redis (Celery task args)
2. No API authentication on any endpoint
3. `_save_items` mutates interceptor's item dicts via `.pop()` (data corruption risk)
4. Missing `_extract_timestamp` for LinkedIn (always returns None)
5. No TOTP/2FA support despite pyotp dependency and docs claiming it
6. Export endpoint vulnerable to header injection in Content-Disposition
