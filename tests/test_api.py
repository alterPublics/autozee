"""API endpoint tests (no actual scraping — task dispatch is mocked)."""

from unittest.mock import MagicMock, patch

import pytest


async def test_health(client):
    resp = await client.get("/health")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok"}


async def test_health_requires_no_auth(client):
    """Health endpoint should work without API key."""
    resp = await client.get("/health")
    assert resp.status_code == 200


async def test_unauthenticated_request_rejected(client):
    resp = await client.get("/api/scrape/some-id")
    assert resp.status_code == 401


async def test_bad_api_key_rejected(client):
    resp = await client.get(
        "/api/scrape/some-id", headers={"X-API-Key": "wrong-key"}
    )
    assert resp.status_code == 401


async def test_create_job(client, auth_headers):
    mock_task = MagicMock()
    mock_task.id = "celery-task-123"

    with patch("autozee.tasks.scrape_task.run_scrape.delay", return_value=mock_task):
        resp = await client.post(
            "/api/scrape",
            headers=auth_headers,
            json={
                "platform": "gab",
                "query": "test query",
                "credentials": {"username": "u", "password": "p"},
                "max_items": 100,
            },
        )

    assert resp.status_code == 201
    data = resp.json()
    assert data["platform"] == "gab"
    assert data["query"] == "test query"
    assert data["status"] == "pending"
    assert data["celery_task_id"] == "celery-task-123"


async def test_create_job_invalid_platform(client, auth_headers):
    resp = await client.post(
        "/api/scrape",
        headers=auth_headers,
        json={
            "platform": "facebook",
            "query": "test",
            "credentials": {"username": "u", "password": "p"},
        },
    )
    assert resp.status_code == 422


async def test_create_job_missing_credentials(client, auth_headers):
    """Credentials must include username and password."""
    resp = await client.post(
        "/api/scrape",
        headers=auth_headers,
        json={
            "platform": "gab",
            "query": "test",
            "credentials": {"email": "x"},
        },
    )
    assert resp.status_code == 422


async def test_create_job_empty_password(client, auth_headers):
    resp = await client.post(
        "/api/scrape",
        headers=auth_headers,
        json={
            "platform": "gab",
            "query": "test",
            "credentials": {"username": "u", "password": ""},
        },
    )
    assert resp.status_code == 422


async def test_get_job_not_found(client, auth_headers):
    resp = await client.get("/api/scrape/nonexistent", headers=auth_headers)
    assert resp.status_code == 404


async def test_get_results_empty(client, auth_headers):
    mock_task = MagicMock()
    mock_task.id = "celery-task-456"

    with patch("autozee.tasks.scrape_task.run_scrape.delay", return_value=mock_task):
        create_resp = await client.post(
            "/api/scrape",
            headers=auth_headers,
            json={
                "platform": "twitter",
                "query": "test",
                "credentials": {"username": "u", "password": "p"},
            },
        )

    job_id = create_resp.json()["id"]
    resp = await client.get(f"/api/scrape/{job_id}/results", headers=auth_headers)
    assert resp.status_code == 200
    data = resp.json()
    assert data["items"] == []
    assert data["total"] == 0


async def test_cancel_job(client, auth_headers):
    mock_task = MagicMock()
    mock_task.id = "celery-task-789"

    with patch("autozee.tasks.scrape_task.run_scrape.delay", return_value=mock_task):
        create_resp = await client.post(
            "/api/scrape",
            headers=auth_headers,
            json={
                "platform": "gab",
                "query": "test",
                "credentials": {"username": "u", "password": "p"},
            },
        )

    job_id = create_resp.json()["id"]

    with patch("autozee.celery_app.celery.control") as mock_control:
        resp = await client.post(
            f"/api/scrape/{job_id}/cancel", headers=auth_headers
        )

    assert resp.status_code == 200
    assert resp.json()["status"] == "cancelled"


async def test_export_not_found(client, auth_headers):
    resp = await client.get(
        "/api/scrape/nonexistent/results/export", headers=auth_headers
    )
    assert resp.status_code == 404


async def test_create_job_collect_mode_default(client, auth_headers):
    """collect_mode should default to 'posts'."""
    mock_task = MagicMock()
    mock_task.id = "celery-task-cm1"

    with patch("autozee.tasks.scrape_task.run_scrape.delay", return_value=mock_task):
        resp = await client.post(
            "/api/scrape",
            headers=auth_headers,
            json={
                "platform": "linkedin",
                "query": "test",
                "credentials": {"username": "u", "password": "p"},
            },
        )

    assert resp.status_code == 201
    assert resp.json()["collect_mode"] == "posts"


async def test_create_job_collect_mode_both(client, auth_headers):
    """collect_mode='both' should be accepted."""
    mock_task = MagicMock()
    mock_task.id = "celery-task-cm2"

    with patch("autozee.tasks.scrape_task.run_scrape.delay", return_value=mock_task):
        resp = await client.post(
            "/api/scrape",
            headers=auth_headers,
            json={
                "platform": "linkedin",
                "query": "test",
                "credentials": {"username": "u", "password": "p"},
                "collect_mode": "both",
            },
        )

    assert resp.status_code == 201
    assert resp.json()["collect_mode"] == "both"


async def test_create_job_collect_mode_invalid(client, auth_headers):
    """Invalid collect_mode should be rejected."""
    resp = await client.post(
        "/api/scrape",
        headers=auth_headers,
        json={
            "platform": "linkedin",
            "query": "test",
            "credentials": {"username": "u", "password": "p"},
            "collect_mode": "replies",
        },
    )
    assert resp.status_code == 422
