# Pige Automatisation — Meta

Automatisation de la **pige** des campagnes Konbini diffusées sur Meta (Instagram / Facebook) :
récupérer les *previews* des publicités, en faire des captures d'écran fidèles, les assembler
dans un **Google Slides par campagne**, et tracer le résultat — sans intervention manuelle.

Reproduit le geste manuel actuel (Ads Manager → aperçu pub → screenshot → Google Slides) en
réutilisant les mêmes briques que `prefect-automation/` (token Meta, NocoDB, GCS, service account
Google), mais **sans dépendance d'import** : le package `pige/` est autonome.

> **Statut : déployé en prod (Cloud Run Job) le 22 juin 2026.** Écritures NocoDB actives
> (lien Slides anti-doublon + previews Meta). Planification pilote : lundi-vendredi 15h.

**Créas vidéo — relais maison (pilote) :** le CDN vidéo Meta bloque les requêtes
depuis les IP Google Cloud. En attendant une décision d'équipe (proxy résidentiel
payant vs solution maison), le conteneur Cloud Run rejoint un réseau Tailscale et
relaie les requêtes vidéo via le poste de Paul (`local-relay/`, toujours allumé
lun-ven). Si cette machine est éteinte/déconnectée, repli automatique sur la
vignette statique Meta — jamais de plantage. Voir `local-relay/relay.py` et
`entrypoint.sh` pour le détail.

---

## En une image

```
NocoDB ADVERTISING_TASKS
   │  Type de Tâche = SOCIAL DISPLAY · Status = EN COURS DE SPONSORISATION
   │  Plateformes ⊇ {Instagram|Facebook} · 📸 Pige vide
   ▼
Regroupement par CAMPAGNE  →  1 Google Slides par campagne
   │
   └─ Pour chaque tâche (adset) de la campagne :
        ├─ Meta : adset via Meta_adgroup_id (sinon recherche par nom de campagne)
        ├─ Meta : lister les ads de l'adset (= les créas)
        ├─ Meta : 1 preview par ad × plateforme (INSTAGRAM_STORY / FACEBOOK_STORY_MOBILE)
        │         → URL d'iframe auto-authentifiée (jeton intégré)
        ├─ Playwright : ouvrir l'URL (Chromium headless), fermer le bandeau cookies,
        │              capturer, rogner les marges → PNG fidèle
        └─ GCS : héberger le PNG → URL publique
   ▼
Google Slides : dupliquer le template, remplir les placeholders, insérer les captures
                (1/2/3 téléphones, ou slide Cinéma ACTU/DATE), supprimer les masters, partager
   ▼
Écrire l'URL Slides dans 📸 Pige + le lien preview dans Previews  (DRY-RUN pour l'instant)
```

---

## Structure du dépôt

```
pige/
  config.py      constantes (IDs NocoDB/Slides, mappings, découpage, backoff erreurs)
  nocodb.py      sélection des tâches + écritures (📸 Pige / Previews) — EN DRY-RUN
  meta.py        adaptateur Meta : ads, previews, recherche par nom, parsing du nom d'adset,
                 gestion rate limit / transients
  screenshot.py  Playwright durci (cookies, attente, rognage des marges)
  gcs.py         upload PNG → URL publique (via ADC)
  planner.py     logique métier PURE : découpage en slides + appariement Cinéma (testable)
  slides.py      construction du deck (copie template, duplication, replaceAllText scopé,
                 replaceImage, suppression masters, réordonnancement, partage)
flows/pige_meta.py   orchestration Prefect (sélection → rendu → deck/campagne → trace)
scripts/e2e_test.py  test E2E manuel sur une fixture (hors sélection NocoDB)
Dockerfile · prefect.yaml · requirements.txt · DEPLOY.md   infra & déploiement
```

---

## Documentation

- [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) — conception détaillée telle qu'implémentée.
- [`docs/POC.md`](docs/POC.md) — ce que le proof-of-concept initial a validé (historique).
- [`DEPLOY.md`](DEPLOY.md) — déploiement sur le work pool Prefect `Cloud Run Job`.

---

## Lancer

```bash
pip install -r requirements.txt
python -m playwright install chromium

# Test sur une campagne précise (ID NocoDB) — n'écrit PAS dans NocoDB
python flows/pige_meta.py --only-campaign <id_campagne>

# Scan de toutes les campagnes éligibles
python flows/pige_meta.py
```

Secret blocks Prefect requis : `meta-access-token`, `nocodb-api-token`,
`analyste-bilan-service-account-str` (service account Google Slides/Drive).

---

## Reste à faire

1. **Notification commercial** : poser un commentaire NocoDB (colonne `Sales Person`)
   une fois le lien Slides écrit — plan détaillé en commentaire dans
   [`pige/nocodb.py`](pige/nocodb.py) (`record_pige`), pas encore implémenté.
2. **Planification** : décommenter le bloc `schedules` dans `prefect.yaml` (ou
   `cron=` dans `.deploy()`) pour un scan quotidien automatique.
3. **Confort Meta** : demander l'`advanced access` sur l'app (le tier `development_access`
   sature vite).
