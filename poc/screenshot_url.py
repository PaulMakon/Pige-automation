"""
PoC Test 1 — Le mécanisme de capture (sans Meta).

Prouve que Playwright/Chromium fonctionne dans cet environnement :
ouvre une URL et en produit une capture PNG.

Usage:
    python poc/screenshot_url.py "https://example.com" out/example.png
"""
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright


def screenshot(url: str, out_path: str, width: int = 440, height: int = 900) -> None:
    Path(out_path).parent.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": width, "height": height},
                                device_scale_factor=2)
        page.goto(url, wait_until="networkidle", timeout=30_000)
        page.screenshot(path=out_path, full_page=False)
        browser.close()
    print(f"OK — capture écrite : {out_path}")


if __name__ == "__main__":
    if len(sys.argv) < 3:
        print("Usage: python poc/screenshot_url.py <url> <out.png>")
        sys.exit(1)
    screenshot(sys.argv[1], sys.argv[2])
