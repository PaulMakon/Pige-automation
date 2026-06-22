"""Test E2E manuel (hors sélection NocoDB) : valide preview→screenshot→GCS→deck
sur l'adset live de la tâche 560.
⚠️ record_pige/record_previews sont actifs : ce script écrit le lien preview
de la tâche 560 dans NocoDB (mais n'écrit PAS le lien Slides, jamais appelé ici)."""
import sys, os, tempfile
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import requests
from prefect import flow
from pige import nocodb, meta, config, slides
from pige.planner import plan_campaign
import flows.pige_meta as F


@flow(name="pige-e2e-test", log_prints=True)
def e2e():
    H = nocodb.get_headers(); tok = meta.get_token()
    task = requests.get(
        f"{config.NOCODB_BASE_URL}/api/v1/db/data/noco/{config.NOCODB_BASE_ID}/{config.TABLE_TASKS}/560",
        headers=H).json()
    camp = nocodb.get_campaign(322, H)
    with tempfile.TemporaryDirectory() as wd:
        tr = F._render_task(task, camp, tok, wd, H, F._relay_token())
        print("TaskRender:", None if not tr else {p: len(c) for p, c in tr.by_platform.items()})
        specs = plan_campaign([tr])
        print("specs:", [("CINEMA" if s.cinema else f"{s.n_phones}tel", s.platform) for s in specs])
        nom = meta.clean_campaign_title(camp.get("Campagne") or camp.get("Nom campagne") or "XY")
        url = slides.build_deck(f"TEST PIGE — {nom} (E2E)", nom, "2026", specs)
        print("DECK URL:", url)


if __name__ == "__main__":
    e2e()
