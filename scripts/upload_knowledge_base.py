#!/usr/bin/env python3
"""Upload Markdown files to a LibreChat agent's file_search tool resource.

Usage:
    LIBRECHAT_URL=http://localhost:3080 \
    EMAIL=admin@example.com \
    PASSWORD=secret \
    AGENT_ID=agent_xxx \
    DOCS_DIR=/path/to/md \
    MAX_FILES=100 \
    python3 scripts/upload_knowledge_base.py
"""

from __future__ import annotations

import json
import os
import sys
import time
import uuid
import urllib.parse
import urllib.request
from email.generator import BytesGenerator
from io import BytesIO
from pathlib import Path

USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36"
)


def env(key: str, default: str | None = None, required: bool = False) -> str:
    val = os.environ.get(key, default)
    if required and not val:
        sys.exit(f"Missing required env: {key}")
    return val or ""


def login(base_url: str, email: str, password: str) -> str:
    req = urllib.request.Request(
        f"{base_url}/api/auth/login",
        data=json.dumps({"email": email, "password": password}).encode("utf-8"),
        headers={"Content-Type": "application/json", "User-Agent": USER_AGENT},
        method="POST",
    )
    with urllib.request.urlopen(req) as r:
        return json.load(r)["token"]


def encode_multipart(fields: list[tuple[str, str]], file_field: tuple[str, str, bytes, str]) -> tuple[bytes, str]:
    boundary = uuid.uuid4().hex
    buf = BytesIO()
    for name, value in fields:
        buf.write(f"--{boundary}\r\n".encode())
        buf.write(f'Content-Disposition: form-data; name="{name}"\r\n\r\n'.encode())
        buf.write(value.encode("utf-8"))
        buf.write(b"\r\n")
    name, filename, data, mime = file_field
    buf.write(f"--{boundary}\r\n".encode())
    buf.write(
        f'Content-Disposition: form-data; name="{name}"; filename="{filename}"\r\n'.encode("utf-8")
    )
    buf.write(f"Content-Type: {mime}\r\n\r\n".encode())
    buf.write(data)
    buf.write(b"\r\n")
    buf.write(f"--{boundary}--\r\n".encode())
    return buf.getvalue(), f"multipart/form-data; boundary={boundary}"


def upload_file(base_url: str, token: str, agent_id: str, path: Path) -> tuple[bool, str]:
    file_id = str(uuid.uuid4())
    data = path.read_bytes()
    encoded_filename = urllib.parse.quote(path.name)
    fields = [
        ("endpoint", "agents"),
        ("endpointType", "agents"),
        ("file_id", file_id),
        ("agent_id", agent_id),
        ("tool_resource", "file_search"),
        ("width", "0"),
        ("height", "0"),
    ]
    body, content_type = encode_multipart(
        fields, ("file", encoded_filename, data, "text/markdown")
    )
    req = urllib.request.Request(
        f"{base_url}/api/files",
        data=body,
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": content_type,
            "User-Agent": USER_AGENT,
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            raw = r.read().decode("utf-8", "replace")
            if 200 <= r.status < 300:
                return True, raw[:200]
            return False, f"HTTP {r.status}: {raw[:300]}"
    except urllib.error.HTTPError as e:
        return False, f"HTTP {e.code}: {e.read().decode('utf-8', 'replace')[:300]}"
    except Exception as e:  # noqa: BLE001
        return False, f"EXC: {e}"


def main() -> int:
    base_url = env("LIBRECHAT_URL", "http://localhost:3080").rstrip("/")
    email = env("EMAIL", required=True)
    password = env("PASSWORD", required=True)
    agent_id = env("AGENT_ID", required=True)
    docs_dir = Path(env("DOCS_DIR", required=True))
    max_files = int(env("MAX_FILES", "100"))
    sleep_between = float(env("SLEEP", "1.0"))

    if not docs_dir.is_dir():
        sys.exit(f"DOCS_DIR not found: {docs_dir}")

    print(f"[1/3] Logging in as {email}...")
    token = login(base_url, email, password)
    print(f"      Token OK (len={len(token)})")

    all_files = sorted(
        p for p in docs_dir.rglob("*.md") if p.is_file() and not p.name.startswith("_conversion_report")
    )
    selected = all_files[:max_files]
    print(f"[2/3] Found {len(all_files)} .md files, uploading first {len(selected)}")

    success = 0
    failed = 0
    failures: list[tuple[str, str]] = []

    for idx, path in enumerate(selected, 1):
        rel = path.relative_to(docs_dir)
        print(f"  [{idx:>3}/{len(selected)}] {rel}", end=" ... ", flush=True)
        ok, info = upload_file(base_url, token, agent_id, path)
        if ok:
            print("OK")
            success += 1
        else:
            print(f"FAIL ({info})")
            failed += 1
            failures.append((str(rel), info))
        if sleep_between > 0:
            time.sleep(sleep_between)

    print()
    print("[3/3] Done")
    print(f"  Success: {success}")
    print(f"  Failed:  {failed}")
    if failures:
        print("\nFirst 10 failures:")
        for name, info in failures[:10]:
            print(f"  - {name}: {info}")
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
