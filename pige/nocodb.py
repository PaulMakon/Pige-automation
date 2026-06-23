# ─────────────────────────────────────────────────────────────────────────────
# NOCODB — sélection des tâches à piger + écriture du résultat.
# `record_pige` (lien Slides, champ URL, anti-doublon) est ACTIF.
# `record_previews` reste en DRY-RUN : `Previews` est un champ Attachment,
# incompatible avec un lien fb.me (cf. commentaire dans la fonction).
# ─────────────────────────────────────────────────────────────────────────────
import requests

from . import config


def get_headers() -> dict:
    from prefect.blocks.system import Secret
    token = Secret.load(config.SECRET_NOCODB_TOKEN).get()
    return {"xc-token": token, "Content-Type": "application/json"}


def _url(table_id: str) -> str:
    return f"{config.NOCODB_BASE_URL}/api/v1/db/data/noco/{config.NOCODB_BASE_ID}/{table_id}"


# ── Sélection ────────────────────────────────────────────────────────────────
def select_pige_tasks(headers: dict) -> list[dict]:
    """Tâches à piger : Type=SOCIAL DISPLAY, Status∈STATUS_PIGE,
    Plateformes contient Instagram/Facebook, 📸 Pige vide."""
    where = "~or".join(f"(Status,eq,{s})" for s in config.STATUS_PIGE)
    where = f"({where})" if len(config.STATUS_PIGE) > 1 else f"(Status,eq,{config.STATUS_PIGE[0]})"

    rows, offset = [], 0
    while True:
        data = requests.get(_url(config.TABLE_TASKS), headers=headers, params={
            "where": where, "limit": 200, "offset": offset,
        }).json()
        page = data.get("list", [])
        rows.extend(page)
        if len(page) < 200:
            break
        offset += 200

    out = []
    for t in rows:
        if str(t.get("Type de Tâche") or "").strip().upper() != config.TASK_TYPE_PIGE:
            continue
        plats = str(t.get("Plateformes") or "").lower()
        if "instagram" not in plats and "facebook" not in plats:
            continue
        if str(t.get(config.PIGE_FIELD) or "").strip():   # déjà pigée
            continue
        out.append(t)
    return out


def get_campaign(campaign_id, headers: dict) -> dict:
    r = requests.get(f"{_url(config.TABLE_CAMPAIGNS)}/{campaign_id}", headers=headers)
    r.raise_for_status()
    return r.json()


def group_by_campaign(tasks: list[dict]) -> dict:
    """campaign_id → liste de tâches (None ignoré)."""
    groups: dict = {}
    for t in tasks:
        cid = t.get("ADVERTISING_CAMPAIGNS_id")
        if cid is None:
            continue
        groups.setdefault(cid, []).append(t)
    return groups


# ── Écriture (anti-doublon + traces) ─────────────────────────────────────────
def record_pige(task_id, slides_url: str, headers: dict) -> None:
    """Écrit l'URL Slides dans `📸 Pige` (anti-doublon, par tâche).

    >>> REMIS EN DRY-RUN (debug blocage vidéo Meta en prod) : on ne marque PAS
    >>> les tâches comme pigées tant que le pipeline n'est pas refiabilisé,
    >>> sinon l'anti-doublon les écarterait des prochains runs de test.
    >>> Réactiver (décommenter le PATCH) une fois la capture vidéo réglée.
    """
    print(f"[DRY-RUN NocoDB] tâche {task_id} → {config.PIGE_FIELD} = {slides_url}")
    # r = requests.patch(
    #     f"{_url(config.TABLE_TASKS)}/{task_id}",
    #     headers=headers,
    #     json={config.PIGE_FIELD: slides_url},
    # )
    # r.raise_for_status()

    # TODO (commercial) — une fois le lien écrit ci-dessus, notifier le commercial
    # responsable pour qu'il vérifie la pige :
    #   1. Récupérer l'email du commercial : colonne `Sales Person` (à confirmer :
    #      portée par la TÂCHE ou par la CAMPAGNE — `nocodb.get_campaign` renvoie déjà
    #      le dict campagne si c'est là-bas) via `task.get("Sales Person")` ou
    #      `campaign.get("Sales Person")`.
    #   2. Poser un commentaire NocoDB sur l'enregistrement (tâche ou campagne) pour
    #      le notifier. API NocoDB v2 : POST /api/v2/meta/audits/comments avec body
    #      {"row_id": <id>, "fk_model_id": <id table>, "comment": "<texte>"}.
    #      (vérifier la version d'API exposée par l'instance — v1 `/db/data/...`
    #      n'a pas d'endpoint comment, c'est du v2/meta).
    #   3. Le texte du commentaire doit cibler/mentionner le commercial pour qu'il
    #      reçoive une notification NocoDB — tester si NocoDB déclenche une
    #      notification simplement en citant l'email (`@email` ou `email` brut dans
    #      le texte), ou s'il faut que le commercial soit collaborateur de la base
    #      pour qu'un @mention fonctionne. Exemple de texte : f"📸 Pige générée pour
    #      {nom_campagne} — à vérifier : {slides_url} (cc {sales_person_email})".
    #   4. Gérer les erreurs sans bloquer le flow (comme pour le partage Drive) :
    #      un échec de commentaire ne doit pas faire échouer la génération du deck.


def record_previews(task_id, preview_links: list[str], headers: dict) -> None:
    """Écrit le(s) lien(s) de preview Meta dans `Previews` (par tâche).
    Ne touche PAS `Pige modèle`.

    >>> EN DRY-RUN : `Previews` est un champ Attachment dans NocoDB, pas
    >>> texte/URL — y écrire une chaîne brute renvoie 400 ERR_INVALID_ATTACHMENT_JSON.
    >>> Et même avec le bon format JSON ([{"url":..., "title":...}]), NocoDB
    >>> re-télécharge le contenu de l'URL pour l'héberger comme attachement ;
    >>> un lien fb.me pointe vers une page de redirection/aperçu interactif
    >>> Meta (pas un fichier), donc le résultat hébergé serait inutilisable.
    >>> À activer une fois le type de champ tranché côté NocoDB (cf. config.py).
    """
    value = "\n".join(l for l in preview_links if l)
    print(f"[DRY-RUN NocoDB] tâche {task_id} → {config.PREVIEWS_FIELD} = {value!r}")
    # r = requests.patch(
    #     f"{_url(config.TABLE_TASKS)}/{task_id}",
    #     headers=headers,
    #     json={config.PREVIEWS_FIELD: value},
    # )
    # r.raise_for_status()
