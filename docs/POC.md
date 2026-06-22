# PoC — Validation de la capture des previews Meta

But : dérisquer **la brique la plus incertaine** avant d'écrire le flow complet —
« Playwright arrive-t-il à ouvrir un preview Meta et à le capturer fidèlement ? ».

Si cette boucle marche, tout le reste (Slides, NocoDB, Prefect) est de la plomberie déjà maîtrisée.

---

## Deux tests

### Test 1 — Le mécanisme (sans Meta)
`poc/screenshot_url.py` — prouve que Playwright/Chromium fonctionne dans l'environnement :
ouvre une URL publique quelconque et en produit une capture PNG.

```bash
python poc/screenshot_url.py "https://example.com" out/example.png
```

✅ Si le PNG sort → le moteur de capture headless tourne ici.

### Test 2 — Le vrai PoC (Meta de bout en bout)
`poc/meta_preview_poc.py` — la boucle réelle :
1. récupère le **token Meta** (Secret block Prefect `meta-access-token`, ou variable d'env `META_ACCESS_TOKEN`) ;
2. à partir d'un `--ad-id`, `--creative-id` ou `--adset-id`, appelle l'API `/previews` ;
3. extrait l'URL de l'iframe et la dé-échappe (`&amp;` → `&`) ;
4. l'ouvre avec Playwright et capture le PNG.

```bash
# via un adset déjà diffusé (Meta_adgroup_id dans NocoDB)
python poc/meta_preview_poc.py --adset-id 1203... --platform instagram --out out/preview_ig.png

# ou directement via un ad_id / creative_id
python poc/meta_preview_poc.py --ad-id 1203... --platform facebook --out out/preview_fb.png
```

✅ Si le PNG montre la story telle qu'elle apparaît dans Meta → faisabilité confirmée.

---

## Ce que le PoC NE couvre pas (volontairement)
- L'assemblage Google Slides (étape suivante).
- Le déploiement Chromium sur Cloud Run (étape infra, une fois le rendu validé en local).
- La sélection NocoDB par date (logique métier, triviale).

---

## Installation

```bash
pip install -r poc/requirements.txt
python -m playwright install chromium
```

---

## Résultat du PoC — ✅ VALIDÉ (2026-06-04)

Boucle réelle exécutée de bout en bout, en local :

1. **NocoDB** → adset diffusé `120247837660920200` (Instagram, Status=DIFFUSÉ).
2. **Meta API** `/{adset}/ads` → 1 ad récupérée.
3. **Meta API** `/{ad}/previews?ad_format=INSTAGRAM_STORY` → URL iframe avec **jeton intégré**
   (`business.facebook.com/ads/api/preview_iframe.php?...&t=...`).
4. **Playwright** (Chromium headless) ouvre l'URL **sans aucun login** → capture PNG.

➡️ Capture finale **100 % fidèle** : header `konbini`, story « LES EXTATIQUES / Collectif XY »,
dates, CTA « En savoir plus », mention « Publicité ». Voir `out/preview_ig_clean.png`.

### Apprentissage clé (à reporter en prod)
Au premier essai, un **bandeau cookies Meta** s'affichait par-dessus la story (navigateur neuf,
sans cookies). Correctif : cliquer « Refuser les cookies optionnels » (ou équivalent) avant la
capture — voir `dismiss_cookie_banner()` dans `poc/meta_preview_poc.py`. En prod, on peut aussi
pré-injecter un cookie de consentement dans le contexte navigateur pour éviter le clic.

### Conclusion
Le risque principal (Chromium rend-il les previews Meta ?) est **levé**. Le token Meta se charge
bien depuis le Secret block Prefect `meta-access-token`. Reste de la plomberie connue : Slides,
sélection NocoDB par date, déploiement Chromium sur Cloud Run.
