#!/usr/bin/env python3
"""Scan HTML files in this repo, verify all local assets exist, and update pages.json."""

import datetime
import html
import json
import re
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


def extract_meta(path: Path):
    text = path.read_text(encoding="utf-8", errors="ignore")[:8192]
    m_title = TITLE_RE.search(text)
    title = html.unescape(m_title.group(1).strip()) if m_title else path.stem
    m_desc = DESC_RE.search(text)
    desc = html.unescape(m_desc.group(1).strip()) if m_desc else ""
    return title, desc


def check_local_assets(path: Path):
    text = path.read_text(encoding="utf-8", errors="ignore")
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

        missing = check_local_assets(path)
        if missing:
            all_missing[rel] = missing

        title, desc = extract_meta(path)
        stat = path.stat()
        size_kb = max(1, round(stat.st_size / 1024))
        updated = datetime.date.fromtimestamp(stat.st_mtime).isoformat()

        prev = existing.get(rel, {})
        pages.append(
            {
                "file": rel,
                "title": prev.get("title") or title,
                "description": prev.get("description") or desc or f"原生 HTML 文档（{rel}）",
                "category": prev.get("category") or "讲义与文档",
                "tags": prev.get("tags") or ["HTML"],
                "updated": prev.get("updated") or updated,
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
