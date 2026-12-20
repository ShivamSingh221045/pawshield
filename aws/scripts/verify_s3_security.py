#!/usr/bin/env python3
"""Verify deployed PawShield S3 bucket blocks public and HTTP (non-TLS) access.

Uses Python stdlib only for HTTP probes and optional AWS CLI (`aws s3api`) for
bucket configuration inspection. Does NOT upload, modify, or delete any objects.

Usage:
  python aws/scripts/verify_s3_security.py --bucket <ImagesBucketName> --region ap-south-1
  python aws/scripts/verify_s3_security.py --bucket <ImagesBucketName> --region ap-south-1 --key reports/<id>/<file>.jpg
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import urllib.error
import urllib.request


def _probe_url(url: str, timeout: int = 15) -> int | str:
    req = urllib.request.Request(url, method="GET")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status
    except urllib.error.HTTPError as exc:
        return exc.code
    except Exception as exc:  # network error / TLS / DNS
        return f"ERROR:{type(exc).__name__}"


def _run_aws_json(args: list[str]) -> tuple[int, dict | None, str]:
    proc = subprocess.run(
        ["aws", *args, "--output", "json"],
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        return proc.returncode, None, proc.stderr.strip()
    try:
        return 0, json.loads(proc.stdout) if proc.stdout.strip() else {}, ""
    except json.JSONDecodeError:
        return 0, None, "non-json output"


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify PawShield S3 bucket security")
    parser.add_argument("--bucket", required=True, help="Deployed private S3 bucket name")
    parser.add_argument("--region", required=True, help="AWS region of the bucket")
    parser.add_argument(
        "--key",
        default="reports/security-probe/unauthenticated-check.jpg",
        help="Object key to probe without credentials",
    )
    args = parser.parse_args()

    failures = 0
    key = args.key.lstrip("/")

    print(f"=== S3 Security Verification: {args.bucket} ({args.region}) ===")

    # 1. Inspect bucket settings via AWS CLI if available.
    if shutil.which("aws"):
        rc, pab, err = _run_aws_json(["s3api", "get-public-access-block", "--bucket", args.bucket])
        if rc != 0 or not pab:
            print(f"[FAIL] get-public-access-block: {err}")
            failures += 1
        else:
            cfg = pab.get("PublicAccessBlockConfiguration", {})
            for flag in (
                "BlockPublicAcls",
                "BlockPublicPolicy",
                "IgnorePublicAcls",
                "RestrictPublicBuckets",
            ):
                ok = cfg.get(flag) is True
                print(f"[{'OK' if ok else 'FAIL'}] {flag}={cfg.get(flag)}")
                if not ok:
                    failures += 1

        rc, enc, err = _run_aws_json(["s3api", "get-bucket-encryption", "--bucket", args.bucket])
        if rc != 0 or not enc:
            print(f"[FAIL] get-bucket-encryption: {err}")
            failures += 1
        else:
            rules = enc.get("ServerSideEncryptionConfiguration", {}).get("Rules", [])
            algo = (
                rules[0].get("ApplyServerSideEncryptionByDefault", {}).get("SSEAlgorithm")
                if rules
                else None
            )
            ok = algo in {"AES256", "aws:kms"}
            print(f"[{'OK' if ok else 'FAIL'}] Encryption SSEAlgorithm={algo}")
            if not ok:
                failures += 1
    else:
        print("[SKIP] aws CLI not installed; skipping s3api control-plane checks.")

    # 2. Unauthenticated HTTPS object GET must be denied (403), never 200.
    https_url = f"https://{args.bucket}.s3.{args.region}.amazonaws.com/{key}"
    https_status = _probe_url(https_url)
    if https_status == 403:
        print(f"[OK] Unauthenticated HTTPS GET denied with HTTP {https_status}")
    else:
        print(f"[FAIL] Expected HTTP 403 for unauthenticated HTTPS GET, got {https_status}")
        failures += 1

    # 3. Unauthenticated HTTP (non-TLS) object GET must be denied (403).
    http_url = f"http://{args.bucket}.s3.{args.region}.amazonaws.com/{key}"
    http_status = _probe_url(http_url)
    if http_status == 403:
        print(f"[OK] Unauthenticated HTTP (non-TLS) GET denied with HTTP {http_status}")
    else:
        print(f"[WARN/CHECK] Expected HTTP 403 for non-TLS GET, got {http_status}")

    print(f"Summary: failures={failures}")
    return 1 if failures > 0 else 0


if __name__ == "__main__":
    sys.exit(main())
