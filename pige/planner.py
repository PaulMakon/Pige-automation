# ─────────────────────────────────────────────────────────────────────────────
# PLANNER — logique métier PURE (testable) : à partir des créas rendues d'une
# campagne, produit la liste ordonnée des slides à générer.
#
# Règles (validées avec Paul) :
#   • non-Cinéma : N créas (max 6) → slides 1/2/3 tél, découpage équilibré
#     (1→[1] 2→[2] 3→[3] 4→[2,2] 5→[3,2] 6→[3,3]).
#   • Cinéma : on apparie actu[i]↔date[i] sur la slide Cinéma (2 tél + ACTU/DATE) ;
#     si les nombres diffèrent, le surplus part sur une slide 1 tél.
#   • Une slide par plateforme rendue ([META] → Instagram ET Facebook).
# ─────────────────────────────────────────────────────────────────────────────
from dataclasses import dataclass, field

from . import config


@dataclass
class RenderedCrea:
    ad_id: str
    ad_name: str
    image_url: str        # URL GCS publique de la capture
    shareable_link: str | None = None


@dataclass
class TaskRender:
    task_id: object
    format_label: str
    variant: str | None                 # None | "actu" | "date"
    base_title: str
    by_platform: dict[str, list[RenderedCrea]] = field(default_factory=dict)


@dataclass
class SlideSpec:
    platform: str                       # "instagram" | "facebook"
    format_label: str
    images: list[tuple[str, str]]       # [(alt, url), ...] ex [("CREA1", url1)]
    cinema: bool = False                # → slide master Cinéma + textes ACTU/DATE

    @property
    def n_phones(self) -> int:
        return len(self.images)


def split_creas(n: int) -> list[list[int]]:
    """Renvoie le découpage en groupes (par nb de créas), capé à MAX_CREAS.
    Ex : 5 → [3, 2]. Au-delà de 6, on garde les 6 premières."""
    n = min(n, config.MAX_CREAS)
    if n <= 0:
        return []
    return [[size] for size in config.CREA_SPLIT[n]]  # liste de tailles


def _phone_slides(creas: list[RenderedCrea], platform: str, fmt: str) -> list[SlideSpec]:
    """Découpe une liste de créas en slides 1/2/3 tél."""
    sizes = config.CREA_SPLIT[min(len(creas), config.MAX_CREAS)] if creas else []
    specs, idx = [], 0
    for size in sizes:
        chunk = creas[idx:idx + size]
        images = [(f"CREA{j+1}", c.image_url) for j, c in enumerate(chunk)]
        specs.append(SlideSpec(platform=platform, format_label=fmt, images=images))
        idx += size
    return specs


def plan_campaign(tasks: list[TaskRender]) -> list[SlideSpec]:
    """Construit la liste ordonnée des slides pour une campagne."""
    specs: list[SlideSpec] = []

    cinema = [t for t in tasks if t.variant in ("actu", "date")]
    normal = [t for t in tasks if t.variant not in ("actu", "date")]

    # ── Tâches normales : agréger TOUTES les créas par plateforme avant de
    #    découper en slides (sinon chaque tâche/adset produit sa propre slide
    #    au lieu de regrouper, ex : 2 créas Instagram dans 2 tâches → devrait
    #    donner 1 slide "2 tél" et pas 2 slides "1 tél"). ────────────────────
    by_platform: dict[str, list[RenderedCrea]] = {}
    fmt_by_platform: dict[str, str] = {}
    for t in normal:
        for platform, creas in t.by_platform.items():
            by_platform.setdefault(platform, []).extend(creas)
            fmt_by_platform.setdefault(platform, t.format_label)
    for platform, creas in by_platform.items():
        specs.extend(_phone_slides(creas, platform, fmt_by_platform[platform]))

    # ── Tâches Cinéma : apparier actu ↔ date par titre de base ───────────────
    #    Plusieurs tâches peuvent partager le même (base_title, variant) (ex :
    #    2 créas "date" pour le même titre, sans "actu" en face) : on les
    #    agrège toutes avant d'apparier, au lieu de n'en garder qu'une.
    bases: dict[str, dict[str, list[TaskRender]]] = {}
    for t in cinema:
        bases.setdefault(t.base_title, {}).setdefault(t.variant, []).append(t)

    def _merge_by_platform(tasks_list: list[TaskRender]) -> dict[str, list[RenderedCrea]]:
        merged: dict[str, list[RenderedCrea]] = {}
        for t in tasks_list:
            for platform, creas in t.by_platform.items():
                merged.setdefault(platform, []).extend(creas)
        return merged

    for base, pair in bases.items():
        actu_tasks, date_tasks = pair.get("actu", []), pair.get("date", [])
        actu_by_platform = _merge_by_platform(actu_tasks)
        date_by_platform = _merge_by_platform(date_tasks)
        fmt = (actu_tasks + date_tasks)[0].format_label

        platforms = set(actu_by_platform) | set(date_by_platform)
        for platform in sorted(platforms):
            a = actu_by_platform.get(platform, [])
            d = date_by_platform.get(platform, [])
            n = min(len(a), len(d))
            # Paires actu[i]/date[i] → slide Cinéma
            for i in range(n):
                specs.append(SlideSpec(
                    platform=platform, format_label=fmt, cinema=True,
                    images=[("CREA1", a[i].image_url), ("CREA2", d[i].image_url)],
                ))
            # Surplus sans contrepartie (côté le plus long) → fusionné comme des
            # créas normales (slides 1/2/3 tél), pas une slide par créa isolée.
            specs.extend(_phone_slides(a[n:] + d[n:], platform, fmt))
    return specs
