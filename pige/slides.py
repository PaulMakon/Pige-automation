# ─────────────────────────────────────────────────────────────────────────────
# SLIDES — construit le deck d'une campagne à partir du template.
#
# Stratégie (fiable) : on DUPLIQUE des slides MASTER entières (1/2/3 tél, Cinéma)
# prêtes à l'emploi, puis :
#   • replaceAllText SCOPÉ par slide (pageObjectIds) — indispensable car un même
#     deck contient à la fois des slides Instagram et Facebook ;
#   • replaceImage par objectId retrouvé via l'alt text (CREA1/2/3) ;
#   • on supprime les slides master inutilisées et on réordonne.
# ─────────────────────────────────────────────────────────────────────────────
import json

from . import config
from .planner import SlideSpec

SCOPES = [
    "https://www.googleapis.com/auth/presentations",
    "https://www.googleapis.com/auth/drive",
]


def _credentials():
    from google.oauth2 import service_account
    from prefect.blocks.system import Secret
    raw = Secret.load(config.SECRET_SLIDES_SA).get()
    info = json.loads(raw) if isinstance(raw, str) else raw
    return service_account.Credentials.from_service_account_info(info, scopes=SCOPES)


def _services():
    from googleapiclient.discovery import build
    creds = _credentials()
    return (build("slides", "v1", credentials=creds),
            build("drive", "v3", credentials=creds))


# ── Découverte des slides master du template copié ───────────────────────────
def _alts_on_slide(slide: dict) -> dict[str, str]:
    """alt text → objectId pour les images de la slide (récursif sur groupes)."""
    out: dict[str, str] = {}

    def walk(elements):
        for el in elements:
            if el.get("image") and el.get("description"):
                out[el["description"]] = el["objectId"]
            if el.get("elementGroup"):
                walk(el["elementGroup"].get("children", []))
    walk(slide.get("pageElements", []))
    return out


def _slide_has_text(slide: dict, needle: str) -> bool:
    for el in slide.get("pageElements", []):
        sh = el.get("shape")
        if sh and sh.get("text"):
            txt = "".join(t.get("textRun", {}).get("content", "")
                          for t in sh["text"].get("textElements", []) if t.get("textRun"))
            if needle in txt:
                return True
    return False


def _discover_masters(slides_service, deck_id: str) -> dict:
    pres = slides_service.presentations().get(presentationId=deck_id).execute()
    slides = pres["slides"]
    masters = {"cover": slides[config.MASTER_COVER]["objectId"], "by_phones": {}, "cinema": None}
    for sl in slides[1:]:
        alts = _alts_on_slide(sl)
        crea_count = sum(1 for a in alts if a.startswith("CREA"))
        if _slide_has_text(sl, "{{ACTU}}"):
            masters["cinema"] = sl["objectId"]
        elif crea_count in (1, 2, 3):
            masters["by_phones"].setdefault(crea_count, sl["objectId"])
    return masters


# ── Construction ─────────────────────────────────────────────────────────────
def build_deck(deck_name: str, cover_nom: str, cover_annee: str,
               specs: list[SlideSpec], folder_id: str | None = None) -> str:
    """Crée le deck et renvoie son URL. Aucune écriture NocoDB ici.
    folder_id : dossier Drive de destination (défaut = config.OUTPUT_FOLDER_ID).
    Doit appartenir à un utilisateur et être partagé en édition avec le SA
    (un service account ne peut pas stocker de fichier dans son propre My Drive)."""
    slides_service, drive_service = _services()
    folder_id = folder_id or config.OUTPUT_FOLDER_ID

    # 1) Dupliquer le template dans le dossier de sortie
    body = {"name": deck_name}
    if folder_id:
        body["parents"] = [folder_id]
    new_file = drive_service.files().copy(
        fileId=config.TEMPLATE_ID, body=body, supportsAllDrives=True,
    ).execute()
    deck_id = new_file["id"]

    masters = _discover_masters(slides_service, deck_id)

    # 2) Dupliquer une slide master par spec, en la positionnant immédiatement
    #    (duplicateObject insère toujours la copie juste après le master dupliqué :
    #    dupliquer 2x le même master sans repositionner inverse leur ordre relatif
    #    et fait échouer le updateSlidesPosition global ensuite). On fixe l'ID de
    #    chaque nouvelle slide via `objectIds` pour pouvoir la déplacer dans la
    #    même requête batch, dans l'ordre du plan.
    dup_reqs = []
    new_slide_ids = []
    for i, spec in enumerate(specs):
        master_id = masters["cinema"] if spec.cinema else masters["by_phones"].get(spec.n_phones)
        if not master_id:
            raise RuntimeError(f"Master introuvable pour {spec}")
        new_id = f"pige_{deck_id[:8]}_{i}"
        new_slide_ids.append(new_id)
        dup_reqs.append({"duplicateObject": {
            "objectId": master_id, "objectIds": {master_id: new_id},
        }})
        dup_reqs.append({"updateSlidesPosition": {
            "slideObjectIds": [new_id], "insertionIndex": 1 + i,
        }})

    if dup_reqs:
        slides_service.presentations().batchUpdate(
            presentationId=deck_id, body={"requests": dup_reqs}).execute()

    # 3) Re-lire le deck pour mapper (slide générée → alt → imageObjectId)
    pres = slides_service.presentations().get(presentationId=deck_id).execute()
    alts_by_slide = {sl["objectId"]: _alts_on_slide(sl) for sl in pres["slides"]}

    # 4) Textes (scopés par slide) + images
    text_reqs = [
        _replace_text("{{NOM_CAMPAGNE}}", cover_nom, [masters["cover"]]),
        _replace_text("{{ANNEE}}", str(cover_annee), [masters["cover"]]),
    ]
    image_reqs = []
    for slide_id, spec in zip(new_slide_ids, specs):
        text_reqs.append(_replace_text("{{PLATEFORME}}", config.PLATFORM_LABEL[spec.platform], [slide_id]))
        text_reqs.append(_replace_text("{{Format}}", spec.format_label, [slide_id]))
        if spec.cinema:
            text_reqs.append(_replace_text("{{ACTU}}", "ACTU", [slide_id]))
            text_reqs.append(_replace_text("{{DATE}}", "DATE", [slide_id]))
        alts = alts_by_slide.get(slide_id, {})
        for alt, url in spec.images:
            img_id = alts.get(alt)
            if not img_id:
                raise RuntimeError(f"Image '{alt}' introuvable sur slide {slide_id}")
            image_reqs.append({"replaceImage": {
                "imageObjectId": img_id, "url": url, "imageReplaceMethod": "CENTER_CROP",
            }})

    if text_reqs:
        slides_service.presentations().batchUpdate(
            presentationId=deck_id, body={"requests": text_reqs}).execute()
    for req in image_reqs:   # une par une : une image invalide ne casse pas tout
        try:
            slides_service.presentations().batchUpdate(
                presentationId=deck_id, body={"requests": [req]}).execute()
        except Exception as e:
            print(f"⚠️ Image ignorée ({req['replaceImage']['imageObjectId']}) : {e}")

    # 5) Supprimer les slides master (les slides générées sont déjà à la bonne
    #    position depuis l'étape 2 — pas de réordonnancement à faire ici)
    del_reqs = [{"deleteObject": {"objectId": mid}}
                for mid in [*masters["by_phones"].values(), masters["cinema"]] if mid]
    if del_reqs:
        slides_service.presentations().batchUpdate(
            presentationId=deck_id, body={"requests": del_reqs}).execute()

    # 7) Partage édition pour le domaine konbini.com (les commerciaux doivent
    #    pouvoir corriger/annoter le deck, pas juste le consulter)
    try:
        drive_service.permissions().create(
            fileId=deck_id,
            body={"type": "domain", "role": "writer",
                  "domain": config.SHARE_DOMAIN, "allowFileDiscovery": False},
            sendNotificationEmail=False, supportsAllDrives=True,
        ).execute()
    except Exception as e:
        print(f"⚠️ Partage domaine échoué : {e}")

    return f"https://docs.google.com/presentation/d/{deck_id}/edit"


def _replace_text(token: str, value: str, page_ids: list[str]) -> dict:
    return {"replaceAllText": {
        "containsText": {"text": token, "matchCase": True},
        "replaceText": value,
        "pageObjectIds": page_ids,
    }}
