#!/usr/bin/env python3
"""
PDF Scanner - Captures online publications as PDF files.

Supports:
  - Adobe InDesign online publications (indd.adobe.com)
  - WordPress/Bricks book sites (e.g. wellaeducation.de)

Usage:
    python scanner.py [URL] [output.pdf]
"""

import re
import sys
import time
from pathlib import Path
from urllib.parse import urlparse, parse_qs

from playwright.sync_api import sync_playwright
from PIL import Image


DEFAULT_URL = "https://indd.adobe.com/view/e6d72091-8619-450e-ac05-5f22431fc381"

# InDD viewer selector
CONTENT_SELECTOR = 'body[id^="publication"]'


def capture_document(url: str, output_path: str = "output.pdf"):
    screenshots = []
    tmp_dir = Path("_tmp_screenshots")
    tmp_dir.mkdir(exist_ok=True)

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(
            viewport={"width": 1440, "height": 900},
            device_scale_factor=2,
        )
        page = context.new_page()

        print(f"Loading {url} ...")
        page.goto(url, wait_until="domcontentloaded", timeout=60000)
        page.wait_for_timeout(5000)

        site_type = _detect_site_type(page)
        print(f"Detected site type: {site_type}")

        if site_type == "indd":
            page.wait_for_timeout(7000)  # Extra wait for InDD viewer to fully initialize
            total_pages = _detect_page_count_indd(page)
            print(f"Detected {total_pages} pages")
            screenshots = _capture_indd_pages(page, total_pages, tmp_dir)

        elif site_type == "wordpress_book":
            page_ids = _get_wordpress_book_pages(page, url)
            print(f"Detected {len(page_ids)} pages")
            screenshots = _capture_wordpress_pages(page, page_ids, tmp_dir, url)

        else:
            raise RuntimeError(f"Unsupported site type for URL: {url}")

        browser.close()

    if not screenshots:
        raise RuntimeError("No pages were captured.")

    print(f"Creating PDF with {len(screenshots)} pages ...")
    images = [Image.open(p).convert("RGB") for p in screenshots]
    images[0].save(output_path, save_all=True, append_images=images[1:])

    for p in screenshots:
        p.unlink()
    tmp_dir.rmdir()

    print(f"Saved to {output_path}")


def _detect_site_type(page) -> str:
    """Detect which type of publication viewer is being used."""
    # Check for InDD viewer frames
    for frame in page.frames:
        if frame.name in ("targetFrame0", "contentIFrame"):
            return "indd"

    # Check for WordPress/Bricks book site (oxgData with book_order_* keys)
    try:
        has_oxg = page.evaluate(
            "typeof window.oxgData !== 'undefined' && "
            "Object.keys(window.oxgData).some(k => k.startsWith('book_order_'))"
        )
        if has_oxg:
            return "wordpress_book"
    except Exception:
        pass

    return "unknown"


# ---------------------------------------------------------------------------
# WordPress / Bricks book support
# ---------------------------------------------------------------------------

def _get_wordpress_book_pages(page, url: str) -> list:
    """Extract ordered page IDs from the oxgData.book_order_* array."""
    oxg_data = page.evaluate("window.oxgData")
    lang = oxg_data.get("lang", "de")

    parsed = urlparse(url)
    params = parse_qs(parsed.query)
    region = params.get("country", [lang])[0]

    key = f"book_order_{lang}_{region}"
    page_ids = oxg_data.get(key, [])

    if not page_ids:
        # Fallback: use the first non-empty book_order
        for k, v in oxg_data.items():
            if k.startswith("book_order_") and v:
                page_ids = v
                print(f"Warning: '{key}' not found, falling back to '{k}'")
                break

    if not page_ids:
        raise RuntimeError("Could not find a book_order in oxgData")

    return page_ids


def _capture_wordpress_pages(page, page_ids: list, tmp_dir: Path, base_url: str) -> list:
    """Navigate through each WordPress page ID and capture a screenshot."""
    parsed = urlparse(base_url)
    base = f"{parsed.scheme}://{parsed.netloc}"
    total = len(page_ids)
    screenshots = []

    for i, page_id in enumerate(page_ids):
        page_num = i + 1
        print(f"Capturing page {page_num}/{total} ...", end=" ", flush=True)

        page.goto(f"{base}/?p={page_id}", wait_until="domcontentloaded", timeout=30000)

        try:
            page.wait_for_selector("#brx-content", timeout=10000)
        except Exception:
            print("skip (no content found)")
            continue

        # Allow images and animations to settle
        page.wait_for_timeout(1000)

        screenshot_path = tmp_dir / f"page_{page_num:03d}.png"
        page.locator("#brx-content").screenshot(path=str(screenshot_path))
        screenshots.append(screenshot_path)
        print("done")

    return screenshots


# ---------------------------------------------------------------------------
# Adobe InDesign (InDD) support
# ---------------------------------------------------------------------------

def _capture_indd_pages(page, total_pages: int, tmp_dir: Path) -> list:
    screenshots = []
    for i in range(total_pages):
        page_num = i + 1
        print(f"Capturing page {page_num}/{total_pages} ...", end=" ", flush=True)

        _wait_for_content(page)

        content = (
            page.frame_locator("#contentIFrame")
            .frame_locator("#Frame0")
            .locator(CONTENT_SELECTOR)
        )
        screenshot_path = tmp_dir / f"page_{page_num:03d}.png"
        content.screenshot(path=str(screenshot_path))
        screenshots.append(screenshot_path)
        print("done")

        if page_num < total_pages:
            page.keyboard.press("ArrowRight")
            page.wait_for_timeout(2000)

    return screenshots


def _wait_for_content(page, timeout_ms=15000):
    """Wait for the InDD page body element to exist and have dimensions in Frame0."""
    deadline = time.time() + timeout_ms / 1000
    while time.time() < deadline:
        try:
            frame = page.frame("targetFrame0")
            if frame:
                box = frame.locator(CONTENT_SELECTOR).bounding_box(timeout=1000)
                if box and box["width"] > 100 and box["height"] > 100:
                    page.wait_for_timeout(500)
                    return
        except Exception:
            pass
        page.wait_for_timeout(500)
    raise TimeoutError("Timed out waiting for InDD page content to render")


def _detect_page_count_indd(page) -> int:
    """Extract total page count from the InDD viewer's 'X of Y' indicator."""
    try:
        text = page.locator("body").inner_text(timeout=5000)
        match = re.search(r"(\d+)\s+of\s+(\d+)", text)
        if match:
            return int(match.group(2))
    except Exception:
        pass
    raise RuntimeError(
        "Could not detect page count from InDD viewer UI. "
        "The page may not have loaded correctly."
    )


if __name__ == "__main__":
    url = sys.argv[1] if len(sys.argv) > 1 else DEFAULT_URL
    output = sys.argv[2] if len(sys.argv) > 2 else "output.pdf"
    capture_document(url, output)
