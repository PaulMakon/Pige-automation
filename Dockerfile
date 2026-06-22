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

# Tailscale : rejoint le tailnet au démarrage du conteneur pour relayer les
# requêtes vidéo Meta via une machine de l'équipe (cf. pige/screenshot.py —
# le CDN vidéo de Meta bloque les IP datacenter Google Cloud).
RUN curl -fsSL https://pkgs.tailscale.com/stable/ubuntu/jammy.noarmor.gpg \
      -o /usr/share/keyrings/tailscale-archive-keyring.gpg \
    && curl -fsSL https://pkgs.tailscale.com/stable/ubuntu/jammy.tailscale-keyring.list \
      -o /etc/apt/sources.list.d/tailscale.list \
    && apt-get update && apt-get install -y tailscale && rm -rf /var/lib/apt/lists/*

COPY entrypoint.sh /entrypoint.sh
RUN chmod +x /entrypoint.sh
ENTRYPOINT ["/entrypoint.sh"]
