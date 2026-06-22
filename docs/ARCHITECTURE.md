# Architecture — Pige Meta

Conception **telle qu'implémentée** (juin 2026). Décrit la logique, les choix, et les valeurs
réelles vérifiées sur NocoDB / Meta / Google Slides.

---

## 1. Sélection (NocoDB)

Tout part de la table **`ADVERTISING_TASKS`** (`mpvnq4ix6lmlt6q`, base `poh9c3w5so7dj4i`).
Une tâche est retenue si **toutes** ces conditions sont vraies :

| Champ | Valeur attendue |
|---|---|
| `Type de Tâche` | `SOCIAL DISPLAY` (comparé en MAJUSCULES) |
| `Status` | `EN COURS DE SPONSORISATION` (provisoire — `config.STATUS_PIGE`) |
| `Plateformes` | contient `Instagram` et/ou `Facebook` (chaîne CSV ; on ignore Tik Tok/Snap/YT) |
| `📸 Pige` | vide (anti-doublon) |

Les tâches retenues sont **regroupées par campagne** (`ADVERTISING_CAMPAIGNS_id`) →
**un Google Slides par campagne**.

> Il n'existe pas de valeur `Meta (FB + IG)` : le cas « les deux » = la chaîne `Instagram,Facebook`.

---

## 2. Retrouver l'adset sur Meta

Pour chaque tâche, on veut l'**adset Meta** correspondant :

1. **`Meta_adgroup_id`** présent → on l'utilise directement.
2. Sinon **recherche par nom** : on lit `Nom campagne` (table `ADVERTISING_CAMPAIGNS`
   `muoqm3xbb9vtv0v`, = nom Meta exact), on retrouve la campagne Meta
   (`Meta_campaign_ID` ou recherche par nom dans l'ad account de l'`Identité`), puis on
   matche l'adset par `Nom adset`.
3. Introuvable → on **skip + log** (la tâche repassera quand elle aura ses IDs).

> En pratique beaucoup de tâches n'ont pas `Meta_adgroup_id`/`Nom adset` → la recherche par
> nom est un **chemin principal**, pas un simple repli.

---

## 3. Plateforme & variante (déduites du nom d'adset)

Le nom d'adset suit la nomenclature `[PLAT]_AAAA.MM_Titre[_Actu|_Date][_Gracieux]&item=...`.

- **Plateformes rendues** : préfixe `[IG]` → Instagram, `[FB]` → Facebook, `[META]` → les deux.
  Repli sur le champ NocoDB `Plateformes` si pas de préfixe.
- **Variante Cinéma** : suffixe `_Actu` / `_Date` sur le titre → la tâche est une variante
  Cinéma (sinon tâche « normale »).
- **Année** (`{{ANNEE}}`) : extraite de `_AAAA.MM_`.

Mapping plateforme → format de preview Meta :

| Plateforme | `ad_format` |
|------------|-------------------------|
| Instagram  | `INSTAGRAM_STORY`       |
| Facebook   | `FACEBOOK_STORY_MOBILE` |

---

## 4. Previews → captures (Meta + Playwright + GCS)

Les **créas = les ads de l'adset** (1 ad = 1 preview = 1 téléphone), récupérées côté Meta.

1. **Meta `/{ad_id}/previews`** (token Meta) → HTML contenant un `<iframe src="…preview_iframe.php?…&t=<jeton>">`.
   Le jeton est **dans l'URL** → la page s'affiche **sans login**. (`preview_shareable_link`
   est récupéré dans le même appel que la liste des ads → un appel en moins par ad.)
2. **Playwright** (Chromium headless) ouvre l'URL d'iframe, **ferme le bandeau cookies Meta**
   (polling sur les boutons FR/EN), attend le rendu, capture en `full_page`, puis
   **rogne les marges blanches** (la page d'aperçu est plus haute que la story).
3. **GCS** : upload du PNG → URL publique (`storage.googleapis.com/konbini-nocodb-storage/…`),
   nécessaire car Slides ne colle qu'une image accessible par URL.

> L'URL d'iframe est **éphémère** : on génère puis capture dans la foulée.

---

## 5. Construction du Slides

Template **« Piges camapagnes »** (`config.TEMPLATE_ID`), 5 slides master :
Cover · 1 téléphone · 2 téléphones · 3 téléphones · Cinéma (2 tél + bannières `{{ACTU}}`/`{{DATE}}`).
Images repérées par **alt text** (`CREA1`/`CREA2`/`CREA3`).

Algorithme (`pige/slides.py`) :
1. **Copier** le template dans le dossier de sortie (`files.copy`, `supportsAllDrives=True`).
2. **Dupliquer** une slide master par slide à produire (`duplicateObject`).
3. **Textes** : `replaceAllText` **scopé par slide** (`pageObjectIds`) — indispensable car un même
   deck mélange des slides Instagram et Facebook (`{{PLATEFORME}}` diffère). Cover : `{{NOM_CAMPAGNE}}`
   (titre nettoyé via `meta.clean_campaign_title`) et `{{ANNEE}}`. Par slide : `{{Format}}`,
   `{{PLATEFORME}}`, et `{{ACTU}}`→« ACTU » / `{{DATE}}`→« DATE » pour le Cinéma.
4. **Images** : `replaceImage` par `objectId` retrouvé via l'alt text, avec l'URL GCS.
5. **Supprimer** les slides master, **réordonner** (cover puis slides générées), **partager**
   en lecture au domaine `konbini.com`.

### Découpage des créas (tâche normale)

Max 6 créas, découpage équilibré (on évite une slide à 1 seul téléphone quand on peut équilibrer) :

| Nb créas | Slides |
|---|---|
| 1 | [1] |
| 2 | [2] |
| 3 | [3] |
| 4 | [2, 2] |
| 5 | [3, 2] |
| 6 | [3, 3] |

Le tout **× plateformes** : `[META]` produit les slides en Instagram **et** en Facebook.

### Cinéma (ACTU / DATE)

Les variantes `_Actu` et `_Date` (deux adsets) sont **appariées par titre de base**. Pour chaque
plateforme, `actu[i]` et `date[i]` vont sur **une slide Cinéma** (2 tél + bannières). Si les
nombres diffèrent, le **surplus** part sur une slide 1 téléphone.

---

## 6. Traçabilité (NocoDB) — DRY-RUN

Par tâche : `📸 Pige` ← URL Slides (sur toutes les tâches de la campagne, anti-doublon),
`Previews` ← lien preview Meta (`preview_shareable_link`). On ne touche **pas** `Pige modèle`.

> **Les écritures sont commentées** (`record_pige` / `record_previews` loggent `[DRY-RUN]`)
> tant qu'on est en recette.

---

## 7. Robustesse — gestion des erreurs Meta

Centralisée dans `meta._request()` :

- **Rate limit** (codes `4`/`17`/`32`/`613`, subcodes `2446079`…) → respecte
  `estimated_time_to_regain_access` du header `x-business-use-case-usage`, sinon backoff
  **progressif 300 → 600 → 900 s** (3 réessais), capé à 900 s.
- **Transients** (codes `1`/`2` « unknown error ») → backoff **court 5 → 15 → 30 s** (3 réessais).
- Au-delà → on lève ; le flow **isole par campagne** (une campagne en échec n'empêche pas les autres
  et repassera au run suivant).

> ⚠️ L'app Meta est en tier **`development_access`** (quotas bas) → sensible à la saturation
> (qui se manifeste souvent en code 1). Le backoff long sert exactement à ça.

---

## 8. Orchestration & infra

Flow Prefect `pige_meta` (sélection → `task_process_campaign` par campagne), work pool
**Cloud Run Job**. Seule brique d'infra nouvelle : **Chromium dans l'image Docker** (image
officielle Playwright — cf `Dockerfile` et `DEPLOY.md`). GCS via **ADC** (l'identité d'exécution
du work pool doit avoir `objectCreator` sur le bucket). Service account Google
(`analyste-bilan@kbn-data-hub…`) partagé en Éditeur sur le template **et** le dossier de sortie.

---

## 9. Extensibilité à d'autres plateformes (TikTok, Snapchat, Google Ads, GAM)

L'architecture est **modulaire et réutilisable** : seul `pige/meta.py` est spécifique à la
plateforme (« adaptateur »). `screenshot.py`, `gcs.py`, `planner.py`, `slides.py` et le flow sont
**génériques**. Ajouter une plateforme = écrire un adaptateur `pige/<platform>.py` exposant
« lister les créas → fournir une URL/un rendu capturable », plus un template Slides adapté au
format de la plateforme.

**Le facteur décisif est l'étape 1 : la plateforme expose-t-elle, via son API, un aperçu fidèle
rendu sur le web qu'on peut screenshoter ?** Vérifié sur la doc officielle de chaque plateforme
(juin 2026) :

| Plateforme | Endpoint API d'aperçu | Web-capturable ? | Verdict |
|---|---|---|---|
| **Meta (FB/IG)** | `/{ad}/previews` → iframe `preview_iframe.php` (jeton intégré) | Oui, sans login | ✅ fait |
| **Snapchat** | champ `creative_preview_link` sur la créa → `adsapi.snapchat.com/media/creative_preview?...&expires_at=…&signature=…` | Oui — URL **signée + expirante**, même principe que Meta | 🟢 faisable |
| **Google Ad Manager** | `Creative.previewUrl`, `LineItemCreativeAssociationService.getPreviewUrl()`, `vastPreviewUrl` (vidéo) | Oui — la créa display est servie à une URL | 🟢 faisable (**format bannière** ≠ story → autre template) |
| **Google Ads** | `ShareablePreviewService.GenerateShareablePreviews` → URLs partageables **expirantes** | Oui | 🟢 faisable pour **Demand Gen / Performance Max** (pas les annonces search) |
| **TikTok** | **Aucun** endpoint Marketing API d'aperçu (vérifié sur le SDK officiel). L'UI TTAM a bien des liens partageables 30 j + QR, mais **pas exposés par l'API** | UI oui, API non | 🟠 **bloqué côté API** → solutions ci-dessous |

Donc **oui, c'est extensible** — et plus largement que prévu : Snapchat, GAM et Google Ads
(Demand Gen/PMax) exposent tous une URL d'aperçu capturable, exactement comme Meta. La moitié du
travail est déjà mutualisée (capture, hébergement, assemblage Slides). Il « suffit » d'un adaptateur
`pige/<platform>.py` par plateforme + un template Slides adapté au format.

### Le cas TikTok (pas d'aperçu via API) — solutions

1. **Reconstruction maison (recommandé)** : on a déjà les assets (vidéo/image + wording + CTA)
   dans NocoDB. On génère **notre propre maquette HTML** (cadre story TikTok) qu'on screenshote
   avec Playwright — la chaîne capture/GCS/Slides est identique. Maîtrisé et automatisable ;
   moins « pixel-parfait » que l'UI TikTok, mais c'est l'approche que Google recommande lui-même
   en l'absence d'API d'aperçu.
2. **Créa brute dans un mockup statique** : incruster la vidéo/thumbnail directement dans un cadre
   de téléphone TikTok (image de fond figée + créa). Le plus simple, suffisant pour une pige visuelle.
3. **Automatiser l'UI TTAM** (dernier recours) : piloter TikTok Ads Manager avec Playwright +
   session authentifiée pour récupérer le lien partageable 30 j, puis le capturer. Fragile
   (login, anti-bot, changements d'UI).
4. **Vérifier la doc gateway du compte / support TikTok** : certains endpoints existent parfois
   hors SDK public.

### Mise en œuvre conseillée

À traiter **une plateforme à la fois**, en refactorant `meta.py` vers une petite interface commune
(`list_creas(adset)` / `get_preview_url(ad, format)`) au moment d'ajouter la 2ᵉ. Ordre de priorité
suggéré : **Snapchat** (mécanisme quasi identique à Meta) → **GAM/Google Ads** (URL d'aperçu native,
mais nouveaux formats de template) → **TikTok** (reconstruction maison).
