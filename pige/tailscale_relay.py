# ─────────────────────────────────────────────────────────────────────────────
# TAILSCALE — rejoint le tailnet depuis le code Python du flow (pas via un
# ENTRYPOINT Docker : le worker Cloud Run impose son propre `command` au
# conteneur, qui écraserait n'importe quel ENTRYPOINT custom de l'image).
#
# Mode userspace-networking : pas de droit NET_ADMIN/device TUN nécessaire
# (Cloud Run ne le permettrait pas) ; tailscaled expose à la place un proxy
# HTTP/SOCKS5 local (RELAY_PROXY dans config.py) que pige/screenshot.py utilise
# pour atteindre le relais vidéo (cf. local-relay/relay.py). Best-effort : si
# ça échoue (pas de clé, binaire absent, tailnet down), on continue sans —
# screenshot.py retombe sur la vignette statique Meta.
# ─────────────────────────────────────────────────────────────────────────────
import os
import shutil
import subprocess
import time

SOCKET = "/tmp/tailscaled.sock"


def ensure_connected(authkey: str | None, timeout_s: float = 30.0) -> bool:
    """Démarre tailscaled + rejoint le tailnet. Renvoie True si connecté.
    Idempotent : si déjà up (rare, conteneurs neufs à chaque run), renvoie True direct."""
    if not authkey:
        print("[tailscale] TAILSCALE_AUTHKEY absent → pas de connexion au tailnet.")
        return False
    if not shutil.which("tailscaled"):
        print("[tailscale] binaire tailscaled introuvable dans l'image.")
        return False

    try:
        subprocess.Popen(
            ["tailscaled", "--tun=userspace-networking", "--state=mem:",
             f"--socket={SOCKET}",
             "--outbound-http-proxy-listen=localhost:1055",
             "--socks5-server=localhost:1055"],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
    except Exception as e:
        print(f"[tailscale] échec démarrage tailscaled : {e}")
        return False

    deadline = time.time() + 10
    while time.time() < deadline and not os.path.exists(SOCKET):
        time.sleep(0.5)
    if not os.path.exists(SOCKET):
        print("[tailscale] tailscaled n'a jamais créé son socket.")
        return False

    try:
        r = subprocess.run(
            ["tailscale", f"--socket={SOCKET}", "up",
             "--authkey", authkey,
             "--hostname", f"pige-cloudrun-{int(time.time())}",
             f"--timeout={int(timeout_s)}s"],
            capture_output=True, text=True, timeout=timeout_s + 10,
        )
        if r.returncode == 0:
            print("[tailscale] connecté au tailnet.")
            return True
        print(f"[tailscale] échec connexion : {r.stderr.strip()[:300]}")
        return False
    except Exception as e:
        print(f"[tailscale] échec connexion : {e}")
        return False
