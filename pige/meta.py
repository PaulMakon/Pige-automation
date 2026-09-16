# ─────────────────────────────────────────────────────────────────────────────
# META — lecture des ads/adsets/campagnes + génération des previews
# Le token Meta sert UNIQUEMENT à générer ; l'URL d'iframe renvoyée est
# auto-authentifiée (jeton intégré) → Playwright l'ouvre sans login.
# ─────────────────────────────────────────────────────────────────────────────
import html
import json
import re
import time

import requests

from . import config


# ── Token ────────────────────────────────────────────────────────────────────
def get_token() -> str:
    from prefect.blocks.system import Secret
    return Secret.load(config.SECRET_META_TOKEN).get()


def _params(token: str, **extra) -> dict:
    extra["access_token"] = token
    return extra


def _is_rate_limited(err: dict) -> bool:
    return (err.get("code") in config.RATELIMIT_CODES
            or err.get("error_subcode") in config.RATELIMIT_SUBCODES
            or bool(err.get("is_transient")))


def _retry_after(resp) -> int | None:
    """Temps d'attente conseillé par Meta (estimated_time_to_regain_access, en
    minutes) lu dans les headers d'usage — capé à RATELIMIT_MAX_WAIT."""
    for header in ("x-business-use-case-usage", "x-ad-account-usage", "x-app-usage"):
        raw = resp.headers.get(header)
        if not raw:
            continue
        try:
            data = json.loads(raw)
        except Exception:
            continue
        mins = 0
        for v in (data.values() if isinstance(data, dict) else []):
            for o in (v if isinstance(v, list) else [v]):
                if isinstance(o, dict):
                    mins = max(mins, int(o.get("estimated_time_to_regain_access") or 0))
        if mins:
            return min(mins * 60, config.RATELIMIT_MAX_WAIT)
    return None


def _is_transient(err: dict) -> bool:
    return err.get("code") in config.TRANSIENT_CODES


def _request(url: str, params: dict | None, step: str) -> dict:
    """GET Meta robuste. Rate limit (codes 4/17/613…) ET transients (codes 1/2)
    sont réessayés avec un backoff progressif **300 → 600 → 900 s** (pour un vrai
    rate limit, on respecte le temps annoncé par Meta dans les headers s'il est
    plus précis). Au-delà de RATELIMIT_RETRIES, on lève → la campagne repassera
    au run suivant."""
    rl_n = tr_n = 0
    for _ in range(max(config.RATELIMIT_RETRIES, config.TRANSIENT_RETRIES) + 1):
        resp = requests.get(url, params=params)
        try:
            data = resp.json()
        except Exception:
            raise RuntimeError(f"Meta [{step}] réponse non-JSON ({resp.status_code}): {resp.text[:200]}")
        err = data.get("error") if isinstance(data, dict) else None
        if not err:
            return data

        # Rate limit → backoff progressif 300/600/900 (ou temps annoncé par Meta)
        if _is_rate_limited(err) and rl_n < config.RATELIMIT_RETRIES:
            wait = _retry_after(resp) or config.RATELIMIT_BACKOFF[min(rl_n, len(config.RATELIMIT_BACKOFF) - 1)]
            print(f"[Meta] rate limit [{step}] code={err.get('code')} — attente {wait}s "
                  f"(tentative {rl_n + 1}/{config.RATELIMIT_RETRIES})")
            rl_n += 1
            time.sleep(wait)
            continue

        # Transient → backoff court
        if _is_transient(err) and tr_n < config.TRANSIENT_RETRIES:
            wait = config.TRANSIENT_BACKOFF[min(tr_n, len(config.TRANSIENT_BACKOFF) - 1)]
            print(f"[Meta] transient [{step}] code={err.get('code')} — réessai dans {wait}s "
                  f"(tentative {tr_n + 1}/{config.TRANSIENT_RETRIES})")
            tr_n += 1
            time.sleep(wait)
            continue

        raise RuntimeError(
            f"Meta [{step}] code={err.get('code')} : {err.get('message')} "
            f"(subcode={err.get('error_subcode')}, fbtrace={err.get('fbtrace_id')})")
    raise RuntimeError(f"Meta [{step}] : échec persistant après réessais.")


def _get(path: str, token: str, **params) -> dict:
    return _request(f"{config.META_GRAPH}/{path}", _params(token, **params), path)


# ── Parsing du nom d'adset (nomenclature Konbini) ────────────────────────────
# Forme : [PLAT]_YYYY.MM_Titre[_Actu|_Date][_Gracieux]&item=...&...
_VARIANT_RE = re.compile(r"_(Actu|Date)(?:_Gracieux)?$", re.IGNORECASE)


def platforms_from_adset_name(name: str, fallback_plateformes: str = "") -> list[str]:
    """Déduit les plateformes rendues depuis le préfixe [IG]/[FB]/[META].

    Repli sur le champ NocoDB `Plateforme(s)` (chaîne CSV) si pas de préfixe.
    Ne renvoie que des plateformes Meta (instagram / facebook).
    """
    head = (name or "").strip().upper()
    for prefix, plats in config.PREFIX_PLATFORMS.items():
        if head.startswith(prefix):
            return list(plats)
    # Repli : NocoDB Plateformes
    low = (fallback_plateformes or "").lower()
    plats = []
    if "instagram" in low:
        plats.append("instagram")
    if "facebook" in low:
        plats.append("facebook")
    return plats


def variant_from_adset_name(name: str) -> str | None:
    """Renvoie 'actu' / 'date' (Cinéma) ou None, depuis le titre de l'adset."""
    title = _title_segment(name)
    m = _VARIANT_RE.search(title)
    return m.group(1).lower() if m else None


def base_title_from_adset_name(name: str) -> str:
    """Titre sans suffixe _Actu/_Date/_Gracieux — sert à apparier actu↔date."""
    title = _title_segment(name)
    title = _VARIANT_RE.sub("", title)
    title = re.sub(r"_Gracieux$", "", title, flags=re.IGNORECASE)
    return title.strip()


def year_from_adset_name(name: str) -> str | None:
    m = re.search(r"_(\d{4})\.\d{2}_", name or "")
    return m.group(1) if m else None


def clean_campaign_title(raw: str) -> str:
    """Titre lisible pour la cover. Si la valeur est une nomenclature
    `[PLAT]_YYYY.MM_Titre&...`, on extrait `Titre` ; sinon on renvoie tel quel."""
    s = (raw or "").strip()
    if re.match(r"^\[[^\]]+\]_\d{4}\.\d{2}_", s):
        return _title_segment(s)
    return s


def _title_segment(name: str) -> str:
    """Extrait le segment 'Titre…' : entre `_YYYY.MM_` et le premier `&`."""
    raw = (name or "").split("&", 1)[0]
    m = re.search(r"_\d{4}\.\d{2}_(.+)$", raw)
    return (m.group(1) if m else raw).strip()


# ── Lecture des objets Meta ──────────────────────────────────────────────────
def list_ads_for_adset(adset_id: str, token: str) -> list[dict]:
    """Toutes les ads (créas) d'un adset — on garde tout (même non ACTIVE :
    une ad en pause/archivée génère quand même un preview).
    On récupère `preview_shareable_link` ICI (expansion de champ) pour éviter
    un appel Meta supplémentaire par ad."""
    ads, url = [], f"{config.META_GRAPH}/{adset_id}/ads"
    params = _params(token, fields="id,name,effective_status,preview_shareable_link", limit=50)
    while url:
        data = _request(url, params, f"ads:{adset_id}")
        ads.extend(data.get("data", []))
        url = data.get("paging", {}).get("next")
        params = None
    return ads


def get_preview_iframe_url(object_id: str, ad_format: str, token: str) -> str:
    """URL d'iframe (jeton intégré) à ouvrir avec Playwright. Éphémère."""
    data = _get(f"{object_id}/previews", token, ad_format=ad_format)
    items = data.get("data", [])
    if not items:
        raise RuntimeError(f"Aucun preview pour {object_id} ({ad_format}).")
    body = items[0].get("body", "")
    m = re.search(r'src="([^"]+)"', body)
    if not m:
        raise RuntimeError(f"Pas d'iframe src dans le preview {object_id}: {body[:200]}")
    return html.unescape(m.group(1))   # &amp; → &


def get_video_thumbnail(ad_id: str, token: str, width: int = 630, height: int = 1200) -> tuple[str | None, bytes | None]:
    """Si la créa de l'ad est une vidéo, renvoie (video_id, bytes JPEG de la
    vignette) ; sinon (None, None) (créa image → garder le flux preview+Playwright).

    Contourne le blocage du CDN vidéo Meta sur les IP datacenter (confirmé :
    `video-*.fbcdn.net` rejette les requêtes depuis Cloud Run avec ERR_ABORTED,
    alors que le serveur d'images `scontent-*.fbcdn.net` répond normalement).
    Le téléchargement direct du fichier vidéo via l'API (`source` sur l'objet
    Video) nécessite une permission Meta non accordée à ce token — la vignette
    est la solution disponible immédiatement."""
    data = _get(ad_id, token, fields=(
        f"creative.thumbnail_width({width}).thumbnail_height({height})"
        "{thumbnail_url,video_id}"
    ))
    creative = data.get("creative") or {}
    video_id = creative.get("video_id")
    if not video_id:
        return None, None
    thumb_url = creative.get("thumbnail_url")
    if not thumb_url:
        return video_id, None
    resp = requests.get(thumb_url, timeout=15)
    resp.raise_for_status()
    return video_id, resp.content


def get_preview_shareable_link(ad_id: str, token: str) -> str | None:
    """Lien partageable durable (champ stocké dans `Previews` côté NocoDB)."""
    data = _get(ad_id, token, fields="preview_shareable_link")
    return data.get("preview_shareable_link")


def get_adset_name(adset_id: str, token: str) -> str | None:
    """Nom d'un adset (sert au parsing plateforme/variante quand NocoDB ne l'a pas)."""
    return _get(adset_id, token, fields="name").get("name")


# ── Repli : retrouver campagne / adset par NOM (quand l'ID manque) ───────────
def find_campaign_by_name(name: str, identite: str, token: str) -> str | None:
    """Cherche une campagne Meta par nom exact dans l'ad account de l'identité."""
    if not name:
        return None
    account = config.AD_ACCOUNT_MAP.get((identite or "").strip(), config.DEFAULT_AD_ACCOUNT)
    url = f"{config.META_GRAPH}/{account}/campaigns"
    params = _params(token, fields="id,name", limit=200)
    target = name.strip()
    while url:
        data = _request(url, params, f"campaigns:{account}")
        for c in data.get("data", []):
            if str(c.get("name", "")).strip() == target:
                return str(c["id"])
        url = data.get("paging", {}).get("next")
        params = None
    return None


def list_adsets_for_campaign(campaign_id: str, token: str) -> list[dict]:
    adsets, url = [], f"{config.META_GRAPH}/{campaign_id}/adsets"
    params = _params(token, fields="id,name", limit=100)
    while url:
        data = _request(url, params, f"adsets:{campaign_id}")
        adsets.extend(data.get("data", []))
        url = data.get("paging", {}).get("next")
        params = None
    return adsets
