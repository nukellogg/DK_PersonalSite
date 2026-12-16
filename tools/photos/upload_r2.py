#!/usr/bin/env python3
"""Upload an album's web copies (built by build_album.py) to Cloudflare R2.

Credentials come from the environment, never from the repo:
    R2_ACCESS_KEY_ID, R2_SECRET_ACCESS_KEY
Optional: R2_ACCOUNT_ID (defaults to Dean's account), R2_BUCKET.

Usage:
    python3 upload_r2.py --out DIR --slug 2026-12-rwanda-gorillas [--bucket NAME]

Skips objects that already exist with the same size. Sets long cache headers;
files are content-stable (rebuild under a new name if a photo changes).
"""
import argparse
import os
import sys

import boto3
from botocore.config import Config

TYPES = {".jpg": "image/jpeg", ".mp4": "video/mp4"}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True, help="build output dir (contains <slug>/w,t,v)")
    ap.add_argument("--slug", required=True)
    ap.add_argument("--bucket", default=os.environ.get("R2_BUCKET", "dk-photos"))
    a = ap.parse_args()
    account = os.environ.get("R2_ACCOUNT_ID", "e6c12d246cab71711957827e46669354")
    s3 = boto3.client(
        "s3",
        endpoint_url=f"https://{account}.r2.cloudflarestorage.com",
        aws_access_key_id=os.environ["R2_ACCESS_KEY_ID"],
        aws_secret_access_key=os.environ["R2_SECRET_ACCESS_KEY"],
        region_name="auto",
        config=Config(signature_version="s3v4", retries={"max_attempts": 5}),
    )
    existing = {}
    for page in s3.get_paginator("list_objects_v2").paginate(Bucket=a.bucket, Prefix=a.slug + "/"):
        for o in page.get("Contents", []):
            existing[o["Key"]] = o["Size"]

    root = os.path.join(a.out, a.slug)
    n_up = n_skip = 0
    for dirpath, _, files in os.walk(root):
        for f in sorted(files):
            ext = os.path.splitext(f)[1].lower()
            if ext not in TYPES:
                continue
            path = os.path.join(dirpath, f)
            key = os.path.relpath(path, a.out).replace(os.sep, "/")
            if existing.get(key) == os.path.getsize(path):
                n_skip += 1
                continue
            s3.upload_file(path, a.bucket, key, ExtraArgs={
                "ContentType": TYPES[ext],
                "CacheControl": "public, max-age=31536000, immutable",
            })
            n_up += 1
            print("up", key, file=sys.stderr)
    print(f"uploaded {n_up}, already there {n_skip}", file=sys.stderr)


if __name__ == "__main__":
    main()
