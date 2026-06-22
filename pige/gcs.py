# ─────────────────────────────────────────────────────────────────────────────
# GCS — héberge les captures PNG → URL publique (consommée par l'API Slides,
# qui ne sait coller qu'une image accessible par URL web).
# ─────────────────────────────────────────────────────────────────────────────
from datetime import datetime, timezone

from . import config


def _client():
    """Client GCS via ADC (identité Cloud Run Job en prod, gcloud en local) —
    même approche que wehbook-relay/main.py qui écrit déjà dans ce bucket.
    NB : l'identité d'exécution doit avoir `storage.objectCreator` sur le bucket.
    Le SA Slides (analyste-bilan, projet kbn-data-hub) n'a PAS ce droit sur
    konbini-nocodb-storage → on n'utilise pas ses creds ici."""
    import google.auth
    from google.cloud import storage

    creds, project = google.auth.default()
    return storage.Client(credentials=creds, project=project)


def upload_png(data: bytes, name_hint: str) -> str:
    """Upload des octets PNG → renvoie l'URL publique stable."""
    ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S_%f")
    safe = "".join(c if c.isalnum() or c in "-_." else "_" for c in name_hint)[:80]
    blob_name = f"{config.GCS_PREFIX}/{ts}_{safe}.png"

    bucket = _client().bucket(config.GCS_BUCKET)
    blob = bucket.blob(blob_name)
    blob.upload_from_string(data, content_type="image/png")
    # Le bucket konbini-nocodb-storage sert déjà des URLs publiques directes.
    return f"https://storage.googleapis.com/{config.GCS_BUCKET}/{blob_name}"
