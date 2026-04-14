#!/usr/bin/env python3
"""Submit scrape jobs defined in a JSON file to the Autozee API."""

import argparse
import hashlib
import json
import sys
import time
from pathlib import Path

import requests


def _job_fingerprint(job: dict) -> str:
    """Create a stable hash from a job's defining fields."""
    key_fields = {
        "platform": job.get("platform"),
        "query": job.get("query"),
        "max_items": job.get("max_items"),
        "start_datetime": job.get("start_datetime"),
        "end_datetime": job.get("end_datetime"),
        "language": job.get("language"),
        "collect_mode": job.get("collect_mode"),
        "max_posts": job.get("max_posts"),
        "max_comments": job.get("max_comments"),
    }
    raw = json.dumps(key_fields, sort_keys=True)
    return hashlib.sha256(raw.encode()).hexdigest()[:16]


def _history_path(jobs_path: str) -> Path:
    """Return the history file path based on the jobs file name."""
    p = Path(jobs_path)
    return p.with_suffix(".history.json")


def load_history(jobs_path: str) -> dict:
    """Load submission history. Maps fingerprint -> {job_id, status, submitted_at}."""
    path = _history_path(jobs_path)
    if path.exists():
        with open(path) as f:
            return json.load(f)
    return {}


def save_history(jobs_path: str, history: dict) -> None:
    path = _history_path(jobs_path)
    with open(path, "w") as f:
        json.dump(history, f, indent=2)


def load_jobs(path: str) -> list[dict]:
    with open(path) as f:
        jobs = json.load(f)
    if not isinstance(jobs, list):
        print(f"Error: expected a JSON array in {path}", file=sys.stderr)
        sys.exit(1)
    return jobs


def submit_job(base_url: str, api_key: str, job: dict, credentials: dict) -> dict:
    payload = {k: v for k, v in job.items() if k != "credentials"}
    payload["credentials"] = credentials
    resp = requests.post(
        f"{base_url}/api/scrape",
        json=payload,
        headers={"X-API-Key": api_key},
        timeout=30,
    )
    resp.raise_for_status()
    return resp.json()


def poll_job(base_url: str, api_key: str, job_id: str, interval: int = 10) -> dict:
    while True:
        resp = requests.get(
            f"{base_url}/api/scrape/{job_id}",
            headers={"X-API-Key": api_key},
            timeout=30,
        )
        resp.raise_for_status()
        data = resp.json()
        status = data["status"]
        if status in ("completed", "failed", "cancelled"):
            return data
        print(f"  [{job_id}] status: {status}, waiting {interval}s...")
        time.sleep(interval)


def main():
    parser = argparse.ArgumentParser(description="Run Autozee collection jobs")
    parser.add_argument("--jobs", default="collections/jobs.json", help="Path to jobs JSON file")
    parser.add_argument("--url", default="http://localhost:8000", help="Autozee API base URL")
    parser.add_argument("--api-key", required=True, help="API key for authentication")
    parser.add_argument("--username", default=None, help="Default platform login username (overridden by per-job credentials in JSON)")
    parser.add_argument("--password", default=None, help="Default platform login password (overridden by per-job credentials in JSON)")
    parser.add_argument("--poll", action="store_true", help="Wait for each job to complete before submitting the next")
    parser.add_argument("--poll-interval", type=int, default=10, help="Seconds between status checks (default: 10)")
    parser.add_argument("--force", action="store_true", help="Resubmit all jobs even if previously completed")
    args = parser.parse_args()

    default_credentials = None
    if args.username and args.password:
        default_credentials = {"username": args.username, "password": args.password}

    jobs = load_jobs(args.jobs)
    history = load_history(args.jobs)
    print(f"Loaded {len(jobs)} job(s) from {args.jobs}\n")

    submitted = 0
    skipped = 0
    for i, job in enumerate(jobs, 1):
        fp = _job_fingerprint(job)
        prev = history.get(fp)

        if prev and not args.force:
            prev_status = prev.get("status", "unknown")
            if prev_status in ("completed", "pending", "running"):
                print(f"[{i}/{len(jobs)}] Skipped (already {prev_status}): "
                      f"platform={job['platform']} query=\"{job['query']}\" "
                      f"[job_id={prev['job_id']}]")
                print()
                skipped += 1
                continue

        # Per-job credentials override CLI defaults
        credentials = job.get("credentials") or default_credentials
        if not credentials:
            print(f"[{i}/{len(jobs)}] Skipped (no credentials): "
                  f"platform={job['platform']} query=\"{job['query']}\"",
                  file=sys.stderr)
            print()
            continue

        print(f"[{i}/{len(jobs)}] Submitting: platform={job['platform']} query=\"{job['query']}\"")
        try:
            data = submit_job(args.url, args.api_key, job, credentials)
            job_id = data["id"]
            print(f"  Created job {job_id}")

            history[fp] = {
                "job_id": job_id,
                "status": data["status"],
                "submitted_at": data["created_at"],
                "platform": job["platform"],
                "query": job["query"],
            }
            save_history(args.jobs, history)
            submitted += 1

            if args.poll:
                final = poll_job(args.url, args.api_key, job_id, args.poll_interval)
                history[fp]["status"] = final["status"]
                save_history(args.jobs, history)
                print(f"  Finished: status={final['status']}, items={final['items_collected']}")
                if final.get("error_message"):
                    print(f"  Error: {final['error_message']}")

        except requests.HTTPError as e:
            print(f"  Failed: {e.response.status_code} {e.response.text}", file=sys.stderr)
        except Exception as e:
            print(f"  Failed: {e}", file=sys.stderr)

        print()

    print(f"Done. Submitted {submitted}, skipped {skipped} (of {len(jobs)} total).")
    if not args.poll and submitted > 0:
        print("Tip: use --poll to wait for each job to finish before starting the next.")


if __name__ == "__main__":
    main()
