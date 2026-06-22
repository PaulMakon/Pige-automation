# ─────────────────────────────────────────────────────────────────────────────
# CONFIG — Pige Meta
# Constantes validées en lecture réelle sur NocoDB / Meta / Slides (juin 2026).
# ─────────────────────────────────────────────────────────────────────────────

# ── Secret blocks Prefect ────────────────────────────────────────────────────
SECRET_META_TOKEN      = "meta-access-token"
SECRET_NOCODB_TOKEN    = "nocodb-api-token"
SECRET_SLIDES_SA       = "analyste-bilan-service-account-str"
SECRET_TAILSCALE_KEY   = "pige-tailscale-authkey"
SECRET_RELAY_TOKEN     = "pige-relay-token"

# ── Relais vidéo (contournement blocage CDN Meta sur IP datacenter) ──────────
# IP Tailscale stable de la machine relais (poste de Paul) + proxy local
# exposé par tailscaled dans le conteneur (cf. entrypoint.sh). Si le relais
# est inaccessible (machine éteinte, Tailscale down), on retombe sur la
# vignette statique Meta — cf. pige/screenshot.py et flows/pige_meta.py.
RELAY_URL   = "http://100.125.242.95:8899"
RELAY_PROXY = "http://localhost:1055"

# ── NocoDB ───────────────────────────────────────────────────────────────────
NOCODB_BASE_URL = "https://app.nocodb.com"
NOCODB_BASE_ID  = "poh9c3w5so7dj4i"
TABLE_TASKS     = "mpvnq4ix6lmlt6q"   # ADVERTISING_TASKS
TABLE_CAMPAIGNS = "muoqm3xbb9vtv0v"   # ADVERTISING_CAMPAIGNS

# Critères de sélection (au niveau TÂCHE)
TASK_TYPE_PIGE   = "SOCIAL DISPLAY"            # `Type de Tâche` (comparé en MAJUSCULES)
STATUS_PIGE      = ["EN COURS DE SPONSORISATION", "SCHEDULED"]  # `Status`
PIGE_FIELD       = "📸 Pige"                   # anti-doublon + URL Slides (par tâche)
PREVIEWS_FIELD   = "Previews"                  # lien preview Meta (par tâche)

# ── Meta ─────────────────────────────────────────────────────────────────────
META_GRAPH = "https://graph.facebook.com/v19.0"

# Rate limit : codes/subcodes Meta considérés comme "ralentis" (à réessayer)
RATELIMIT_CODES    = {4, 17, 32, 613}        # app / user-account / page / custom
RATELIMIT_SUBCODES = {2446079, 1504022, 1504039}
RATELIMIT_RETRIES  = 3                         # nb de réessais avant d'abandonner
RATELIMIT_BACKOFF  = [300, 600, 900]           # attente progressive (s) après chaque retry
RATELIMIT_MAX_WAIT = 900                        # plafond d'attente lue dans les headers

# Transients Meta (hoquets temporaires) : backoff COURT, distinct du rate limit.
TRANSIENT_CODES    = {1, 2}                     # unknown error / service temporarily unavailable
TRANSIENT_RETRIES  = 3
TRANSIENT_BACKOFF  = [5, 15, 30]               # secondes par tentative

# Plateforme (interne) → ad_format Meta pour générer le preview format story
AD_FORMAT = {
    "instagram": "INSTAGRAM_STORY",
    "facebook":  "FACEBOOK_STORY_MOBILE",
}
# Plateforme (interne) → libellé affiché dans la slide ({{PLATEFORME}})
PLATFORM_LABEL = {
    "instagram": "Instagram",
    "facebook":  "Facebook",
}
# Préfixe de nomenclature (nom d'adset) → plateformes rendues
PREFIX_PLATFORMS = {
    "[IG]":   ["instagram"],
    "[FB]":   ["facebook"],
    "[META]": ["instagram", "facebook"],
}

# Ad accounts par identité (repris de prefect-automation/utils/meta_client.py)
AD_ACCOUNT_MAP = {
    "KONBINI":              "act_902463736571847",
    "Konbini":              "act_902463736571847",
    "KONBINI BRAND IMPACT": "act_782201530078839",
    "Konbini brand":        "act_782201530078839",
}
DEFAULT_AD_ACCOUNT = "act_902463736571847"

# ── Google Slides ────────────────────────────────────────────────────────────
TEMPLATE_ID = "158r6TL-3XcZswEu2cIWqi7bNNSHLAu-CdvKR64EYrBc"   # "Piges camapagnes"
OUTPUT_FOLDER_ID = "1e118BwLvQ6Lct0HA4EwMNuPCAqLgCznC"

# Index des slides MASTER dans le template (vérifié via l'API) :
#   0 = Cover · 1 = 1 téléphone · 2 = 2 téléphones · 3 = 3 téléphones · 4 = Cinéma (2 tél, ACTU/DATE)
MASTER_COVER  = 0
MASTER_BY_PHONES = {1: 1, 2: 2, 3: 3}   # nb téléphones → index slide master
MASTER_CINEMA = 4

# Partage du deck généré
SHARE_DOMAIN = "konbini.com"

# Découpage des créas en slides (max 6), équilibré (on évite une slide à 1 seul
# téléphone quand on peut équilibrer : 4 = 2+2 et pas 3+1).
CREA_SPLIT = {
    1: [1],
    2: [2],
    3: [3],
    4: [2, 2],
    5: [3, 2],
    6: [3, 3],
}
MAX_CREAS = 6

# ── GCS ──────────────────────────────────────────────────────────────────────
GCS_BUCKET = "konbini-nocodb-storage"
GCS_PREFIX = "pige/screenshots"
