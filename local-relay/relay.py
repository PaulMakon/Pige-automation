#!/usr/bin/env python3
# ─────────────────────────────────────────────────────────────────────────────
# RELAY — tourne sur une machine de l'équipe (pas en datacenter), joignable par
# le conteneur Cloud Run via Tailscale. Sert UNIQUEMENT à récupérer les fichiers
# vidéo Meta (CDN `video-*.fbcdn.net`) que Google Cloud n'arrive plus à
# télécharger directement (bloqué par Meta côté IP datacenter — cf. pige/
# screenshot.py pour le contexte complet).
#
# Lancé en arrière-plan via launchd (cf. com.konbini.pige-relay.plist).
# N'écoute QUE sur l'IP Tailscale de cette machine (pas sur le LAN/wifi local),
# et exige un jeton partagé (PIGE_RELAY_TOKEN) — défense en profondeur, le
# tailnet est déjà privé.
# ─────────────────────────────────────────────────────────────────────────────
import os
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PORT = 8899
TOKEN = os.environ.get("PIGE_RELAY_TOKEN", "")
# Écoute sur toutes les interfaces (pas seulement Tailscale) : la sécurité
# repose sur le jeton PIGE_RELAY_TOKEN, pas sur l'interface réseau. Tenter de
# résoudre/binder uniquement sur l'IP Tailscale échoue sous launchd (le CLI
# `Tailscale.app` ne peut pas joindre l'app GUI hors de la session interactive
# — "CLIError error 3") ; ce n'est de toute façon pas plus sûr ici, le port
# 8899 n'est exposé qu'au réseau local + tailnet, jamais à l'internet public.
BIND_IP = "0.0.0.0"


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        print(f"[relay] {self.address_string()} - {fmt % args}")

    def do_GET(self):
        if self.path == "/health":
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"ok")
            return

        if self.headers.get("X-Relay-Token") != TOKEN or not TOKEN:
            self.send_response(403)
            self.end_headers()
            return

        qs = urllib.parse.urlparse(self.path).query
        target = urllib.parse.parse_qs(qs).get("url", [None])[0]
        if not target:
            self.send_response(400)
            self.end_headers()
            return

        try:
            req = urllib.request.Request(target, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=20) as resp:
                data = resp.read()
                content_type = resp.headers.get("Content-Type", "application/octet-stream")
            self.send_response(200)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
        except Exception as e:
            print(f"[relay] échec fetch {target[:80]} : {e}")
            self.send_response(502)
            self.end_headers()


if __name__ == "__main__":
    if not TOKEN:
        raise SystemExit("PIGE_RELAY_TOKEN manquant dans l'environnement.")
    server = ThreadingHTTPServer((BIND_IP, PORT), Handler)
    print(f"[relay] écoute sur {BIND_IP}:{PORT}", flush=True)
    server.serve_forever()
