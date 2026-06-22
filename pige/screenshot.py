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


def _debug_video_state(page) -> str:
    """Diagnostic temporaire : état du <video> (toutes frames) au moment de la capture."""
    states = []
    for frame in page.frames:
        try:
            n = frame.evaluate('document.querySelectorAll("video").length')
            if n:
                info = frame.evaluate('''() => {
                    const v = document.querySelector("video");
                    return {readyState: v.readyState, networkState: v.networkState,
                            paused: v.paused, error: v.error ? v.error.code : null};
                }''')
                states.append(info)
        except Exception as e:
            states.append({"frame_error": str(e)[:100]})
    return f"video_states={states}" if states else "no_video_element"


def capture_preview(iframe_url: str, out_path: str) -> str:
    """Ouvre l'URL d'iframe Meta et écrit un PNG. Retourne le chemin."""
    from playwright.sync_api import sync_playwright

    Path(out_path).parent.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        # autoplay-policy : sans ça, Chromium headless bloque le lancement
        # auto des vidéos (même muettes) → Meta affiche son propre écran
        # d'erreur lecture ("Nous rencontrons des problèmes...") à la capture
        # au lieu du visuel — le créa apparaît alors blanc dans le deck.
        browser = p.chromium.launch(headless=True, args=[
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
        dismissed = _dismiss_cookie_banner(page)
        page.wait_for_timeout(2_500)   # laisse la story (image/vidéo) se peindre
        # filet : si un bandeau réapparaît, on le referme avant la capture
        _dismiss_cookie_banner(page, timeout_s=1.5)
        print(f"[debug screenshot] cookie_dismissed={dismissed} {_debug_video_state(page)}")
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
