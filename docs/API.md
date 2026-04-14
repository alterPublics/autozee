# Autozee API Documentation

Autozee automates social media data collection by driving a headless browser and intercepting the same internal API responses that [Zeeschuimer](https://github.com/digitalmethodsinitiative/zeeschuimer) captures. It supports five platforms: **TikTok**, **Instagram**, **X/Twitter**, **LinkedIn**, and **Gab**.

---

## Quick Start

```bash
# 1. Copy and edit environment config
cp .env.example .env
# IMPORTANT: Edit .env and set strong values for:
#   API_KEY               — required for all /api/ requests
#   REDIS_PASSWORD        — secures the Redis broker
#   CREDENTIAL_ENCRYPTION_KEY — encrypts login credentials in transit

# 2. Start all services
docker compose up --build

# 3. Verify
curl http://localhost:8022/health
# → {"status": "ok"}
```

The API is served at `http://localhost:8022`. All endpoints accept and return JSON.

---

## Authentication

All `/api/scrape` endpoints require an API key passed via the `X-API-Key` header. The key is configured via the `API_KEY` environment variable in `.env`.

```bash
curl -H "X-API-Key: your-api-key" http://localhost:8022/api/scrape/...
```

The `/health` endpoint does not require authentication.

Requests without a valid key receive `401 Unauthorized`.

---

## Workflow

Autozee uses an asynchronous job model:

```
POST /api/scrape          →  submit a scrape job (returns immediately)
GET  /api/scrape/{id}     →  poll until status is "completed" or "failed"
GET  /api/scrape/{id}/results       →  retrieve collected items (paginated)
GET  /api/scrape/{id}/results/export →  download all items as NDJSON
```

```
┌──────────┐   POST    ┌──────────┐   poll    ┌───────────┐   GET    ┌─────────┐
│  Client   ├─────────►│  pending  ├─────────►│  running   ├────────►│completed│
└──────────┘           └──────────┘           └───────────┘          └─────────┘
                                                    │                      │
                                                    ▼                      ▼
                                               ┌─────────┐          GET /results
                                               │  failed  │
                                               └─────────┘
```

**Job statuses:** `pending` → `running` → `completed` | `failed` | `cancelled`

---

## Endpoints

### `GET /health`

Health check.

**Response:**
```json
{"status": "ok"}
```

---

### `POST /api/scrape`

Submit a new scrape job. The job is dispatched to a background worker immediately.

**Request body:**

| Field | Type | Required | Default | Description |
|-------|------|----------|---------|-------------|
| `platform` | string | yes | — | One of: `tiktok`, `instagram`, `twitter`, `linkedin`, `gab` |
| `query` | string | yes | — | Search query text |
| `start_datetime` | ISO 8601 | no | `null` | Only keep items created after this time |
| `end_datetime` | ISO 8601 | no | `null` | Only keep items created before this time |
| `credentials` | object | yes | — | Platform login credentials (see below) |
| `language` | string | no | `null` | ISO 639-1 language code (e.g. `"da"` for Danish). Currently supported on **Twitter only** — appends `lang:` operator to the search query. Ignored on other platforms. |
| `max_items` | integer | no | `500` | Stop scrolling after this many items (1–10,000) |
| `collect_mode` | string | no | `"posts"` | One of: `"posts"`, `"comments"`, `"both"`. Controls what type of content to collect. Currently only **LinkedIn** acts on `"comments"` and `"both"` — other platforms accept the value but collect posts only. |

**Credentials object:**

| Field | Required | Description |
|-------|----------|-------------|
| `username` | yes | Account username or email |
| `password` | yes | Account password |

Credentials are encrypted (Fernet symmetric encryption) before being passed to the worker via Redis, and are **never stored in the database**.

**Example request:**

```bash
curl -X POST http://localhost:8022/api/scrape \
  -H "X-API-Key: $API_KEY" \
  -H "Content-Type: application/json" \
  -d '{
    "platform": "twitter",
    "query": "climate change",
    "start_datetime": "2025-01-01T00:00:00Z",
    "end_datetime": "2025-03-01T00:00:00Z",
    "credentials": {"username": "myuser", "password": "mypass"},
    "max_items": 500,
    "collect_mode": "posts"
  }'
```

**Response** (`201 Created`):

```json
{
  "id": "a1b2c3d4e5f6...",
  "platform": "twitter",
  "query": "climate change",
  "start_datetime": "2025-01-01T00:00:00Z",
  "end_datetime": "2025-03-01T00:00:00Z",
  "status": "pending",
  "collect_mode": "posts",
  "celery_task_id": "abc123-...",
  "items_collected": 0,
  "error_message": null,
  "created_at": "2025-03-03T12:00:00Z",
  "started_at": null,
  "completed_at": null
}
```

**Errors:**
- `422` — Invalid platform name, empty query, or missing credentials.

---

### `GET /api/scrape/{job_id}`

Poll the status of a scrape job.

**Example:**
```bash
curl -H "X-API-Key: $API_KEY" http://localhost:8022/api/scrape/a1b2c3d4e5f6
```

**Response** (`200 OK`):
```json
{
  "id": "a1b2c3d4e5f6...",
  "platform": "twitter",
  "query": "climate change",
  "start_datetime": "2025-01-01T00:00:00Z",
  "end_datetime": "2025-03-01T00:00:00Z",
  "status": "completed",
  "celery_task_id": "abc123-...",
  "items_collected": 347,
  "error_message": null,
  "created_at": "2025-03-03T12:00:00Z",
  "started_at": "2025-03-03T12:00:01Z",
  "completed_at": "2025-03-03T12:05:23Z"
}
```

**Errors:**
- `404` — Job ID not found.

**Polling pattern:**
```bash
# Poll every 5 seconds until done
while true; do
  STATUS=$(curl -s -H "X-API-Key: $API_KEY" http://localhost:8022/api/scrape/$JOB_ID | python3 -c "import sys,json; print(json.load(sys.stdin)['status'])")
  echo "Status: $STATUS"
  [ "$STATUS" = "completed" ] || [ "$STATUS" = "failed" ] && break
  sleep 5
done
```

---

### `GET /api/scrape/{job_id}/results`

Retrieve collected items with pagination.

**Query parameters:**

| Parameter | Type | Default | Range | Description |
|-----------|------|---------|-------|-------------|
| `offset` | integer | `0` | 0+ | Number of items to skip |
| `limit` | integer | `100` | 1–1000 | Number of items to return |

**Example:**
```bash
curl -H "X-API-Key: $API_KEY" "http://localhost:8022/api/scrape/a1b2c3d4e5f6/results?offset=0&limit=50"
```

**Response** (`200 OK`):

```json
{
  "items": [
    {
      "id": 1,
      "item_id": "1750000000000001",
      "platform": "twitter",
      "data": { ... },
      "source_url": "https://x.com/i/api/graphql/.../SearchTimeline?...",
      "item_type": "post",
      "collected_at": "2025-03-03T12:02:15Z",
      "is_partial": false
    }
  ],
  "total": 347,
  "offset": 0,
  "limit": 50
}
```

Each item in the `items` array contains:

| Field | Type | Description |
|-------|------|-------------|
| `id` | integer | Auto-increment database ID |
| `item_id` | string | Platform-native ID (e.g., tweet ID, TikTok video ID) |
| `platform` | string | Platform name |
| `data` | object | **Full raw API data** — the complete JSON object as returned by the platform's internal API. Structure varies by platform (see [Platform Data Reference](#platform-data-reference) below) |
| `source_url` | string | The internal API URL that the data was intercepted from |
| `item_type` | string | `"post"` or `"comment"` — indicates the type of collected item |
| `collected_at` | ISO 8601 | When the item was captured |
| `is_partial` | boolean | `true` if the item is missing some fields (Instagram only — see below) |

**Errors:**
- `404` — Job ID not found.

---

### `GET /api/scrape/{job_id}/results/export`

Download all items as a streaming [NDJSON](http://ndjson.org/) file (one JSON object per line). Suitable for piping into data processing pipelines.

**Example:**
```bash
curl -H "X-API-Key: $API_KEY" -o results.ndjson http://localhost:8022/api/scrape/a1b2c3d4e5f6/results/export
```

**Response:** A file download (`application/x-ndjson`) where each line is the raw `data` object of one item:

```
{"id":"1750000000000001","legacy":{"full_text":"Climate research shows...","created_at":"Wed Jan 01 12:00:00 +0000 2025",...},...}
{"id":"1750000000000002","legacy":{"full_text":"New report on emissions",...},...}
```

**Errors:**
- `404` — Job ID not found.

---

### `POST /api/scrape/{job_id}/cancel`

Cancel a running or pending job.

**Example:**
```bash
curl -X POST -H "X-API-Key: $API_KEY" http://localhost:8022/api/scrape/a1b2c3d4e5f6/cancel
```

**Response** (`200 OK`):
```json
{
  "id": "a1b2c3d4e5f6...",
  "status": "cancelled",
  ...
}
```

**Errors:**
- `404` — Job ID not found.
- `400` — Job is already completed, failed, or cancelled.

---

## Platform Data Reference

Each platform returns different data structures in the `data` field. Autozee stores the raw JSON exactly as it appears in the platform's internal API, matching Zeeschuimer's approach. This preserves full data fidelity — you decide what to extract downstream.

Below is a reference for the key fields you will find in each platform's data.

---

### TikTok

**Item ID:** Video ID (e.g., `"7300000000000001"`)

**Key fields:**

```json
{
  "id": "7300000000000001",
  "desc": "Climate change video #fyp #science",
  "createTime": "1704067200",
  "author": {
    "uniqueId": "username",
    "nickname": "Display Name",
    "id": "6900000000000001",
    "avatarThumb": "https://..."
  },
  "music": {
    "id": "100",
    "title": "Original Sound",
    "authorName": "creator"
  },
  "stats": {
    "diggCount": 1000,
    "shareCount": 50,
    "commentCount": 200,
    "playCount": 50000,
    "collectCount": 300
  },
  "video": {
    "duration": 30,
    "cover": "https://...",
    "playAddr": "https://..."
  },
  "challenges": [
    {"title": "fyp"},
    {"title": "science"}
  ]
}
```

**Timestamp extraction:** `createTime` is a Unix timestamp (seconds).

**Filtering:** Livestreams (items with `liveRoomInfo`) are automatically excluded.

**Date filtering:** Post-hoc only. TikTok search does not support date range operators, so `start_datetime`/`end_datetime` are applied after collection by comparing `createTime`.

---

### X/Twitter

**Item ID:** Tweet ID string (e.g., `"1750000000000001"`)

**Key fields (GraphQL format — most common):**

```json
{
  "id": "1750000000000001",
  "promoted": false,
  "__typename": "Tweet",
  "rest_id": "1750000000000001",
  "core": {
    "user_results": {
      "result": {
        "legacy": {
          "screen_name": "researcher1",
          "name": "Dr. Researcher",
          "followers_count": 5000,
          "verified": false
        }
      }
    }
  },
  "legacy": {
    "id_str": "1750000000000001",
    "full_text": "Climate research shows concerning trends #science",
    "created_at": "Wed Jan 01 12:00:00 +0000 2025",
    "user_id_str": "900001",
    "retweet_count": 42,
    "favorite_count": 150,
    "reply_count": 12,
    "entities": {
      "hashtags": [{"text": "science"}],
      "urls": [...],
      "user_mentions": [...]
    }
  }
}
```

**Legacy adaptive.json format** (older API, less common):

```json
{
  "id": "8800000001",
  "type": "adaptive",
  "legacy": {
    "id_str": "8800000001",
    "full_text": "Tweet text here",
    "created_at": "Fri Jan 03 08:00:00 +0000 2025",
    "user_id_str": "user_legacy_1"
  },
  "user": {
    "screen_name": "legacyuser1",
    "id_str": "user_legacy_1"
  }
}
```

**Enrichment added by Autozee:**
- `id` — set from `legacy.id_str` (GraphQL) or entry ID (adaptive)
- `promoted` — `true` if the tweet had `promotedMetadata` (i.e., it's an ad)

**Timestamp extraction:** `legacy.created_at` in the format `"Wed Jan 01 12:00:00 +0000 2025"`.

**Date filtering:** X/Twitter supports native date operators. When you provide `start_datetime`/`end_datetime`, the search query automatically includes `since:2025-01-01 until:2025-03-01`, so the platform itself filters results. Post-hoc filtering is also applied as a safety net.

**Items excluded:** Pagination cursors, `TweetUnavailable` entries.

---

### Instagram

**Item ID:** Media ID (e.g., `"3300000000000001"`)

**Key fields:**

```json
{
  "id": "3300000000000001",
  "media_type": 1,
  "caption": {
    "text": "Beautiful sunset #nature",
    "created_at": 1704067200
  },
  "user": {
    "username": "photographer1",
    "pk": "100001",
    "full_name": "Photo Grapher",
    "is_verified": false
  },
  "taken_at": 1704067200,
  "like_count": 500,
  "comment_count": 23,
  "image_versions2": {
    "candidates": [
      {"url": "https://...", "width": 1080, "height": 1080}
    ]
  },
  "video_versions": [
    {"url": "https://...", "width": 1080, "height": 1920}
  ],
  "product_type": "feed",
  "_zs_partial": false,
  "_zs_instagram_view": "frontpage",
  "_zs_html_embedded_json": false
}
```

**`media_type` values:** `1` = image, `2` = video, `8` = carousel/album

**Enrichment added by Autozee:**

| Field | Type | Description |
|-------|------|-------------|
| `_zs_partial` | boolean | `true` if the item is missing `caption`, `video_versions`, or `media_type`. Partial items come from grid/thumbnail views. |
| `_zs_instagram_view` | string | Which page the item was captured from: `frontpage`, `explore`, `search`, `user_posts`, `user_reels`, `user_tagged`, `single_post`, `single_reel`, `reels`, `reels_audio`, `popular`, `location` |
| `_zs_html_embedded_json` | boolean | `true` if the data was extracted from HTML (embedded JSON) rather than a direct JSON API response |

**Partial item upgrades:** Instagram grid pages often return items without captions or video URLs. If the user later scrolls to the individual post, Autozee captures the full version and automatically upgrades the partial item. The `is_partial` flag on the API response reflects the final state.

**Timestamp extraction:** `taken_at` is a Unix timestamp (seconds).

**Date filtering:** Post-hoc only. Instagram search does not support date range operators.

**Items excluded:** Ads (`product_type == "ad"` or Facebook ad links), items with no `user`, story highlights, logging/tracking requests.

---

### LinkedIn

**Item ID:** Activity URN string (e.g., `"urn:li:fs_updateV2:(urn:li:activity:7100000000000001,AGGREGATED_FEED)"`)

**Key fields:**

```json
{
  "id": "urn:li:fs_updateV2:(urn:li:activity:7100000000000001,AGGREGATED_FEED)",
  "entityUrn": "urn:li:fs_updateV2:(urn:li:activity:7100000000000001,AGGREGATED_FEED)",
  "commentary": {
    "text": {
      "text": "Interesting article about AI and its impact on research..."
    }
  },
  "*actor": {
    "entityUrn": "urn:li:member:12345",
    "firstName": "Jane",
    "lastName": "Doe",
    "headline": "AI Researcher at University",
    "publicIdentifier": "janedoe"
  },
  "*socialDetail": {
    "totalSocialActivityCounts": {
      "numLikes": 42,
      "numComments": 5,
      "numShares": 3
    }
  }
}
```

**URN resolution:** LinkedIn's API returns normalized data where fields prefixed with `*` (like `*actor`) contain URN references to other objects. Autozee automatically resolves these references, replacing the URN string with the actual object. This means you get fully denormalized data with all referenced entities inlined.

**Timestamp extraction:** LinkedIn items do not have a simple timestamp field. Date filtering is applied post-hoc using whatever date fields are available in the item.

**Date filtering:** Post-hoc only. LinkedIn search does not expose date operators.

**Items excluded:** Non-activity URNs (job postings, ads, settings, typeahead suggestions). Only posts matching `urn:li:activity:...` are kept.

**Comments** (`collect_mode: "comments"` or `"both"`):

When comment collection is enabled, Autozee opens the comment section on each post and captures comment API responses from `voyagerSocialDashComments` endpoints. Comments have `item_type: "comment"` and use this structure:

```json
{
  "id": "urn:li:comment:(activity:7100000000000001,7100000000000002)",
  "$type": "com.linkedin.voyager.dash.social.Comment",
  "entityUrn": "urn:li:comment:(activity:7100000000000001,7100000000000002)",
  "createdAt": 1704067200000,
  "commentary": {
    "text": "Great insights on this topic!"
  },
  "*commenter": {
    "entityUrn": "urn:li:member:12345",
    "firstName": "John",
    "lastName": "Smith"
  }
}
```

**Comment timestamp:** `createdAt` is epoch milliseconds.

---

### Gab

**Item ID:** Post ID string (e.g., `"111222333"`)

**Feed/explore format (most common):**

```json
{
  "id": "111222333",
  "i": "111222333",
  "c": "This is a test post about climate.",
  "ai": "author1",
  "author_info": {
    "i": "author1",
    "un": "testuser1",
    "nt": "Bio text (HTML stripped)"
  },
  "link_info": {
    "id": "card1",
    "url": "https://example.com",
    "title": "Example Article"
  },
  "image_info": [
    {"i": "media1", "type": "image", "url": "https://gab.com/media/1.jpg"},
    {"i": "media2", "type": "image", "url": "https://gab.com/media/2.jpg"}
  ]
}
```

**Search format:**

```json
{
  "id": "444555666",
  "c": "Search result about climate change.",
  "content": "<p>Search result about <em>climate change</em>.</p>",
  "account": {
    "username": "searcher1",
    "display_name": "Searcher One"
  }
}
```

**Field reference (feed format — short field names):**

| Field | Description |
|-------|-------------|
| `i` / `id` | Post ID |
| `c` | Post content (HTML tags stripped) |
| `ai` | Author ID |
| `pci` | Preview card ID |
| `mai` | Media attachment IDs (array) |

**Enrichment added by Autozee:**
- `author_info` — Full author object joined from the response's author array
- `link_info` — Preview card/link object joined from the cards array
- `image_info` — Array of media attachment objects joined from the media array
- `c` — HTML tags stripped from content
- `author_info.nt` — HTML tags stripped from author bio

**Timestamp extraction:** `created_at` in ISO 8601 format (when present in the raw data).

**Date filtering:** Post-hoc only. Gab search does not support date range operators.

---

## Date Filtering

| Platform | Native date support | How `start_datetime`/`end_datetime` work |
|----------|--------------------|-----------------------------------------|
| **X/Twitter** | Yes — `since:` and `until:` operators | Added to search query automatically + post-hoc validation |
| **TikTok** | No | Post-hoc filter on `createTime` |
| **Instagram** | No | Post-hoc filter on `taken_at` |
| **LinkedIn** | No | Post-hoc filter (best effort) |
| **Gab** | No | Post-hoc filter on `created_at` |

Post-hoc filtering means Autozee collects all items the platform returns, then removes items outside the date range before saving to the database. This means `items_collected` in the job status reflects the filtered count.

---

## Comment Collection (`collect_mode`)

| Platform | `"posts"` | `"comments"` | `"both"` |
|----------|-----------|--------------|----------|
| **LinkedIn** | Posts only (default) | Scrolls to load posts, then opens comment sections | Posts + comments |
| **X/Twitter** | Posts only | Accepted, ignored (posts only) | Accepted, ignored (posts only) |
| **TikTok** | Posts only | Accepted, ignored (posts only) | Accepted, ignored (posts only) |
| **Instagram** | Posts only | Accepted, ignored (posts only) | Accepted, ignored (posts only) |
| **Gab** | Posts only | Accepted, ignored (posts only) | Accepted, ignored (posts only) |

Items collected as comments have `item_type: "comment"` in the results; posts have `item_type: "post"`.

---

## Configuration

Environment variables (set in `.env`):

| Variable | Default | Description |
|----------|---------|-------------|
| `DATABASE_URL` | `sqlite+aiosqlite:///./data/autozee.db` | Database connection string |
| `REDIS_URL` | `redis://redis:6379/0` | Redis URL |
| `CELERY_BROKER_URL` | `redis://redis:6379/0` | Celery broker URL |
| `CELERY_RESULT_BACKEND` | `redis://redis:6379/0` | Celery result backend URL |
| `PLAYWRIGHT_HEADLESS` | `true` | Run browser headless (`false` for debugging) |
| `PROXY_URL` | — | Optional HTTP proxy for browser traffic (e.g., residential proxy) |
| `API_KEY` | Auto-generated | API key for authenticating requests (set a strong value in production) |
| `CREDENTIAL_ENCRYPTION_KEY` | Auto-generated | Fernet key for encrypting credentials in transit via Redis |
| `REDIS_PASSWORD` | — | Password for Redis authentication |

---

## Complete Example

Collect tweets about "climate change" from January 2025:

```bash
API_KEY="your-api-key"  # from .env

# 1. Submit the job
JOB_ID=$(curl -s -X POST http://localhost:8022/api/scrape \
  -H "X-API-Key: $API_KEY" \
  -H "Content-Type: application/json" \
  -d '{
    "platform": "twitter",
    "query": "climate change",
    "start_datetime": "2025-01-01T00:00:00Z",
    "end_datetime": "2025-02-01T00:00:00Z",
    "credentials": {"username": "myuser", "password": "mypass"},
    "max_items": 200
  }' | python3 -c "import sys,json; print(json.load(sys.stdin)['id'])")

echo "Job ID: $JOB_ID"

# 2. Poll until complete
while true; do
  RESPONSE=$(curl -s -H "X-API-Key: $API_KEY" http://localhost:8022/api/scrape/$JOB_ID)
  STATUS=$(echo $RESPONSE | python3 -c "import sys,json; print(json.load(sys.stdin)['status'])")
  ITEMS=$(echo $RESPONSE | python3 -c "import sys,json; print(json.load(sys.stdin)['items_collected'])")
  echo "Status: $STATUS | Items: $ITEMS"
  [ "$STATUS" = "completed" ] || [ "$STATUS" = "failed" ] && break
  sleep 5
done

# 3. Check for errors
ERROR=$(echo $RESPONSE | python3 -c "import sys,json; print(json.load(sys.stdin)['error_message'])")
if [ "$ERROR" != "None" ]; then
  echo "Job failed: $ERROR"
  exit 1
fi

# 4. Download results as NDJSON
curl -H "X-API-Key: $API_KEY" -o tweets.ndjson http://localhost:8022/api/scrape/$JOB_ID/results/export
echo "Downloaded $(wc -l < tweets.ndjson) items"

# 5. Or fetch paginated results
curl -s -H "X-API-Key: $API_KEY" "http://localhost:8022/api/scrape/$JOB_ID/results?offset=0&limit=10" | python3 -m json.tool
```

---

## Python Client Example

```python
import httpx
import time

BASE = "http://localhost:8022"
HEADERS = {"X-API-Key": "your-api-key"}  # from .env

# Submit job
resp = httpx.post(f"{BASE}/api/scrape", headers=HEADERS, json={
    "platform": "instagram",
    "query": "street photography",
    "credentials": {"username": "myuser", "password": "mypass"},
    "max_items": 100,
})
job = resp.json()
job_id = job["id"]
print(f"Job {job_id} created")

# Poll
while True:
    job = httpx.get(f"{BASE}/api/scrape/{job_id}", headers=HEADERS).json()
    print(f"Status: {job['status']} | Items: {job['items_collected']}")
    if job["status"] in ("completed", "failed", "cancelled"):
        break
    time.sleep(5)

# Fetch results page by page
offset = 0
all_items = []
while True:
    page = httpx.get(
        f"{BASE}/api/scrape/{job_id}/results",
        headers=HEADERS,
        params={"offset": offset, "limit": 100},
    ).json()
    all_items.extend(page["items"])
    if offset + page["limit"] >= page["total"]:
        break
    offset += page["limit"]

print(f"Fetched {len(all_items)} items")

# Access platform-specific data
for item in all_items:
    data = item["data"]
    print(f"  [{item['item_id']}] @{data['user']['username']}: {data.get('caption', {}).get('text', '')[:80]}")
```

---

## Error Handling

| HTTP Status | Meaning |
|-------------|---------|
| `200` | Success |
| `201` | Job created successfully |
| `400` | Bad request (e.g., cancelling an already-completed job) |
| `401` | Invalid or missing API key |
| `404` | Job not found |
| `422` | Validation error (invalid platform, missing required fields) |

All error responses follow this format:
```json
{"detail": "Error message here"}
```

When a scrape job fails (login error, timeout, platform block), the job's `status` will be `"failed"` and the `error_message` field will contain details.

---

## Limitations

- **CAPTCHAs:** Platforms may present CAPTCHAs for headless browser logins, especially from datacenter IPs. Using a residential proxy (`PROXY_URL`) helps mitigate this.
- **2FA:** Accounts with two-factor authentication enabled are not currently supported. Use accounts without 2FA.
- **Rate limits / bans:** Automated scraping risks account restrictions. Use dedicated research accounts.
- **Platform API changes:** Internal APIs change without notice. If a platform updates its response format, the parser may need updating. Test fixture failures indicate this.
- **One browser at a time:** The Celery worker runs one browser concurrently (`worker_concurrency=1`). Jobs are queued and processed sequentially.
- **SQLite single writer:** Fine for one worker. For multiple workers, switch `DATABASE_URL` to PostgreSQL.
