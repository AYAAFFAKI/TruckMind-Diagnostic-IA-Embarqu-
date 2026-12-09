"""
generer_corpus.py — Génère les TEXTES de notification (e-mails et scripts d'appel) et les
enregistre dans un fichier JSON, pour en évaluer la qualité AVANT tout envoi réel.

⚠️ Aucun e-mail n'est envoyé, aucun appel n'est passé : on produit uniquement du texte.

Usage :
    python generer_corpus.py                         # LLM (si GROQ_API_KEY) sur les 8 scénarios
    python generer_corpus.py --sans-llm              # gabarits, sans appeler le LLM
    python generer_corpus.py --scenarios perte_refroidissement,fuite_carburant --seed 3

Sortie : notifications_generees.json (ou NOTIF_OUTPUT_FILE du .env)
"""
import argparse
import json
import os
import time
from collections import defaultdict
from datetime import datetime

from rules_engine import MoteurRegles
from scenarios import SCENARIOS
from truck_sim import TruckState
import notif_llm as nl

DOSSIER = os.path.dirname(os.path.abspath(__file__))


def rejouer(nom, seed=7, apres_fin=12, max_steps=200):
    t, m = TruckState(seed=seed), MoteurRegles()
    if nom:
        t.lancer_scenario(nom)
    evts, fin = [], 0
    for _ in range(max_steps):
        t.step()
        evts += m.evaluer(t.to_dict())
        if t.is_finished:
            break
        if nom and t.scenario is None:
            fin += 1
            if fin > apres_fin:
                break
    return t, m, evts


def generer_corpus(scenarios=None, seed=7, utiliser_llm=True, pause_s=0.3, fichier=None, verbeux=True):
    """Génère un texte par (événement, canal). Retourne le dict écrit dans le fichier JSON."""
    fichier = fichier or os.getenv("NOTIF_OUTPUT_FILE") or os.path.join(DOSSIER, "notifications_generees.json")
    utiliser_llm = utiliser_llm and nl.llm_disponible()
    noms = scenarios or list(SCENARIOS)
    items = []
    for nom in noms:
        _, _, evts = rejouer(nom, seed=seed)
        for e in evts:
            for canal in ("email", "appel"):
                if canal not in e["canaux"]:
                    continue
                item = {"id": f"{nom}#{e['alerte_id']}#{e['evenement']}#{e['regle_id']}#{canal}",
                        "scenario": nom, "step": e["step"], "evenement": e["evenement"], "niveau": e["niveau"],
                        "regle_id": e["regle_id"], "domaine": e["domaine"], "destinataires": e["destinataires"],
                        "canal": canal, "alerte_json": nl.alerte_pour_llm(e)}
                try:
                    if canal == "email":
                        r = nl.generer_email(e, utiliser_llm)
                        item["texte"] = {"objet": r["objet"], "corps": r["corps"]}
                        a_verifier = r["objet"] + "\n" + r["corps"]
                    else:
                        r = nl.generer_appel(e, utiliser_llm)
                        item["texte"] = {"script": r["script"]}
                        a_verifier = r["script"]
                    item["source"] = r["source"]
                    item["mots"] = len(a_verifier.split())
                    item["controle_qualite"] = nl.controle_qualite(a_verifier, e, canal)
                    if utiliser_llm:
                        time.sleep(pause_s)                      # ménage la limite de débit de Groq
                except Exception as ex:                          # on continue : l'erreur est notée dans le JSON
                    item["erreur"] = f"{type(ex).__name__}: {ex}"
                item["evaluation_humaine"] = {"note_sur_10": None, "commentaire": ""}   # à remplir
                items.append(item)
                if verbeux:
                    qc = item.get("controle_qualite", {}).get("ok")
                    print(f"  {item['id']:<70} {'ERREUR' if 'erreur' in item else ('OK' if qc else 'A VERIFIER')}")

    ok = [i for i in items if "controle_qualite" in i]
    par_canal = defaultdict(lambda: {"total": 0, "conformes": 0, "mots_moyens": 0.0})
    for i in ok:
        p = par_canal[i["canal"]]
        p["total"] += 1
        p["conformes"] += int(i["controle_qualite"]["ok"])
        p["mots_moyens"] += i["mots"]
    for p in par_canal.values():
        p["mots_moyens"] = round(p["mots_moyens"] / p["total"], 1)
    sortie = {"meta": {"date": datetime.now().isoformat(timespec="seconds"), "modele": nl.MODELE,
                       "mode": "llm" if utiliser_llm else "gabarit", "seed": seed, "scenarios": noms,
                       "nb_textes": len(items), "nb_erreurs": sum("erreur" in i for i in items),
                       "resume_controle_qualite": dict(par_canal)},
              "textes": items}
    os.makedirs(os.path.dirname(os.path.abspath(fichier)), exist_ok=True)
    with open(fichier, "w", encoding="utf-8") as f:
        json.dump(sortie, f, ensure_ascii=False, indent=2)
    if verbeux:
        print(f"\n→ {len(items)} textes écrits dans : {fichier}")
        print("Résumé qualité :", json.dumps(sortie["meta"]["resume_controle_qualite"], ensure_ascii=False))
    return sortie


def _produire_item(base_id, e, canal, utiliser_llm, modele, prompt_id, systemes, extra):
    """Génère un texte (e-mail ou appel) pour un événement et mesure latence + contrôle qualité."""
    item = {"id": f"{base_id}#{e['alerte_id']}#{e['evenement']}#{e['regle_id']}#{canal}"
                  + (f"#t{e['tentative_appel']}" if e.get("tentative_appel") else ""),
            "step": e["step"], "evenement": e["evenement"], "niveau": e["niveau"], "regle_id": e["regle_id"],
            "famille": e["famille"], "domaine": e["domaine"], "destinataires": e["destinataires"], "canal": canal,
            "alerte_json": nl.alerte_pour_llm(e), "modele": (modele or nl.MODELE) if utiliser_llm else "gabarit",
            "prompt_id": prompt_id, **extra}
    t0 = time.perf_counter()
    try:
        if canal == "email":
            r = nl.generer_email(e, utiliser_llm, modele=modele, systeme=systemes.get("email"))
            item["texte"] = {"objet": r["objet"], "corps": r["corps"]}
            a_verifier = r["objet"] + "\n" + r["corps"]
        else:
            r = nl.generer_appel(e, utiliser_llm, modele=modele, systeme=systemes.get("appel"))
            item["texte"] = {"script": r["script"]}
            a_verifier = r["script"]
        item["latence_s"] = round(time.perf_counter() - t0, 3)
        item["source"] = r["source"]
        item["mots"] = len(a_verifier.split())
        item["controle_qualite"] = nl.controle_qualite(a_verifier, e, canal)
    except Exception as ex:
        item["latence_s"] = round(time.perf_counter() - t0, 3)
        item["erreur"] = f"{type(ex).__name__}: {ex}"
    item["evaluation_humaine"] = {"note_sur_10": None, "commentaire": ""}
    return item


def generer_corpus_plans(runs, echantillon_max=2, seed=0, utiliser_llm=True, modele=None, prompt_id="v1",
                         systemes=None, pause_s=0.3, fichier=None, verbeux=True):
    """Corpus de textes à partir de RUNS du banc d'essai (plans combinés, profils de réponse variés).

    Pour limiter le coût (et le temps), on échantillonne : au plus `echantillon_max` textes par combinaison
    (règle, type d'événement, canal, tentative d'appel). Le tirage est reproductible (seed).
    `modele` et `prompt_id` permettent de comparer plusieurs modèles / versions de prompt sur les MÊMES alertes.
    """
    import random
    rng = random.Random(seed)
    utiliser_llm = utiliser_llm and nl.llm_disponible()
    systemes = systemes or {}
    fichier = fichier or os.getenv("NOTIF_OUTPUT_FILE") or os.path.join(DOSSIER, "notifications_generees.json")
    candidats = defaultdict(list)
    for (plan_id, profil, sd), run in runs.items():
        for e in run["events"]:
            for canal in ("email", "appel"):
                if canal in e["canaux"]:
                    cle = (e["regle_id"], e["evenement"], canal, e.get("tentative_appel"))
                    candidats[cle].append((f"{plan_id}|{profil}|s{sd}", e, canal))
    choisis = []
    for cle in sorted(candidats, key=str):
        lst = candidats[cle]
        rng.shuffle(lst)
        choisis += lst[:echantillon_max]
    items, t0 = [], time.perf_counter()
    for i, (base_id, e, canal) in enumerate(choisis, 1):
        item = _produire_item(base_id, e, canal, utiliser_llm, modele, prompt_id, systemes,
                              {"plan": base_id.split("|")[0], "profil_reponse": base_id.split("|")[1]})
        items.append(item)
        if utiliser_llm:
            time.sleep(pause_s)
        if verbeux and i % 20 == 0:
            print(f"  {i}/{len(choisis)} textes — {time.perf_counter() - t0:.0f} s")
    lat = [i["latence_s"] for i in items if "erreur" not in i]
    ok = [i for i in items if "controle_qualite" in i]
    sortie = {"meta": {"date": datetime.now().isoformat(timespec="seconds"),
                       "modele": (modele or nl.MODELE) if utiliser_llm else "gabarit", "prompt_id": prompt_id,
                       "mode": "llm" if utiliser_llm else "gabarit", "seed": seed, "echantillon_max": echantillon_max,
                       "nb_textes": len(items), "nb_erreurs": sum("erreur" in i for i in items),
                       "controle_qualite_conformes_%": round(100 * sum(i["controle_qualite"]["ok"] for i in ok) / max(1, len(ok)), 1),
                       "latence_moyenne_s": round(sum(lat) / len(lat), 3) if lat else None,
                       "latence_p95_s": round(sorted(lat)[int(0.95 * (len(lat) - 1))], 3) if lat else None,
                       "duree_totale_s": round(time.perf_counter() - t0, 1)},
              "textes": items}
    os.makedirs(os.path.dirname(os.path.abspath(fichier)), exist_ok=True)
    with open(fichier, "w", encoding="utf-8") as f:
        json.dump(sortie, f, ensure_ascii=False, indent=2)
    if verbeux:
        print(f"→ {len(items)} textes dans {fichier}\n  ", sortie["meta"])
    return sortie


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--sans-llm", action="store_true", help="utiliser les gabarits (aucun appel au LLM)")
    ap.add_argument("--scenarios", default="", help="liste séparée par des virgules (défaut : tous)")
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--fichier", default=None)
    a = ap.parse_args()
    print("Mode :", "gabarit" if a.sans_llm or not nl.llm_disponible() else f"LLM ({nl.MODELE})")
    generer_corpus([s for s in a.scenarios.split(",") if s] or None, a.seed, not a.sans_llm, fichier=a.fichier)
