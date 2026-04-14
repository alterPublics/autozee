# Autozee

Automated Zeeschuimer-style social media data collection via Playwright network interception. Supports Gab, TikTok, Twitter, LinkedIn, and Instagram.

## Stack

FastAPI + Celery + Redis + Playwright + SQLite, orchestrated via Docker Compose.

## First-time setup

1. Copy the env template and fill in secrets:

   ```bash
   cp .env.example .env
   ```

2. Generate a Fernet key for credential encryption and paste it into `.env` as `CREDENTIAL_ENCRYPTION_KEY`:

   ```bash
   python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
   ```

3. Set `API_KEY` to a random secret and (optionally) change `REDIS_PASSWORD`. Keep the two `redis://` URLs in sync with it.

4. Choose browser mode in `.env`:
   - `PLAYWRIGHT_HEADLESS=true` — fully headless (faster, more easily detected)
   - `PLAYWRIGHT_HEADLESS=false` — headed via `xvfb` virtual display (less detectable, needed for LinkedIn logins)

## Start the service

```bash
docker compose up -d --build
```

Services:
- `redis` — broker/result backend
- `api` — FastAPI on `http://127.0.0.1:8022`
- `worker` — Celery worker running the browser

Check health:

```bash
curl http://127.0.0.1:8022/health
docker compose logs -f worker
```

## Submit jobs

Edit `collections/jobs.json`, then:

```bash
python collections/run.py collections/jobs.json
```

Each job defines `platform`, `query`, `collect_mode` (`posts` | `comments` | `both`), `max_posts`, `max_comments`, optional date range, and `credentials`. The runner deduplicates via a fingerprint stored in `collections/jobs.history.json`.

## Data

Collected items land in `./data/autozee.db` (SQLite). See `docs/API.md` for endpoints.

## Stop

```bash
docker compose down
```
