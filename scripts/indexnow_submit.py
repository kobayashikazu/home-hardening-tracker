#!/usr/bin/env python3
"""
Zero-dependency IndexNow CLI for HomeHardeningMap (Python 3.11 standard library only).

Supports:
  - Diff-only URL detection via git history (avoids HTTP 429 from resubmitting unchanged pages)
  - Full sitemap submission (--all) for initial launch or manual workflow dispatch
  - Explicit URL list submission (--urls ...), including deleted/404 pages
  - Live key-file verification (--check-key) & Cloudflare Pages deployment polling (--wait-live)
  - Cryptographic key generation (--generate-key)
  - Safe dry-run mode (--dry-run) and automatic skip when domain is still example.pages.dev
"""

import argparse
import json
import os
import re
import secrets
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_PATH = ROOT / "data" / "states.json"
SITEMAP_PATH = ROOT / "dist" / "sitemap.xml"
DEFAULT_ENDPOINT = "https://api.indexnow.org/indexnow"
PLACEHOLDER_HOSTS = {"example.pages.dev", "example.com", "localhost", "127.0.0.1"}

STATUS_HELP = {
    200: "OK — URLs received and key verified.",
    202: "Accepted — URLs received; search engine is still verifying the key file asynchronously.",
    400: "Bad Request — Invalid payload format or URL encoding.",
    403: "Forbidden — Key file not found at keyLocation or file body does not match key.",
    422: "Unprocessable Entity — URLs do not match host, or key violates 8-128 [A-Za-z0-9-] rule.",
    429: "Too Many Requests — Rate limited (possible spam signal); slow down and submit only changed URLs.",
}


def load_config() -> dict:
    data = json.loads(DATA_PATH.read_text(encoding="utf-8"))
    site = data.get("site", {})
    seo = data.get("seo", {})

    env_domain = (os.environ.get("SITE_DOMAIN") or "").strip()
    file_domain = (site.get("domain") or "").strip()
    domain = (env_domain or file_domain).rstrip("/")
    if domain and "://" not in domain:
        domain = f"https://{domain}"

    parsed = urllib.parse.urlparse(domain)
    host = parsed.netloc
    key = ((os.environ.get("INDEXNOW_KEY") or "").strip() or (seo.get("indexNowKey") or "").strip())
    endpoint = (
        (os.environ.get("INDEXNOW_ENDPOINT") or "").strip()
        or (seo.get("indexNowEndpoint") or "").strip()
        or DEFAULT_ENDPOINT
    )
    return {
        "data": data,
        "domain": domain,
        "host": host,
        "key": key,
        "key_location": f"{domain}/{key}.txt" if domain and key else "",
        "endpoint": endpoint,
    }


def validate_key(key: str) -> None:
    if not re.fullmatch(r"[A-Za-z0-9-]{8,128}", key):
        raise SystemExit(f"ERROR: Invalid IndexNow key '{key}'. Must be 8-128 chars of [A-Za-z0-9-].")


def generate_key() -> None:
    new_key = secrets.token_hex(16)
    data = json.loads(DATA_PATH.read_text(encoding="utf-8"))
    data.setdefault("seo", {})
    data["seo"]["indexNowKey"] = new_key
    data["seo"].setdefault("indexNowEndpoint", DEFAULT_ENDPOINT)
    DATA_PATH.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"Generated new 32-char IndexNow key and saved to data/states.json:\n  {new_key}")
    print("Run `python build.py` to generate dist/<key>.txt and push to deploy before submitting.")


def read_sitemap_urls() -> list[str]:
    if not SITEMAP_PATH.exists():
        raise SystemExit(f"ERROR: {SITEMAP_PATH} not found. Run `python build.py` first.")
    tree = ET.parse(SITEMAP_PATH)
    root = tree.getroot()
    ns = {"sm": "http://www.sitemaps.org/schemas/sitemap/0.9"}
    return [loc.text.strip() for loc in root.findall("sm:url/sm:loc", ns) if loc.text]


def git_run(args: list[str]) -> str | None:
    try:
        res = subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, check=True)
        return res.stdout
    except (subprocess.CalledProcessError, FileNotFoundError):
        return None


def detect_changed_urls(since_commit: str, domain: str) -> list[str]:
    all_urls = read_sitemap_urls()
    if not since_commit or set(since_commit) == {"0"}:
        print("No valid previous commit SHA; selecting all sitemap URLs.")
        return all_urls

    diff_out = git_run(["diff", "--name-only", since_commit, "HEAD"])
    if diff_out is None:
        print("git diff unavailable; falling back to all sitemap URLs.")
        return all_urls

    changed_files = [line.strip() for line in diff_out.splitlines() if line.strip()]
    if not changed_files:
        return []

    # Global code/template/style changes affect all generated HTML pages
    global_triggers = ("build.py", "src/")
    if any(f == "build.py" or f.startswith("src/") for f in changed_files):
        print(f"Global template/asset change detected ({changed_files}); selecting all {len(all_urls)} sitemap URLs.")
        return all_urls

    # Granular diff when only data/states.json changed
    if "data/states.json" not in changed_files:
        print(f"Only non-page files changed ({changed_files}); 0 URLs to submit.")
        return []

    prev_raw = git_run(["show", f"{since_commit}:data/states.json"])
    if not prev_raw:
        return all_urls

    try:
        prev_data = json.loads(prev_raw)
        curr_data = json.loads(DATA_PATH.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return all_urls

    selected: list[str] = []
    index_url = f"{domain}/"

    if prev_data.get("site") != curr_data.get("site"):
        selected.append(index_url)

    if prev_data.get("operator") != curr_data.get("operator"):
        selected.extend([
            index_url,
            f"{domain}/about/",
            f"{domain}/contact/",
            f"{domain}/privacy/",
            f"{domain}/terms/",
        ])

    prev_states = {s["code"]: s for s in prev_data.get("states", [])}
    curr_states = {s["code"]: s for s in curr_data.get("states", [])}

    for code, st in curr_states.items():
        if prev_states.get(code) != st:
            selected.append(index_url)
            if st.get("featured") and st.get("slug"):
                selected.append(f"{domain}/states/{st['slug']}.html")

    # Preserve deterministic order and deduplicate
    deduped = list(dict.fromkeys(selected))
    print(f"Granular JSON diff matched {len(deduped)} changed URL(s).")
    return deduped


def check_key_live(key_location: str, expected_key: str, timeout: int = 15) -> tuple[bool, str]:
    req = urllib.request.Request(
        key_location,
        headers={"User-Agent": "HomeHardeningMap-IndexNow-Verifier/1.0"},
        method="GET",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = resp.read().decode("utf-8", errors="replace").strip()
            if resp.status == 200 and body == expected_key:
                return True, f"HTTP 200 — Live key verified at {key_location}"
            return False, f"HTTP {resp.status} — Body mismatch at {key_location} (got {len(body)} chars)"
    except urllib.error.HTTPError as exc:
        return False, f"HTTP {exc.code} fetching {key_location}"
    except Exception as exc:
        return False, f"Network error fetching {key_location}: {exc}"


def wait_for_live_key(key_location: str, expected_key: str, max_wait_sec: int) -> bool:
    deadline = time.time() + max_wait_sec
    attempt = 0
    while True:
        attempt += 1
        ok, msg = check_key_live(key_location, expected_key)
        print(f"[Key check #{attempt}] {msg}")
        if ok:
            return True
        if time.time() >= deadline:
            return False
        time.sleep(10)


def submit_batch(endpoint: str, host: str, key: str, key_location: str, urls: list[str], dry_run: bool) -> int:
    payload = {
        "host": host,
        "key": key,
        "keyLocation": key_location,
        "urlList": urls,
    }
    raw_body = json.dumps(payload, indent=2).encode("utf-8")

    if dry_run:
        print("=== DRY RUN — IndexNow POST Payload ===")
        print(f"Endpoint: {endpoint}")
        print(raw_body.decode("utf-8"))
        return 200

    req = urllib.request.Request(
        endpoint,
        data=raw_body,
        headers={
            "Content-Type": "application/json; charset=utf-8",
            "User-Agent": "HomeHardeningMap-IndexNow-Client/1.0",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            code = resp.status
            print(f"IndexNow response: HTTP {code} — {STATUS_HELP.get(code, 'Success')}")
            return code
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace").strip()
        print(f"IndexNow error: HTTP {exc.code} — {STATUS_HELP.get(exc.code, exc.reason)}")
        if detail:
            print(f"Response body: {detail}")
        return exc.code


def main() -> None:
    parser = argparse.ArgumentParser(description="Submit updated HomeHardeningMap URLs to Bing/IndexNow.")
    parser.add_argument("--generate-key", action="store_true", help="Generate a new 32-char hex key in data/states.json.")
    parser.add_argument("--check-key", action="store_true", help="Verify live https://<host>/<key>.txt accessibility and exit.")
    parser.add_argument("--all", action="store_true", help="Submit all URLs from dist/sitemap.xml.")
    parser.add_argument("--since-commit", type=str, default="", help="Submit only URLs changed since this git commit SHA.")
    parser.add_argument("--urls", nargs="+", default=[], help="Submit an explicit list of absolute URLs.")
    parser.add_argument("--wait-live", type=int, default=0, help="Poll live key file for up to N seconds before submitting.")
    parser.add_argument("--dry-run", action="store_true", help="Print JSON payload without sending HTTP POST.")
    args = parser.parse_args()

    if args.generate_key:
        generate_key()
        return

    cfg = load_config()
    if not cfg["domain"] or not cfg["host"]:
        raise SystemExit("ERROR: site.domain is missing in data/states.json.")

    if cfg["host"].lower() in PLACEHOLDER_HOSTS and not args.dry_run:
        print(
            f"SKIPPED: site.domain is still placeholder '{cfg['domain']}'. "
            "Set your live Cloudflare Pages or custom domain in data/states.json to enable live IndexNow pings."
        )
        return

    validate_key(cfg["key"])

    if args.check_key:
        ok, msg = check_key_live(cfg["key_location"], cfg["key"])
        print(msg)
        sys.exit(0 if ok else 1)

    if args.urls:
        urls = args.urls
    elif args.all:
        urls = read_sitemap_urls()
    elif args.since_commit:
        urls = detect_changed_urls(args.since_commit, cfg["domain"])
    else:
        urls = read_sitemap_urls()

    # Validate host ownership of every URL (prevents HTTP 422)
    valid_urls = [u for u in urls if urllib.parse.urlparse(u).netloc == cfg["host"]]
    if len(valid_urls) != len(urls):
        skipped = len(urls) - len(valid_urls)
        print(f"Warning: Filtered out {skipped} URL(s) not matching host '{cfg['host']}'.")

    if not valid_urls:
        print("No changed URLs to submit. Exiting cleanly.")
        return

    if args.wait_live > 0 and not args.dry_run:
        if not wait_for_live_key(cfg["key_location"], cfg["key"], args.wait_live):
            raise SystemExit(
                f"ERROR: Key file {cfg['key_location']} did not become live within {args.wait_live}s. "
                "Aborting submission to prevent HTTP 403."
            )

    # IndexNow allows up to 10,000 URLs per POST batch
    batch_size = 10000
    for i in range(0, len(valid_urls), batch_size):
        batch = valid_urls[i : i + batch_size]
        print(f"Submitting {len(batch)} URL(s) to {cfg['endpoint']} for host {cfg['host']}...")
        status = submit_batch(
            endpoint=cfg["endpoint"],
            host=cfg["host"],
            key=cfg["key"],
            key_location=cfg["key_location"],
            urls=batch,
            dry_run=args.dry_run,
        )
        if status not in (200, 202):
            sys.exit(1)


if __name__ == "__main__":
    main()
