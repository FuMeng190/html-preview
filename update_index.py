#!/usr/bin/env python3
"""Scan HTML files in this repo, stamp each with its latest update time, verify local assets, and update pages.json."""

import datetime
import hashlib
import html
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PAGES_JSON = ROOT / "pages.json"
TITLE_RE = re.compile(r"<title[^>]*>(.*?)</title>", re.IGNORECASE | re.DOTALL)
DESC_RE = re.compile(
    r'<meta[^>]+name=["\']description["\'][^>]+content=["\'](.*?)["\']',
    re.IGNORECASE | re.DOTALL,
)
LOCAL_REF_RE = re.compile(
    r'(?:src|href)=["\'](?!https?://|data:|#|mailto:|javascript:)([^"\'?#]+)',
    re.IGNORECASE,
)
BADGE_RE = re.compile(
    r"\s*<!-- fm-updated-badge:start -->[\s\S]*?<!-- fm-updated-badge:end -->\s*",
    re.IGNORECASE,
)
TIMESTAMP_RE = re.compile(r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}$")


def build_badge_html(updated: str) -> str:
    return (
        "\n<!-- fm-updated-badge:start -->\n"
        '<div id="fm-updated-badge" data-updated="'
        + updated
        + '" style="position:fixed;left:12px;bottom:10px;z-index:9990;pointer-events:none;'
        'font:600 11px/1.3 -apple-system,BlinkMacSystemFont,Segoe UI,PingFang SC,sans-serif;'
        'padding:4px 10px;border-radius:999px;background:rgba(15,23,42,0.78);color:#e2e8f0;'
        'border:1px solid rgba(148,163,184,0.35);backdrop-filter:blur(6px);'
        '-webkit-backdrop-filter:blur(6px);box-shadow:0 2px 8px rgba(0,0,0,0.22);opacity:0.88;">'
        "最新更新："
        + updated
        + "</div>\n"
        "<!-- fm-updated-badge:end -->\n"
    )


def strip_badge(text: str) -> str:
    return BADGE_RE.sub("\n", text)


def content_hash(text: str) -> str:
    clean = strip_badge(text).strip()
    return hashlib.sha256(clean.encode("utf-8")).hexdigest()[:16]


def stamp_badge(path: Path, text: str, updated: str) -> str:
    badge = build_badge_html(updated)
    base = strip_badge(text)
    if re.search(r"</body>", base, flags=re.IGNORECASE):
        new_text = re.sub(r"</body>", badge + "</body>", base, count=1, flags=re.IGNORECASE)
    else:
        new_text = base + badge
    if new_text != text:
        path.write_text(new_text, encoding="utf-8")
    return new_text


def git_is_dirty(rel: str) -> bool:
    try:
        res = subprocess.run(
            ["git", "status", "--porcelain", "--", rel],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=False,
        )
        return bool(res.stdout.strip())
    except OSError:
        return True


def git_last_commit_time(rel: str) -> str:
    try:
        res = subprocess.run(
            ["git", "log", "-1", "--format=%cd", "--date=format:%Y-%m-%d %H:%M", "--", rel],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=False,
        )
        ts = res.stdout.strip()
        return ts if TIMESTAMP_RE.match(ts) else ""
    except OSError:
        return ""


def extract_meta(text: str, stem: str):
    head = text[:8192]
    m_title = TITLE_RE.search(head)
    title = html.unescape(m_title.group(1).strip()) if m_title else stem
    m_desc = DESC_RE.search(head)
    desc = html.unescape(m_desc.group(1).strip()) if m_desc else ""
    return title, desc


def check_local_assets(path: Path, text: str):
    missing = []
    for ref in sorted(set(LOCAL_REF_RE.findall(text))):
        if not ref or ref.startswith("/"):
            continue
        target = (path.parent / ref).resolve()
        if not target.exists():
            missing.append(ref)
    return missing


def main():
    existing = {}
    if PAGES_JSON.exists():
        data = json.loads(PAGES_JSON.read_text(encoding="utf-8"))
        for item in data.get("pages", []):
            existing[item["file"]] = item

    pages = []
    all_missing = {}
    for path in sorted(ROOT.rglob("*.html")):
        rel = path.relative_to(ROOT).as_posix()
        if rel == "index.html" or rel.startswith("."):
            continue

        raw_text = path.read_text(encoding="utf-8", errors="ignore")
        missing = check_local_assets(path, raw_text)
        if missing:
            all_missing[rel] = missing

        chash = content_hash(raw_text)
        prev = existing.get(rel, {})
        prev_hash = prev.get("content_sha256", "")
        prev_updated = prev.get("updated", "")

        stat = path.stat()
        mtime_str = datetime.datetime.fromtimestamp(stat.st_mtime).strftime("%Y-%m-%d %H:%M")

        if prev_hash and prev_hash == chash and TIMESTAMP_RE.match(prev_updated):
            updated = prev_updated
        elif not git_is_dirty(rel):
            updated = git_last_commit_time(rel) or mtime_str
        else:
            updated = mtime_str

        stamped_text = stamp_badge(path, raw_text, updated)
        title, desc = extract_meta(stamped_text, path.stem)
        size_kb = max(1, round(path.stat().st_size / 1024))

        pages.append(
            {
                "file": rel,
                "title": title if (not prev_hash or prev_hash != chash) else (prev.get("title") or title),
                "description": prev.get("description") or desc or f"原生 HTML 文档（{rel}）",
                "category": prev.get("category") or "讲义与文档",
                "tags": prev.get("tags") or ["HTML"],
                "updated": updated,
                "content_sha256": chash,
                "size_kb": size_kb,
            }
        )

    if all_missing:
        print("ERROR: Missing local assets detected!", file=sys.stderr)
        for rel, refs in all_missing.items():
            for r in refs:
                print(f"  - {rel} -> MISSING: {r}", file=sys.stderr)
        sys.exit(1)

    pages.sort(key=lambda x: (x.get("updated", ""), x["file"]), reverse=True)
    out = {
        "generated_at": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
        "repo": "FuMeng190/html-preview",
        "pages": pages,
    }
    PAGES_JSON.write_text(json.dumps(out, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Asset check passed (0 missing). Updated {PAGES_JSON} with {len(pages)} page(s).")


if __name__ == "__main__":
    main()
