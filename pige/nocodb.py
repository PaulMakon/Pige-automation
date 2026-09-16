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
        # "Plateformes" (sans le "(s)") est l'ancien nom de colonne — le vrai
        # titre NocoDB est "Plateforme(s)" (vérifié en direct le 16/09/2026,
        # même bug trouvé et corrigé dans prefect-automation/wehbook-relay).
        # Avec l'ancien nom, ce filtre ne matchait jamais rien : select_pige_tasks
        # renvoyait toujours une liste vide, quelle que soit la vraie donnée.
        plats = str(t.get("Plateforme(s)") or t.get("Plateformes") or "").lower()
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


def add_cinema_siblings(tasks: list[dict], headers: dict) -> list[dict]:
    """Complète les paires Cinéma : pour chaque tâche `_Actu`/`_Date` sélectionnée,
    ajoute sa jumelle (même campagne + même titre de base + variante opposée) si
    elle manque, **quel que soit son statut** — sinon la slide Cinéma serait
    incomplète quand les deux variantes ont des cycles de vie décalés (ex. Actu
    déjà en `BILAN FAIT` alors que Date est encore `EN COURS`)."""
    from . import meta

    selected_ids = {t.get("Id") for t in tasks}
    # Indexe les variantes Cinéma déjà présentes : (campagne, titre_base) → {variantes}
    present: dict = {}
    for t in tasks:
        name = t.get("Nom adset") or ""
        var = meta.variant_from_adset_name(name)
        if not var:
            continue
        key = (t.get("ADVERTISING_CAMPAIGNS_id"), meta.base_title_from_adset_name(name))
        present.setdefault(key, set()).add(var)

    extras = []
    for (cid, base), variants in present.items():
        missing = {"actu", "date"} - variants
        if not missing or cid is None:
            continue  # paire déjà complète (ou pas de campagne)
        sib = _find_sibling(cid, base, missing, selected_ids, headers)
        if sib:
            extras.append(sib)
            selected_ids.add(sib.get("Id"))

    if extras:
        ids = ", ".join(str(e.get("Id")) for e in extras)
        print(f"[NocoDB] +{len(extras)} jumelle(s) Cinéma ajoutée(s) hors statut éligible : {ids}")
    return tasks + extras


def _find_sibling(campaign_id, base_title: str, wanted_variants: set,
                  exclude_ids: set, headers: dict) -> dict | None:
    """Cherche dans la campagne une tâche SOCIAL DISPLAY (tout statut) dont la
    variante ∈ wanted_variants et le titre de base == base_title."""
    from . import meta

    data = requests.get(_url(config.TABLE_TASKS), headers=headers, params={
        "where": f"(ADVERTISING_CAMPAIGNS_id,eq,{campaign_id})", "limit": 200,
    }).json()
    for t in data.get("list", []):
        if t.get("Id") in exclude_ids:
            continue
        if str(t.get("Type de Tâche") or "").strip().upper() != config.TASK_TYPE_PIGE:
            continue
        name = t.get("Nom adset") or ""
        if (meta.variant_from_adset_name(name) in wanted_variants
                and meta.base_title_from_adset_name(name) == base_title):
            return t
    return None


# ── Écriture (anti-doublon + traces) ─────────────────────────────────────────
def record_pige(task_id, slides_url: str, headers: dict) -> None:
    """Écrit l'URL Slides dans `📸 Pige` (anti-doublon, par tâche)."""
    r = requests.patch(
        f"{_url(config.TABLE_TASKS)}/{task_id}",
        headers=headers,
        json={config.PIGE_FIELD: slides_url},
    )
    r.raise_for_status()
    print(f"[NocoDB] tâche {task_id} → {config.PIGE_FIELD} = {slides_url}")


def _mention(user: dict) -> str | None:
    """Jeton de mention NocoDB `@(userId|email|displayName)` pour un user du
    champ `Sales Person` (uidt=User). Renvoie None si on n'a pas d'id+email."""
    uid, email = user.get("id"), user.get("email")
    if not uid or not email:
        return None
    return f"@({uid}|{email}|{user.get('display_name') or ''})"


def notify_sales(tasks: list[dict], slides_url: str, campagne_nom: str, headers: dict) -> None:
    """Poste UN commentaire NocoDB (une seule fois par campagne) mentionnant
    le(s) commercial·e·s (`Sales Person`) des tâches, pour les prévenir que la
    pige est dispo. Un échec ne doit PAS faire échouer le flow (best-effort).

    Le commentaire est attaché à la 1ère tâche de la campagne ; la mention
    `@(id|email|nom)` déclenche la notification NocoDB du commercial (à condition
    qu'il soit collaborateur de la base, ce qui est le cas s'il figure dans un
    champ User)."""
    # Dédoublonne les commerciaux sur l'ensemble des tâches de la campagne.
    seen, users = set(), []
    for t in tasks:
        for u in (t.get("Sales Person") or []):
            if u.get("id") and u["id"] not in seen:
                seen.add(u["id"])
                users.append(u)
    if not users:
        print(f"[NocoDB] aucune Sales Person sur la campagne « {campagne_nom} » → pas de notif.")
        return

    mentions = " ".join(m for m in (_mention(u) for u in users) if m)
    comment = (f"{mentions} 📸 La pige de « {campagne_nom} » est disponible, "
               f"à vérifier : {slides_url}")
    row_id = str(tasks[0].get("Id"))
    try:
        r = requests.post(
            f"{config.NOCODB_BASE_URL}/api/v2/meta/comments",
            headers=headers,
            json={"fk_model_id": config.TABLE_TASKS, "row_id": row_id, "comment": comment},
        )
        if r.status_code >= 300:
            print(f"[NocoDB] échec commentaire (tâche {row_id}, {r.status_code}): {r.text[:200]}")
        else:
            print(f"[NocoDB] commentaire posté sur tâche {row_id} (tag : "
                  f"{', '.join(u['email'] for u in users)})")
    except Exception as e:
        print(f"[NocoDB] échec commentaire (tâche {row_id}): {e}")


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
