# Déploiement — Pige Meta sur Prefect (Cloud Run Job)

La pige est le **seul** flow qui a besoin d'une **image Docker dédiée** (Chromium
via Playwright). On la déploie sur le work pool existant `Cloud Run Job`
(`kbn-data-hub`, `europe-west1`, SA d'exécution
`prefect-push-cloud-run@kbn-data-hub.iam.gserviceaccount.com`), en surchargeant
**uniquement** l'image de ce déploiement.

---

## 0. Prérequis (une fois)

**a) Donner l'accès GCS au SA d'exécution.** L'upload des captures se fait via
ADC = le SA du work pool. Il faut qu'il puisse écrire dans le bucket :

```bash
gcloud storage buckets add-iam-policy-binding gs://konbini-nocodb-storage \
  --member=serviceAccount:prefect-push-cloud-run@kbn-data-hub.iam.gserviceaccount.com \
  --role=roles/storage.objectAdmin
```

**b) Partager template + dossier Slides** avec `analyste-bilan@kbn-data-hub.iam.gserviceaccount.com`
(déjà fait : template + dossier en Éditeur).

**c) Secret blocks** (déjà présents) : `meta-access-token`, `nocodb-api-token`,
`analyste-bilan-service-account-str`.

---

## 1. Construire et pousser l'image (Cloud Build)

Pas besoin de Docker en local — on utilise Cloud Build. Depuis `pige-automatisation/` :

```bash
IMAGE=europe-west1-docker.pkg.dev/kbn-data-hub/prefect-oss-cloud-run/pige-meta:latest
gcloud builds submit --tag "$IMAGE" .
```

(Le `Dockerfile` part de l'image officielle Playwright `v1.49.1`, installe
`requirements.txt` et bake le code dans `/opt/pige`.)

> À refaire à chaque changement de code, ou versionner avec un tag
> (`:2026-06-12`) plutôt que `:latest`.

---

## 2. Créer / mettre à jour le déploiement

Deux options équivalentes :

**Option A — en Python (turnkey) :**
```bash
export PREFECT_API_URL="https://prefect.konbinitools.com/api"
export PREFECT_API_AUTH_STRING="admin:<...>"
export PIGE_IMAGE="$IMAGE"
python flows/pige_meta.py --deploy
```

**Option B — via prefect.yaml :**
```bash
prefect deploy --name pige-meta
```

Les deux enregistrent le déploiement `pige-meta` sur le work pool `Cloud Run Job`
avec `job_variables.image = $IMAGE` (l'image Chromium n'est utilisée que pour ce flow).

---

## 3. Lancer

**Test manuel sur une campagne :**
```bash
prefect deployment run 'pige-meta/pige-meta' --param only_campaign=344
```

**Scan de toutes les campagnes éligibles :**
```bash
prefect deployment run 'pige-meta/pige-meta'
```

**Planification quotidienne** (8h Europe/Paris) : décommenter le bloc `schedules`
dans `prefect.yaml` (ou ajouter `cron="0 8 * * *"` dans `.deploy()`), puis redéployer.

---

## ⚠️ Rappels prod
- L'app Meta est en tier **`development_access`** → quota d'appels bas. Le flow
  back-off (rate limit 300/600/900s, transients 5/15/30s) et isole par campagne,
  mais demander l'**advanced access** serait plus confortable.
- `record_pige` est **actif** : chaque run écrit le lien Slides (anti-doublon,
  `📸 Pige`, champ URL) dans NocoDB. `record_previews` (`Previews`) reste en
  DRY-RUN — ce champ est de type Attachment côté NocoDB, incompatible avec un
  lien fb.me brut (cf. commentaire dans `pige/nocodb.py`).
