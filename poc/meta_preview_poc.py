"""
PoC Test 2 — Capture d'un preview Meta de bout en bout.

Boucle réelle :
  1. récupère le token Meta (env META_ACCESS_TOKEN, ou Secret block Prefect 'meta-access-token')
  2. à partir d'un --ad-id / --creative-id / --adset-id, appelle l'API Meta /previews
  3. extrait l'URL de l'iframe et la dé-échappe (&amp; -> &)
  4. l'ouvre avec Playwright (Chromium headless) et capture le PNG

Usage:
    python poc/meta_preview_poc.py --adset-id 123... --platform instagram --out out/ig.png
    python poc/meta_preview_poc.py --ad-id 123...    --platform facebook  --out out/fb.png
    python poc/meta_preview_poc.py --creative-id 123 --platform instagram --out out/ig.png
"""
import argparse
import html
import os
import re
import sys
from pathlib import Path

import requests

GRAPH = "https://graph.facebook.com/v19.0"

# Plateforme NocoDB -> ad_format Meta (format story, comme le deck "Sociale Display")
AD_FORMAT = {
    "instagram": "INSTAGRAM_STORY",
    "facebook": "FACEBOOK_STORY_MOBILE",
}


def get_token() -> str:
    token = os.environ.get("META_ACCESS_TOKEN")
    if token:
        return token.strip()
    # Repli : Secret block Prefect (même source que meta_client.py en prod)
    try:
        from prefect.blocks.system import Secret
        return Secret.load("meta-access-token").get()
    except Exception as e:
        sys.exit(
            "Token Meta introuvable. Définis META_ACCESS_TOKEN, "
            f"ou configure Prefect pour le Secret block 'meta-access-token'. ({e})"
        )


def _headers(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def first_ad_id_of_adset(adset_id: str, token: str) -> str:
    r = requests.get(f"{GRAPH}/{adset_id}/ads",
                     headers=_headers(token),
                     params={"fields": "id,name,creative", "limit": 5})
    data = r.json()
    if "error" in data:
        sys.exit(f"Erreur Meta (adset/ads): {data['error']}")
    ads = data.get("data", [])
    if not ads:
        sys.exit(f"Aucune ad trouvée dans l'adset {adset_id}.")
    print(f"  {len(ads)} ad(s) dans l'adset — on prend : {ads[0].get('name') or ads[0]['id']}")
    return ads[0]["id"]


def get_preview_iframe_url(object_id: str, ad_format: str, token: str) -> str:
    """Marche sur un ad_id ou un creative_id : edge /previews."""
    r = requests.get(f"{GRAPH}/{object_id}/previews",
                     headers=_headers(token),
                     params={"ad_format": ad_format})
    data = r.json()
    if "error" in data:
        sys.exit(f"Erreur Meta (/previews): {data['error']}")
    items = data.get("data", [])
    if not items:
        sys.exit(f"Aucun preview renvoyé pour {object_id} ({ad_format}).")
    body = items[0].get("body", "")
    m = re.search(r'src="([^"]+)"', body)
    if not m:
        sys.exit(f"Pas d'iframe src dans la réponse preview: {body[:200]}")
    # Dé-échapper les &amp; -> & (sinon l'URL est invalide)
    return html.unescape(m.group(1))


# Libellés du bandeau cookies Meta (FR + EN). On clique pour le faire disparaître.
COOKIE_BUTTONS = [
    "Refuser les cookies optionnels",
    "Autoriser tous les cookies",
    "Decline optional cookies",
    "Allow all cookies",
    "Only allow essential cookies",
]


def dismiss_cookie_banner(page) -> None:
    for label in COOKIE_BUTTONS:
        try:
            btn = page.get_by_role("button", name=label)
            if btn.count() > 0:
                btn.first.click(timeout=3_000)
                page.wait_for_timeout(800)
                print(f"  bandeau cookies fermé via '{label}'")
                return
        except Exception:
            continue
    print("  (aucun bandeau cookies détecté)")


def screenshot_preview(iframe_url: str, out_path: str) -> None:
    from playwright.sync_api import sync_playwright
    Path(out_path).parent.mkdir(parents=True, exist_ok=True)
    # Format story ~ 9:16. On laisse l'iframe se rendre puis on capture.
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": 440, "height": 920},
                                device_scale_factor=2)
        page.goto(iframe_url, wait_until="networkidle", timeout=45_000)
        dismiss_cookie_banner(page)
        page.wait_for_timeout(2500)  # laisse l'image/vidéo de la story se charger
        page.screenshot(path=out_path, full_page=True)
        browser.close()
    print(f"OK — capture preview écrite : {out_path}")


def main() -> None:
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--ad-id")
    g.add_argument("--creative-id")
    g.add_argument("--adset-id")
    ap.add_argument("--platform", choices=list(AD_FORMAT), required=True)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    token = get_token()
    ad_format = AD_FORMAT[args.platform]
    print(f"Plateforme={args.platform} -> ad_format={ad_format}")

    if args.adset_id:
        object_id = first_ad_id_of_adset(args.adset_id, token)
    else:
        object_id = args.ad_id or args.creative_id

    print(f"Génération du preview pour {object_id} ...")
    iframe_url = get_preview_iframe_url(object_id, ad_format, token)
    print(f"  URL iframe (jeton intégré) : {iframe_url[:90]}...")

    print("Capture avec Playwright ...")
    screenshot_preview(iframe_url, args.out)


if __name__ == "__main__":
    main()
