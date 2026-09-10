# ─────────────────────────────────────────────────────────────────────────────
# SCREENSHOT — capture du preview Meta avec Playwright (Chromium headless)
# Durci par rapport au PoC : bandeau cookies traité, attente sur contenu réel.
# ─────────────────────────────────────────────────────────────────────────────
from pathlib import Path

# Story ~9:16. On capture la fenêtre (pas full_page) pour un cadrage net.
VIEWPORT = {"width": 440, "height": 920}
DEVICE_SCALE = 2

# Libellés du bandeau cookies Meta (FR + EN) — on clique pour le faire disparaître.
COOKIE_BUTTONS = [
    "Refuser les cookies optionnels",
    "Decline optional cookies",
    "Only allow essential cookies",
    "Autoriser tous les cookies",
    "Allow all cookies",
]


# Temps de lecture vidéo (pas de temps d'attente réel) à dépasser avant de
# capturer : les créas vidéo Meta enchaînent souvent plusieurs fondus (logo/
# bandeau → titre → 1re scène) dans les ~1,5 premières secondes ; capturer sur
# un délai fixe depuis le chargement de page est piégeux car le délai entre le
# chargement de la page et le DÉMARRAGE de la vidéo varie selon la latence
# réseau (capture propre en local, capture en plein fondu enchaîné sur Cloud
# Run où le démarrage est plus lent → visuel "fantôme"/double exposition,
# diagnostiqué le 10/09/2026 sur la campagne Histoiredelanuit). On attend donc
# que `currentTime` de la vidéo dépasse ce seuil, pas un délai depuis le load.
VIDEO_SAFE_CURRENT_TIME_S = 2.0
VIDEO_WAIT_MAX_S = 6.0


def _dismiss_cookie_banner(page, timeout_s: float = 8.0) -> bool:
    """Ferme le bandeau cookies Meta. Le bandeau apparaît parfois APRÈS le
    chargement → on poll jusqu'à timeout_s, et on s'arrête dès qu'on a cliqué."""
    import time
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        for label in COOKIE_BUTTONS:
            try:
                btn = page.get_by_role("button", name=label)
                if btn.count() > 0:
                    btn.first.click(timeout=2_000)
                    page.wait_for_timeout(800)
                    return True
            except Exception:
                continue
        page.wait_for_timeout(500)
    return False


def _wait_past_video_intro(page, threshold_s: float = VIDEO_SAFE_CURRENT_TIME_S,
                            max_wait_s: float = VIDEO_WAIT_MAX_S) -> None:
    """S'il y a une vidéo, attend que sa lecture dépasse `threshold_s` (donc
    passé les fondus d'ouverture) avant de rendre la main, plafonné à
    max_wait_s (créa image sans <video>, ou vidéo qui ne démarre pas → repli
    sur ce plafond, comme l'ancien délai fixe)."""
    import time
    has_video = page.evaluate("() => document.querySelector('video') !== null")
    if not has_video:
        page.wait_for_timeout(int(max_wait_s * 1000 / 2.4))  # repli image : ~2.5s comme avant
        return
    deadline = time.time() + max_wait_s
    while time.time() < deadline:
        current_time = page.evaluate("() => document.querySelector('video').currentTime")
        if current_time >= threshold_s:
            return
        page.wait_for_timeout(200)


def capture_preview(iframe_url: str, out_path: str) -> str:
    """Ouvre l'URL d'iframe Meta et écrit un PNG. Retourne le chemin."""
    from playwright.sync_api import sync_playwright

    Path(out_path).parent.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        # channel="chrome" : Google Chrome (codecs H.264/AAC propriétaires),
        # PAS le Chromium de Playwright qui ne décode pas le H.264 → les créas
        # vidéo Meta (mp4) afficheraient l'écran d'erreur Meta et seraient
        # blanches dans le deck (diagnostiqué en prod le 23/06/2026). Chrome est
        # installé dans l'image via le Dockerfile (`playwright install chrome`).
        # autoplay-policy : sans ça, le navigateur headless bloque le lancement
        # auto des vidéos (même muettes) → là encore écran d'erreur Meta.
        browser = p.chromium.launch(headless=True, channel="chrome", args=[
            "--no-sandbox", "--autoplay-policy=no-user-gesture-required",
        ])
        context = browser.new_context(
            viewport=VIEWPORT,
            device_scale_factor=DEVICE_SCALE,
            locale="fr-FR",
        )
        page = context.new_page()
        # networkidle : on laisse la page (et le bandeau cookies) se charger.
        page.goto(iframe_url, wait_until="networkidle", timeout=45_000)
        _dismiss_cookie_banner(page)
        _wait_past_video_intro(page)   # laisse la story (image/vidéo) se peindre, passé les fondus d'ouverture
        # filet : si un bandeau réapparaît, on le referme avant la capture
        _dismiss_cookie_banner(page, timeout_s=1.5)
        page.screenshot(path=out_path, full_page=True)
        context.close()
        browser.close()
    _trim_borders(out_path)   # rogne les marges blanches (page iframe plus haute que la story)
    return out_path


def _trim_borders(path: str) -> None:
    """Rogne les marges blanches autour de la story (la page d'aperçu Meta est
    souvent plus haute que le visuel → blanc en bas). On garde la bounding box
    du contenu non-blanc ; les blancs INTÉRIEURS de la story sont préservés."""
    try:
        from PIL import Image, ImageChops
    except ImportError:
        return
    try:
        im = Image.open(path).convert("RGB")
        bg = Image.new("RGB", im.size, (255, 255, 255))
        diff = ImageChops.difference(im, bg).convert("L").point(lambda v: 255 if v > 10 else 0)
        bbox = diff.getbbox()
        if bbox and bbox != (0, 0, im.width, im.height):
            im.crop(bbox).save(path)
    except Exception:
        pass   # en cas de souci, on garde la capture telle quelle


def capture_preview_bytes(iframe_url: str, out_path: str) -> bytes:
    """Comme capture_preview mais renvoie aussi les octets PNG (pour GCS)."""
    capture_preview(iframe_url, out_path)
    return Path(out_path).read_bytes()
