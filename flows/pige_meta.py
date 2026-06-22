# ─────────────────────────────────────────────────────────────────────────────
# FLOW — Pige Meta : sélection NocoDB → previews Meta → screenshots Playwright
#                    → Google Slides (1 deck/campagne) → lien écrit dans NocoDB.
# ─────────────────────────────────────────────────────────────────────────────
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from prefect import flow, task, get_run_logger

from pige import config, nocodb, meta, screenshot, gcs
from pige.planner import RenderedCrea, TaskRender, plan_campaign


# ── Résolution de l'adset Meta d'une tâche ───────────────────────────────────
def _resolve_adset(task: dict, campaign: dict, token: str) -> tuple[str, str] | None:
    """Renvoie (adset_id, adset_name) ou None si introuvable.
    ID d'abord (`Meta_adgroup_id`), sinon recherche par nom."""
    logger = get_run_logger()
    adset_id = task.get("Meta_adgroup_id")
    if adset_id:
        name = task.get("Nom adset") or meta.get_adset_name(adset_id, token) or ""
        return str(adset_id), name

    # Repli : retrouver la campagne Meta puis l'adset par nom
    nom_adset = (task.get("Nom adset") or "").strip()
    if not nom_adset:
        logger.warning(f"Tâche {task.get('Id')} : ni Meta_adgroup_id ni Nom adset → skip.")
        return None
    identite = (task.get("Identité") or "KONBINI").strip()
    meta_campaign_id = str(campaign.get("Meta_campaign_ID") or "").strip()
    if not meta_campaign_id.isdigit():
        nom_campagne = (campaign.get("Nom campagne") or "").strip()
        meta_campaign_id = meta.find_campaign_by_name(nom_campagne, identite, token) if nom_campagne else None
    if not meta_campaign_id:
        logger.warning(f"Campagne {campaign.get('Id')} introuvable sur Meta → skip tâche {task.get('Id')}.")
        return None
    for a in meta.list_adsets_for_campaign(meta_campaign_id, token):
        if str(a.get("name", "")).strip() == nom_adset:
            return str(a["id"]), a["name"]
    logger.warning(f"Adset '{nom_adset}' introuvable dans la campagne Meta {meta_campaign_id}.")
    return None


def _relay_token() -> str | None:
    """Jeton du relais vidéo (cf. local-relay/relay.py) — None si le secret
    n'existe pas (déploiement sans relais configuré, ex : avant ce projet)."""
    from prefect.blocks.system import Secret
    try:
        return Secret.load(config.SECRET_RELAY_TOKEN).get()
    except Exception:
        return None


# ── Rendu d'une tâche (adset) : previews → screenshots → GCS ─────────────────
def _render_task(task: dict, campaign: dict, token: str, workdir: str, headers: dict,
                  relay_token: str | None) -> TaskRender | None:
    logger = get_run_logger()
    resolved = _resolve_adset(task, campaign, token)
    if not resolved:
        return None
    adset_id, adset_name = resolved

    platforms = meta.platforms_from_adset_name(adset_name, str(task.get("Plateformes") or ""))
    if not platforms:
        logger.warning(f"Tâche {task.get('Id')} : aucune plateforme Meta → skip.")
        return None
    variant = meta.variant_from_adset_name(adset_name)
    base_title = meta.base_title_from_adset_name(adset_name)
    fmt = (str(task.get("Format") or "").strip() or "Cover")

    ads = meta.list_ads_for_adset(adset_id, token)
    if not ads:
        logger.warning(f"Adset {adset_id} (tâche {task.get('Id')}) : 0 ad sur Meta → rien à capturer.")
        return None
    ads = ads[:config.MAX_CREAS]

    # Vignette vidéo : récupérée UNE fois par ad (indépendante de la plateforme),
    # contourne le blocage du CDN vidéo Meta sur les IP Cloud Run (cf. meta.py).
    video_thumbs: dict[str, bytes | None] = {}
    for ad in ads:
        video_id, thumb = meta.get_video_thumbnail(ad["id"], token)
        if video_id:
            video_thumbs[ad["id"]] = thumb
            if thumb is None:
                logger.warning(f"Ad {ad['id']} (vidéo {video_id}) : pas de vignette dispo → skip.")

    tr = TaskRender(task_id=task.get("Id"), format_label=fmt, variant=variant, base_title=base_title)
    preview_links: list[str] = []
    for platform in platforms:
        ad_format = config.AD_FORMAT[platform]
        rendered = []
        for ad in ads:
            ad_id = ad["id"]
            if ad_id in video_thumbs:
                data = content_type = None
                if relay_token:
                    try:
                        iframe = meta.get_preview_iframe_url(ad_id, ad_format, token)
                        png = os.path.join(workdir, f"{adset_id}_{platform}_{ad_id}_live.png")
                        data = screenshot.capture_preview_via_relay_bytes(
                            iframe, png, config.RELAY_URL, relay_token, config.RELAY_PROXY)
                        content_type = "image/png"
                        logger.info(f"  aperçu live (relais) OK pour ad {ad_id}")
                    except Exception as e:
                        logger.warning(f"  aperçu live indisponible pour ad {ad_id} ({e}) → vignette statique.")
                if data is None:
                    if video_thumbs[ad_id] is None:
                        continue
                    data, content_type = video_thumbs[ad_id], "image/jpeg"
            else:
                iframe = meta.get_preview_iframe_url(ad_id, ad_format, token)  # éphémère
                png = os.path.join(workdir, f"{adset_id}_{platform}_{ad_id}.png")
                data, content_type = screenshot.capture_preview_bytes(iframe, png), "image/png"
            url = gcs.upload_png(data, f"{adset_id}_{platform}_{ad_id}", content_type=content_type)
            # preview_shareable_link déjà récupéré avec la liste des ads (1 appel en moins)
            shareable = ad.get("preview_shareable_link")
            if shareable:
                preview_links.append(shareable)
            rendered.append(RenderedCrea(ad_id=ad_id, ad_name=ad.get("name", ""),
                                         image_url=url, shareable_link=shareable))
            logger.info(f"  capturé ad {ad_id} [{platform}] → {url}")
        tr.by_platform[platform] = rendered

    nocodb.record_previews(task.get("Id"), preview_links, headers)
    return tr


@task(log_prints=True)
def task_select() -> list[dict]:
    headers = nocodb.get_headers()
    tasks = nocodb.select_pige_tasks(headers)
    print(f"{len(tasks)} tâche(s) SOCIAL DISPLAY à piger.")
    return tasks


@task(retries=2, retry_delay_seconds=[180, 600], log_prints=True)
def task_process_campaign(campaign_id, tasks: list[dict]) -> str | None:
    logger = get_run_logger()
    headers = nocodb.get_headers()
    token = meta.get_token()
    relay_token = _relay_token()
    campaign = nocodb.get_campaign(campaign_id, headers)

    cover_nom = meta.clean_campaign_title(
        campaign.get("Campagne") or campaign.get("Nom campagne") or f"Campagne {campaign_id}")

    with tempfile.TemporaryDirectory() as workdir:
        renders = []
        annee = None
        for t in tasks:
            tr = _render_task(t, campaign, token, workdir, headers, relay_token)
            if tr:
                renders.append(tr)
                annee = annee or meta.year_from_adset_name(t.get("Nom adset") or "")
        if not renders:
            logger.warning(f"Campagne {campaign_id} : aucune slide à générer.")
            return None

        specs = plan_campaign(renders)
        if not specs:
            logger.warning(f"Campagne {campaign_id} : plan vide.")
            return None

        from datetime import datetime
        annee = annee or str(datetime.now().year)
        deck_name = f"Konbini x {cover_nom} - {annee} - Sociale Display - Captures"

        from pige import slides
        url = slides.build_deck(deck_name, cover_nom, annee, specs)
        logger.info(f"✅ Deck campagne {campaign_id} : {url}")

        # Anti-doublon : marque chaque tâche comme pigée (cf. pige/nocodb.py)
        for t in tasks:
            nocodb.record_pige(t.get("Id"), url, headers)
        return url


@flow(name="pige-meta", log_prints=True)
def pige_meta(only_campaign: int = 0, limit: int = 0):
    """Pige les campagnes Social Display.

    only_campaign : ne traiter qu'une campagne (ID NocoDB) — utile en test.
    limit         : nb max de campagnes (0 = toutes).
    """
    logger = get_run_logger()
    from pige import tailscale_relay
    tailscale_relay.ensure_connected(os.environ.get("TAILSCALE_AUTHKEY"))

    tasks = task_select()
    groups = nocodb.group_by_campaign(tasks)

    if only_campaign:
        groups = {only_campaign: groups.get(only_campaign, [])}
    items = list(groups.items())
    if limit:
        items = items[:limit]
    logger.info(f"{len(items)} campagne(s) à traiter.")

    results = {}
    for campaign_id, camp_tasks in items:
        if not camp_tasks:
            logger.warning(f"Campagne {campaign_id} : aucune tâche éligible.")
            continue
        try:
            results[campaign_id] = task_process_campaign(campaign_id, camp_tasks)
        except Exception as e:
            logger.error(f"Campagne {campaign_id} en erreur : {e}")
            results[campaign_id] = None
    return results


# ── Déploiement / run local ──────────────────────────────────────────────────
if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--only-campaign", type=int, default=0)
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--deploy", action="store_true")
    args = ap.parse_args()
    if args.deploy:
        # Image dédiée (Playwright/Chromium) construite via Cloud Build — cf DEPLOY.md.
        # On la passe en job_variables.image : surcharge UNIQUEMENT ce déploiement,
        # les autres flows gardent l'image de base du work pool.
        image = os.environ.get(
            "PIGE_IMAGE",
            "europe-west1-docker.pkg.dev/kbn-data-hub/prefect-oss-cloud-run/pige-meta:latest",
        )
        pige_meta.deploy(
            name="pige-meta",
            work_pool_name="Cloud Run Job",
            image=image, build=False, push=False,   # image déjà buildée/pushée par Cloud Build
            job_variables={"image": image},
            tags=["meta", "pige", "social-display"],
            # cron="0 8 * * *",  # décommenter pour un scan quotidien à 8h (Europe/Paris via timezone=)
        )
    else:
        pige_meta(only_campaign=args.only_campaign, limit=args.limit)
