#!/usr/bin/env python3
"""Repeatable PawShield API smoke test (Member 4).

Uses Python stdlib only (no third-party dependencies).
Never prints presigned URLs, query strings, or auth tokens.

Usage:
  python aws/scripts/smoke_test.py --base-url http://localhost:8000
  python aws/scripts/smoke_test.py --base-url https://<api-id>.execute-api.<region>.amazonaws.com --image sample.jpg
"""

from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any


def _request_json(
    method: str,
    url: str,
    *,
    payload: dict[str, Any] | None = None,
    headers: dict[str, str] | None = None,
    timeout: int = 15,
) -> tuple[int, dict[str, Any]]:
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    req_headers = {"Accept": "application/json"}
    if payload is not None:
        req_headers["Content-Type"] = "application/json"
    if headers:
        req_headers.update(headers)
    req = urllib.request.Request(url, data=data, headers=req_headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8")
            return resp.status, json.loads(raw) if raw else {}
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8")
        try:
            body = json.loads(raw) if raw else {}
        except json.JSONDecodeError:
            body = {"raw": raw[:200]}
        return exc.code, body


def _put_image(upload_url: str, image_path: Path, content_type: str, timeout: int = 30) -> int:
    image_bytes = image_path.read_bytes()
    req = urllib.request.Request(
        upload_url,
        data=image_bytes,
        headers={"Content-Type": content_type},
        method="PUT",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status
    except urllib.error.HTTPError as exc:
        return exc.code


def main() -> int:
    parser = argparse.ArgumentParser(description="PawShield end-to-end API smoke test")
    parser.add_argument("--base-url", required=True, help="Backend base URL (no trailing slash)")
    parser.add_argument("--image", help="Optional JPEG/PNG path to test direct S3 presigned PUT")
    parser.add_argument("--content-type", default="image/jpeg", choices=["image/jpeg", "image/png"])
    parser.add_argument("--poll-seconds", type=int, default=45, help="Max wait for async AI processing")
    args = parser.parse_args()

    base = args.base_url.rstrip("/")
    print(f"[1/5] Checking health: GET {base}/health")
    status, body = _request_json("GET", f"{base}/health")
    if status != 200:
        print(f"FAIL: /health returned {status}: {body}")
        return 1
    print("  OK")

    file_size = 2048
    image_path: Path | None = None
    if args.image:
        image_path = Path(args.image)
        if not image_path.is_file():
            print(f"FAIL: image file not found: {image_path}")
            return 1
        file_size = image_path.stat().st_size

    print("[2/5] Creating report: POST /api/v1/reports")
    status, created = _request_json(
        "POST",
        f"{base}/api/v1/reports",
        payload={
            "description": "Smoke test synthetic report (safe to delete)",
            "latitude": 26.7606,
            "longitude": 83.3732,
            "content_type": args.content_type,
            "file_size_bytes": file_size,
        },
    )
    if status != 201:
        print(f"FAIL: POST /api/v1/reports returned {status}: {created}")
        return 1

    report_id = created.get("report_id")
    upload_url = created.get("upload_url")
    expires_in = created.get("expires_in_seconds")
    # Never log upload_url (contains presigned signature).
    print(f"  OK: report_id={report_id}, status={created.get('status')}, expires_in_seconds={expires_in}")

    if image_path is not None and isinstance(upload_url, str):
        print("[3/5] Uploading image bytes directly via presigned PUT (URL redacted)")
        put_status = _put_image(upload_url, image_path, args.content_type)
        if put_status not in (200, 204):
            print(f"FAIL: presigned PUT returned HTTP {put_status}")
            return 1
        print(f"  OK: HTTP {put_status}")

        print(f"[4/5] Confirming upload: POST /api/v1/reports/{report_id}/confirm-upload")
        conf_status, conf_body = _request_json(
            "POST", f"{base}/api/v1/reports/{report_id}/confirm-upload"
        )
        if conf_status != 200:
            print(f"FAIL: confirm-upload returned {conf_status}: {conf_body}")
            return 1
        print(f"  OK: status={conf_body.get('status')}")

        deadline = time.time() + args.poll_seconds
        final_status = conf_body.get("status")
        while time.time() < deadline and final_status == "processing":
            time.sleep(3)
            _, rep = _request_json("GET", f"{base}/api/v1/reports/{report_id}")
            final_status = rep.get("status")
            print(f"  Polling report status: {final_status}")
        if final_status == "processing":
            print("WARN: Report still 'processing' after poll window; inspect CloudWatch & DLQ.")
    else:
        print("[3/5] Skipped presigned PUT (no --image supplied)")
        print("[4/5] Skipped confirm-upload (no --image supplied)")

    print("[5/5] Checking heatmap: GET /api/v1/reports/heatmap")
    hm_status, hm_body = _request_json("GET", f"{base}/api/v1/reports/heatmap")
    if hm_status != 200:
        print(f"FAIL: heatmap returned {hm_status}: {hm_body}")
        return 1
    points = hm_body.get("points", [])
    print(f"  OK: heatmap points={len(points)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
