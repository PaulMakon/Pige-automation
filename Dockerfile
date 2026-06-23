# Image du work pool Cloud Run Job — Chromium déjà installé via l'image
# officielle Playwright (la seule brique d'infra nouvelle de la pige).
# La version DOIT correspondre à playwright dans requirements.txt (1.49.1).
#
# Le CODE n'est PAS baké ici : il est cloné par Prefect au runtime (git_clone
# dans prefect.yaml). Cette image ne contient que Chromium + les dépendances
# Python — elle n'a donc besoin d'être reconstruite que si requirements.txt
# ou ce Dockerfile change (cf .gitlab-ci.yml).
FROM mcr.microsoft.com/playwright/python:v1.49.1-jammy

WORKDIR /opt/pige

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Chromium est déjà présent dans l'image ; on s'assure juste de la cohérence.
RUN python -m playwright install chromium

# Google Chrome (channel "chrome") : contrairement au Chromium fourni par
# Playwright, il embarque les codecs propriétaires H.264/AAC — indispensable
# pour décoder les créas vidéo Meta (mp4 H.264). Sans lui, le <video> ne décode
# pas et Meta affiche son écran d'erreur → capture blanche. (Diagnostiqué en
# vrai dans cette image Cloud Run le 23/06/2026 : le CDN vidéo Meta n'était PAS
# bloqué, c'était bien un défaut de codec côté navigateur.)
RUN python -m playwright install --with-deps chrome
