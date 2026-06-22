#!/bin/bash
# ─────────────────────────────────────────────────────────────────────────────
# Rejoint le tailnet (mode userspace-networking : pas de droit NET_ADMIN/TUN
# nécessaire, compatible Cloud Run) puis exécute la commande normale du
# conteneur (prefect flow-run execute). Si Tailscale échoue à se connecter
# (clé expirée, etc.), on continue SANS bloquer — pige/screenshot.py retombe
# sur la vignette statique si le relais est inaccessible.
#
# tailscaled expose un proxy HTTP/SOCKS5 local (--outbound-http-proxy-listen)
# que pige/meta.py utilise pour atteindre le relais sur la machine de l'équipe,
# SANS router tout le trafic du conteneur par le tailnet (NocoDB/Slides/Meta
# API continuent en direct).
# ─────────────────────────────────────────────────────────────────────────────
set -e

if [ -n "$TAILSCALE_AUTHKEY" ]; then
    tailscaled --tun=userspace-networking --state=mem: --socket=/tmp/tailscaled.sock \
        --outbound-http-proxy-listen=localhost:1055 --socks5-server=localhost:1055 \
        > /tmp/tailscaled.log 2>&1 &

    for i in $(seq 1 10); do
        [ -S /tmp/tailscaled.sock ] && break
        sleep 1
    done

    tailscale --socket=/tmp/tailscaled.sock up \
        --authkey="$TAILSCALE_AUTHKEY" \
        --hostname="pige-cloudrun-$(date +%s)" \
        --timeout=30s \
        || echo "[entrypoint] Tailscale indisponible, on continue sans (repli vignette statique)."
else
    echo "[entrypoint] TAILSCALE_AUTHKEY absent, pas de connexion au tailnet."
fi

exec "$@"
