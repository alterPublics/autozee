# Full Review Findings - 2026-03-03

Comprehensive codebase review of Autozee. See MEMORY.md for summary.
Findings are documented in the review report delivered to the user.
This file tracks which issues were identified and their file/line references.

## Critical
- S1: Credentials plaintext in Redis (api/scrape.py:41, tasks/scrape_task.py:207)
- S2: No API auth (main.py, api/scrape.py)
- C1: _save_items mutates shared dict via .pop() (tasks/scrape_task.py:74)
- C2: Export streaming uses session after response starts (api/scrape.py:104-121)

## High
- S3: TOTP not implemented despite dependency+docs (all login methods, pyotp unused)
- S4: error_message may leak stack traces (tasks/scrape_task.py:193)
- C3: LinkedIn _extract_timestamp missing (tasks/scrape_task.py:91-130)
- C4: Browser resource leak when pw starts but browser/context fails (tasks/scrape_task.py:157-198)
- C5: Twitter _check_child false positive on single-key dicts (twitter.py:87-90)
- E1: No credentials key validation (all login methods assume username/password exist)
- T1: No test coverage for scrape_task, browser, interceptor, utils, database, celery_app

## Medium
- D1: Dockerfile runs as root (Dockerfile)
- D2: pip install . without source code (Dockerfile:14)
- Q1: Unused imports: random (gab.py:7), re (linkedin.py:8, tiktok.py used)
- Q2: Module-level settings evaluation blocks import-time testing (config.py:15)
- Q3: Content-Disposition header injection possible (api/scrape.py:127)
- A1: SQLite concurrency not handled (database.py + tasks/scrape_task.py)

## Low
- Q4: Hardcoded user-agent string (browser.py:32-35)
- Q5: Instagram is_partial heuristic uses OR instead of AND (instagram.py:248-252)
- Q6: _UNINTERESTING_LIST_TYPES defined but never used (linkedin.py:26-34)
