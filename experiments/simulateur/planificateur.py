"""
planificateur.py — Combine plusieurs scénarios sur UN seul trajet, en respectant des contraintes.

Les contraintes sont DÉDUITES des scénarios eux-mêmes (aucune table à maintenir à la main) :

  • Ressources partagées  : deux scénarios qui pilotent le même capteur / l'arrêt / la vitesse / la charge /
                            la fuite de carburant ne peuvent pas se chevaucher  → "séquentiel seulement".
  • Contexte de mission   : si deux scénarios imposent des valeurs différentes (cargaison réfrigérée ou non,
                            client stratégique ou non, valeur de la marchandise) ils sont incompatibles
                            sur le même trajet → "interdit", car l'issue attendue (appel ou non) changerait.
  • Besoins               : un scénario qui exige un camion "roulant" (vibrations) ne peut pas se produire
                            pendant un arrêt.
  • Fenêtre de trajet     : certains scénarios n'ont de sens qu'à un endroit du parcours (descente pour les
                            freins, route ouverte pour un arrêt non prévu) → la plage de démarrage est bornée.
  • Capacité              : tout doit tenir dans le trajet ; au plus MAX_SIMULTANES incidents en même temps.
  • Exclusions explicites : champ "exclusions" d'un scénario (noms ou familles) si besoin.

Classes de compatibilité : "simultane" (peuvent se chevaucher), "sequentiel" (l'un après l'autre),
"interdit" (jamais sur le même trajet).
"""
import math
import random
from itertools import combinations

from scenarios import SCENARIOS
from truck_sim import STEP_SEC, VNOM

MAX_SIMULTANES = 3
KM_PAR_STEP = VNOM * STEP_SEC / 3600.0          # 0.5 km par step à vitesse nominale
QUEUE_STEPS = 40                                 # temps laissé après le dernier scénario (résolution, appels différés)


class PlanImpossible(Exception):
    pass


# ───────────────────────── Propriétés déduites d'un scénario ─────────────────────────
def duree(nom):
    return sum(ph["steps"] for ph in SCENARIOS[nom]["phases"])


def lead(nom):
    """Steps « normaux » avant le début de l'anomalie."""
    n = 0
    for ph in SCENARIOS[nom]["phases"]:
        if not ph.get("normal"):
            break
        n += ph["steps"]
    return n


def ressources(nom):
    d = SCENARIOS[nom]
    r = set()
    if "load_tonnes" in d.get("setup", {}):
        r.add("charge")
    for ph in d["phases"]:
        r |= {f"capteur:{k}" for k in ph.get("rampe", {})}
        if ph.get("instable"):
            r.add(f"capteur:{ph['instable']['capteur']}")
        if ph.get("arret"):
            r |= {"arret", "immobile"}
        if ph.get("fuite_l"):
            r.add("fuite")
        if "vitesse" in ph.get("facteurs", {}):
            r.add("vitesse")
        if "load_tonnes" in ph.get("set", {}):
            r.add("charge")
    return r


def mission(nom):
    return dict(SCENARIOS[nom].get("setup", {}).get("mission", {}))


def familles_attendues(nom):
    return {a["famille"] for a in SCENARIOS[nom].get("attendu", [])}


def fenetre_steps(nom, total_km, marge=0.01):
    """Plage [debut_min, debut_max] (en steps) pour démarrer le scénario en entier dans sa fenêtre de trajet."""
    w0, w1 = SCENARIOS[nom].get("fenetre", (0.0, 0.95))
    total_steps = total_km / KM_PAR_STEP
    d = duree(nom)
    return math.ceil((w0 + marge) * total_steps), math.floor((w1 - marge) * total_steps) - d


# ───────────────────────── Compatibilité ─────────────────────────
def classer_paire(a, b):
    """→ (classe, [raisons]) avec classe ∈ simultane | sequentiel | interdit."""
    da, db = SCENARIOS[a], SCENARIOS[b]
    interdit, seq = [], []

    for k in set(mission(a)) & set(mission(b)):
        if mission(a)[k] != mission(b)[k]:
            interdit.append(f"contexte de mission incompatible : {k} = {mission(a)[k]!r} / {mission(b)[k]!r}")
    for x, y in ((da, db), (db, da)):
        nom_y = a if y is da else b
        for ex in x.get("exclusions", []):
            if ex == nom_y or ex in familles_attendues(nom_y):
                interdit.append(f"exclusion explicite : {ex}")

    ra, rb = ressources(a), ressources(b)
    for r in sorted(ra & rb):
        seq.append(f"ressource partagée : {r}")
    for x, nx, ry in ((da, a, rb), (db, b, ra)):
        if "roulant" in x.get("besoins", []) and "immobile" in ry:
            seq.append("exige un camion en mouvement pendant un arrêt")
    for nx, ry, fam in ((a, rb, familles_attendues(b)), (b, ra, familles_attendues(a))):
        if "immobile" in ressources(nx) and "livraison" in fam:       # un arrêt fait perdre du temps : il ferait dépasser le niveau de retard attendu
            interdit.append("un arrêt prolongé fausserait le niveau de retard de livraison attendu par l'autre scénario")
    if ("immobile" in ra and "vitesse" in rb) or ("immobile" in rb and "vitesse" in ra):
        seq.append("ralentissement impossible pendant un arrêt")

    fa, fb = fenetre_steps(a, 240), fenetre_steps(b, 240)
    if fa[1] < fa[0] or fb[1] < fb[0]:
        interdit.append("fenêtre de trajet trop étroite pour la durée du scénario")
    else:
        # les deux doivent démarrer dans leur fenêtre : on teste si l'une peut finir avant que l'autre ne soit fermée
        wa, wb = (fa[0], fa[1] + duree(a)), (fb[0], fb[1] + duree(b))
        if wa[1] < wb[0] - 0 and wb[1] < wa[0]:
            interdit.append("fenêtres de trajet disjointes")

    if interdit:
        return "interdit", interdit
    if seq:
        return "sequentiel", seq
    return "simultane", []


def resume_compatibilite(noms=None):
    """Compte les paires par classe et renvoie quelques exemples de chaque cause (pour le rapport)."""
    noms = noms or list(SCENARIOS)
    res = {"simultane": 0, "sequentiel": 0, "interdit": 0}
    causes = {}
    for a, b in combinations(noms, 2):
        c, raisons = classer_paire(a, b)
        res[c] += 1
        for r in raisons:
            causes.setdefault((c, r.split(" : ")[0]), []).append((a, b))
    return res, {k: {"paires": len(v), "exemple": v[0]} for k, v in sorted(causes.items())}


def matrice_compatibilite(noms):
    """DataFrame pandas de lettres S (simultané) / Q (séquentiel) / X (interdit)."""
    import pandas as pd
    sym = {"simultane": "S", "sequentiel": "Q", "interdit": "X"}
    return pd.DataFrame([[("·" if a == b else sym[classer_paire(a, b)[0]]) for b in noms] for a in noms],
                        index=noms, columns=noms)


# ───────────────────────── Planification ─────────────────────────
def _verifier(elements, total_steps):
    """Contrôle final d'un plan : fenêtres, simultanéité, capacité. → liste de violations."""
    v = []
    for e in elements:
        lo, hi = fenetre_steps(e["scenario"], total_steps * KM_PAR_STEP)
        if not (lo <= e["start_step"] <= hi):
            v.append(f"{e['scenario']} démarre au step {e['start_step']} hors de sa fenêtre [{lo}, {hi}]")
    for x, y in combinations(elements, 2):
        chevauche = x["start_step"] < y["fin_step"] and y["start_step"] < x["fin_step"]
        if chevauche:
            c, raisons = classer_paire(x["scenario"], y["scenario"])
            if c != "simultane":
                v.append(f"{x['scenario']} et {y['scenario']} se chevauchent mais sont « {c} » ({'; '.join(raisons)})")
    pts = sorted({e["start_step"] for e in elements})
    for t in pts:
        n = sum(e["start_step"] <= t < e["fin_step"] for e in elements)
        if n > MAX_SIMULTANES:
            v.append(f"{n} incidents simultanés au step {t} (max {MAX_SIMULTANES})")
    if elements and max(e["fin_step"] for e in elements) + QUEUE_STEPS > total_steps:
        v.append("le plan ne tient pas dans le trajet")
    return v


def _contexte_fusionne(noms):
    m = {}
    for n in noms:
        for k, val in mission(n).items():
            if k in m and m[k] != val:
                raise PlanImpossible(f"contexte de mission incompatible sur « {k} » ({m[k]!r} / {val!r})")
            m[k] = val
    return m


def planifier(noms, mode="auto", total_km=240.0, seed=0, ecart_steps=6, tentatives=300, melanger=False):
    """Construit un plan {"elements": [...], "mission": {...}, ...} ou lève PlanImpossible.

    mode : "sequence"       les scénarios se suivent (ordre donné, ou mélangé si melanger=True)
           "chevauchement"  tous les scénarios se chevauchent (exige que chaque paire soit « simultane »)
           "auto"           chevauchement si possible, sinon séquence
    """
    rng = random.Random(seed)
    noms = list(noms)
    for a, b in combinations(noms, 2):
        if classer_paire(a, b)[0] == "interdit":
            raise PlanImpossible(f"{a} + {b} : {'; '.join(classer_paire(a, b)[1])}")
    mission_plan = _contexte_fusionne(noms)
    total_steps = int(total_km / KM_PAR_STEP)

    peut_chevaucher = len(noms) <= MAX_SIMULTANES and all(
        classer_paire(a, b)[0] == "simultane" for a, b in combinations(noms, 2))
    if mode == "chevauchement" and not peut_chevaucher:
        raise PlanImpossible("des scénarios de la liste ne peuvent pas se chevaucher : " + "; ".join(
            f"{a}+{b} ({classer_paire(a, b)[1][0]})" for a, b in combinations(noms, 2)
            if classer_paire(a, b)[0] != "simultane")[:300])
    mode_effectif = "chevauchement" if (mode == "chevauchement" or (mode == "auto" and peut_chevaucher and len(noms) > 1)) else "sequence"

    elements = None
    for _ in range(tentatives):
        ordre = list(noms)
        if melanger or mode_effectif == "chevauchement":
            rng.shuffle(ordre)
        cand = []
        ok = True
        if mode_effectif == "sequence":
            t = 0
            for n in ordre:
                lo, hi = fenetre_steps(n, total_km)
                debut = max(t, lo) + (rng.randint(0, 6) if cand else 0)
                if debut > hi:
                    ok = False
                    break
                cand.append({"scenario": n, "start_step": debut, "fin_step": debut + duree(n)})
                t = debut + duree(n) + ecart_steps
        else:
            lo0 = max(fenetre_steps(n, total_km)[0] for n in ordre)
            hi0 = min(fenetre_steps(n, total_km)[1] for n in ordre)
            # démarrage du premier incident, puis décalages aléatoires bornés pour garantir un vrai chevauchement
            base = rng.randint(lo0, max(lo0, hi0)) if hi0 >= lo0 else None
            if base is None:                              # fenêtres décalées : on cherche un point de départ commun approximatif
                ok = False
            else:
                for i, n in enumerate(ordre):
                    lo, hi = fenetre_steps(n, total_km)
                    debut = min(max(base + (0 if i == 0 else rng.randint(0, max(1, duree(ordre[0]) // 2))), lo), hi)
                    cand.append({"scenario": n, "start_step": debut, "fin_step": debut + duree(n)})
        if ok and not _verifier(cand, total_steps):
            elements = cand
            break
    if elements is None:
        raise PlanImpossible("aucun placement valide trouvé : " + "; ".join(_verifier(cand, total_steps)[:3]) if "cand" in dir() and cand
                             else "aucun placement valide trouvé")
    for k, e in enumerate(sorted(elements, key=lambda e: e["start_step"])):
        e["instance"] = f"{e['scenario']}#{k + 1}"
        e["debut_anomalie_step"] = e["start_step"] + lead(e["scenario"])
        e["attendu"] = SCENARIOS[e["scenario"]].get("attendu", [])
        e["consequences"] = SCENARIOS[e["scenario"]].get("consequences", ["livraison"])
    elements.sort(key=lambda e: e["start_step"])
    return {"id": f"plan-{mode_effectif[:3]}-{seed}-" + "+".join(n.split('__')[0][:6] + n.split('__')[-1][:6] for n in noms)[:60],
            "mode": mode_effectif, "seed": seed, "total_km": total_km, "total_steps": total_steps,
            "mission": mission_plan, "elements": elements,
            "fin_plan_step": max(e["fin_step"] for e in elements) + QUEUE_STEPS if elements else 0}


def plan_vide(total_km=240.0, seed=0, identifiant=None):
    """Trajet normal (sans aucun incident) : sert à mesurer les fausses alertes."""
    return {"id": identifiant or f"normal-{seed}", "mode": "normal", "seed": seed, "total_km": total_km,
            "total_steps": int(total_km / KM_PAR_STEP), "mission": {}, "elements": [], "fin_plan_step": 150}


def generer_plans(n=30, taille=(2, 3), seed=0, noms=None, total_km=240.0, modes=("chevauchement", "sequence")):
    """Tire n plans valides au hasard en garantissant que chaque scénario figure dans au moins un plan.
    → (plans, rejets) ; rejets = combinaisons refusées avec leur raison (utile pour le rapport)."""
    rng = random.Random(seed)
    pool = [x for x in (noms or list(SCENARIOS)) if "attendu" in SCENARIOS[x]]
    non_couverts = set(pool)
    plans, rejets, vus = [], [], set()
    essais = 0
    while len(plans) < n and essais < n * 80:
        essais += 1
        k = rng.randint(*taille)
        amorce = rng.choice(sorted(non_couverts)) if non_couverts else rng.choice(pool)
        reste = [x for x in pool if x != amorce]
        choix = [amorce] + rng.sample(reste, k - 1)
        cle = (tuple(sorted(choix)), modes)
        if cle in vus:
            continue
        vus.add(cle)
        mode = rng.choice(modes)
        try:
            plan = planifier(choix, mode=mode, total_km=total_km, seed=rng.randint(0, 10 ** 6), melanger=(mode == "sequence"))
        except PlanImpossible as ex:
            rejets.append({"scenarios": choix, "mode": mode, "raison": str(ex)})
            continue
        plans.append(plan)
        non_couverts -= set(choix)
    return plans, rejets


if __name__ == "__main__":
    res, causes = resume_compatibilite()
    print("Paires :", res)
    for k, v in causes.items():
        print(" ", k, v)
    plans, rejets = generer_plans(20, seed=1)
    print(len(plans), "plans,", len(rejets), "rejets")
    for p in plans[:5]:
        print(p["id"], [(e["scenario"], e["start_step"], e["fin_step"]) for e in p["elements"]])
