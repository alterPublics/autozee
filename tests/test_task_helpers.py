"""Tests for task helper functions — _extract_timestamp, _sanitize_error, crypto."""

from datetime import datetime, timezone

from autozee.crypto import decrypt_credentials, encrypt_credentials
from autozee.tasks.scrape_task import _extract_timestamp, _sanitize_error


# --- _extract_timestamp ---

def test_extract_tiktok_timestamp():
    item = {"createTime": "1704067200"}
    ts = _extract_timestamp(item, "tiktok")
    assert ts == datetime(2024, 1, 1, 0, 0, tzinfo=timezone.utc)


def test_extract_twitter_timestamp():
    item = {"legacy": {"created_at": "Wed Jan 01 12:00:00 +0000 2025"}}
    ts = _extract_timestamp(item, "twitter")
    assert ts is not None
    assert ts.year == 2025
    assert ts.month == 1


def test_extract_instagram_timestamp():
    item = {"taken_at": 1704067200}
    ts = _extract_timestamp(item, "instagram")
    assert ts == datetime(2024, 1, 1, 0, 0, tzinfo=timezone.utc)


def test_extract_gab_timestamp():
    item = {"created_at": "2025-01-15T10:30:00Z"}
    ts = _extract_timestamp(item, "gab")
    assert ts is not None
    assert ts.year == 2025


def test_extract_linkedin_timestamp():
    # publishedAt in milliseconds
    item = {"publishedAt": 1704067200000}
    ts = _extract_timestamp(item, "linkedin")
    assert ts == datetime(2024, 1, 1, 0, 0, tzinfo=timezone.utc)


def test_extract_linkedin_comment_timestamp():
    """LinkedIn comments use createdAt (epoch ms)."""
    item = {"createdAt": 1704067200000}
    ts = _extract_timestamp(item, "linkedin")
    assert ts == datetime(2024, 1, 1, 0, 0, tzinfo=timezone.utc)


def test_extract_no_timestamp():
    item = {"some_field": "no timestamp here"}
    ts = _extract_timestamp(item, "unknown")
    assert ts is None


def test_extract_malformed_timestamp():
    item = {"createTime": "not-a-number"}
    ts = _extract_timestamp(item, "tiktok")
    assert ts is None


def test_extract_twitter_malformed():
    item = {"legacy": {"created_at": "not a real date"}}
    ts = _extract_timestamp(item, "twitter")
    assert ts is None


# --- _sanitize_error ---

def test_sanitize_strips_file_paths():
    exc = Exception("Error in /app/autozee/tasks/scrape_task.py line 42")
    msg = _sanitize_error(exc)
    assert "/app/" not in msg
    assert "[redacted]" in msg


def test_sanitize_strips_redis_urls():
    exc = Exception("Connection to redis://secret:pass@redis:6379/0 failed")
    msg = _sanitize_error(exc)
    assert "secret" not in msg
    assert "pass" not in msg


def test_sanitize_truncates():
    exc = Exception("x" * 1000)
    msg = _sanitize_error(exc)
    assert len(msg) <= 500


def test_sanitize_preserves_type():
    exc = ValueError("something broke")
    msg = _sanitize_error(exc)
    assert msg.startswith("ValueError:")


# --- credential encryption ---

def test_encrypt_decrypt_roundtrip():
    creds = {"username": "testuser", "password": "s3cret!"}
    token = encrypt_credentials(creds)
    assert isinstance(token, str)
    assert "testuser" not in token  # should be encrypted
    assert "s3cret" not in token

    result = decrypt_credentials(token)
    assert result == creds


def test_encrypt_decrypt_with_extra_fields():
    creds = {"username": "u", "password": "p", "totp_secret": "JBSWY3DPEHPK3PXP"}
    token = encrypt_credentials(creds)
    result = decrypt_credentials(token)
    assert result == creds
