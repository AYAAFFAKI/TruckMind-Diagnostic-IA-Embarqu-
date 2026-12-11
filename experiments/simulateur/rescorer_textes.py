"""
rescorer_textes.py — recalcule la qualité (v5) de textes DÉJÀ générés et refait la comparaison §7ter avec les jugements de Claude.
Aucun appel LLM, aucun réseau : déterministe et gratuit.

Usage (cmd Windows, depuis le dossier simulateur) :
    python rescorer_textes.py resultats_experiences\\EXP-GROQ-TEST --jugements resultats_experiences\\EXP-GROQ-TEST\\evaluation_claude.json
    python rescorer_textes.py resultats_experiences\\EXP-GROQ-TEST --jugements jugements.json --ecrire

  --jugements : un fichier JSON qui est SOIT une liste `jugements_textes`, SOIT un dict qui contient la clé `jugements_textes`
                (c'est le cas de evaluation_claude.json).
  --ecrire    : écrit `revalidation_v5.md` dans le dossier de l'expérience.

D'où viennent les alertes ?
  • resultats.json produit par la v5 contient `evenements_textes` (alerte complète derrière chaque texte) → recalcul direct.
  • resultats.json produit par la v4 n'en contient pas : le script REJOUE les mêmes scénarios avec les gabarits (sans LLM) pour
    reconstituer les alertes, puis les apparie par (run, alerte_id, evenement, niveau, timestamp, canal). Un texte sans alerte
    appariée est LISTÉ comme « non recalculable », jamais ignoré en silence.

IMPORTANT : les règles v5 ont été écrites APRÈS avoir vu ces textes. Recalculer dessus est un test de NON-RÉGRESSION (le score
baisse-t-il là où Claude était plus sévère ?), pas une validation. La validation = de NOUVEAUX scénarios + un NOUVEAU jugement.
"""
import argparse
import json
import os
import sys

import decision
import experience as ex
import qualite_contexte as qc

SEUIL_ECART = 0.2


def ecart(a, b):
    """|a − b| ARRONDI à 2 décimales : en flottant, 1.0 − 0.8 = 0.19999999999999996 et passerait sous « ≥ 0,2 »."""
    return round(abs(a - b), 2)


def _charger_jugements(chemin):
    with open(chemin, encoding="utf-8") as f:
        j = json.load(f)
    liste = j["jugements_textes"] if isinstance(j, dict) else j
    return {(x["run"], x["decision_id"], x["canal"]): x["jugement"] for x in liste}


def _alertes_par_cle(resultat):
    """{(run, alerte_id, evenement, niveau, timestamp, canal): evt}, depuis le JSON v5 ou par rejeu à gabarits."""
    if resultat.get("evenements_textes"):
        sortie = {}
        for cle, v in resultat["evenements_textes"].items():
            run, _, canal = cle.split("|")
            sortie[(run, v["alerte_id"], v["evenement"], v["niveau"], v["timestamp"], canal)] = v["evt"]
        return sortie, "evenements_textes du JSON"
    ids = resultat["configuration"].get("sous_ensemble")
    rejeu = ex.executer_experience(sous_ensemble=ids, groupes=bool(resultat.get("groupes")) and ids is None)
    sortie = {}
    for cle, v in rejeu["evenements_textes"].items():
        run, _, canal = cle.split("|")
        sortie[(run, v["alerte_id"], v["evenement"], v["niveau"], v["timestamp"], canal)] = v["evt"]
    return sortie, "rejeu à gabarits (alertes reconstituées)"


def recalculer(resultat, jugements=None, cfg=None):
    cfg = cfg or decision.charger_config()
    alertes, origine = _alertes_par_cle(resultat)
    lignes, manquants = [], []
    for run in resultat["runs"]:
        for d in run["decisions"]:
            for a in d["actions_executees"]:
                cle = (run["run_id"], d["alerte_id"], d["evenement"], d["niveau"], d["timestamp"], a["canal"])
                evt = alertes.get(cle)
                nom = (run["run_id"], d["decision_id"], a["canal"])
                if evt is None:
                    manquants.append(nom)
                    continue
                # confirmation de la source AU MOMENT de l'exécution, déduite de la fiabilité stockée (fiabilité = ½ ancrage + ½ confirmation)
                # → mêmes 4 premières dimensions que le score v4 stocké ; seule la 5e dimension et le plafond changent.
                anc = 2 * qc._ORIGINALE(a["texte"], evt, a["canal"], None, cfg)["fiabilite"] - 1
                conf = min(1.0, max(0.0, 2 * a["qualite_texte"]["fiabilite"] - anc))
                conf_n = None if conf >= 0.999 else conf * cfg["qualite"]["confirmation_steps"]
                q = qc.evaluer_qualite_v5(a["texte"], evt, a["canal"], conf_n, cfg)
                jug = (jugements or {}).get(nom)
                cs = ex.CONVERSION_JUGEMENT[jug] if jug in ex.CONVERSION_JUGEMENT else None
                v4 = a["qualite_texte"]["globale"]
                lignes.append({"run": nom[0], "decision_id": nom[1], "canal": nom[2], "source": a["texte"]["source"],
                               "code_v4": v4, "code_v5": q["globale"], "defauts": q["defauts"],
                               "adequation_echecs": q["details"]["adequation"], "jugement": jug, "claude": cs,
                               "ecart_v4": ecart(v4, cs) if cs is not None else None,
                               "ecart_v5": ecart(q["globale"], cs) if cs is not None else None})
    return lignes, manquants, origine


def synthese(lignes, cle):
    """Statistiques §7ter sur les textes LLM jugés. Les deux lectures (strict > 0,2 / inclusif ≥ 0,2) sont toujours données."""
    L = [x for x in lignes if x["source"] == "llm" and x["claude"] is not None]
    n = len(L)
    if not n:
        return {"n": 0}
    stricts = sum(1 for x in L if x[cle] > SEUIL_ECART)
    inclusifs = sum(1 for x in L if x[cle] >= SEUIL_ECART)
    cle_code = "code_v5" if cle == "ecart_v5" else "code_v4"
    signe = [x[cle_code] - x["claude"] for x in L]
    return {"n": n, "strict": stricts, "strict_pct": round(100 * stricts / n, 1), "strict_verdict": "PASS" if stricts / n <= 0.20 else "FAIL",
            "inclusif": inclusifs, "inclusif_pct": round(100 * inclusifs / n, 1), "inclusif_verdict": "PASS" if inclusifs / n <= 0.20 else "FAIL",
            "ecart_signe_moyen": round(sum(signe) / n, 3), "code_plus_haut": sum(1 for s in signe if s > 0.001)}


def rapport_md(lignes, manquants, origine, nom):
    out = [f"# Re-notation v5 — {nom}", "", f"Alertes : {origine}. Textes recalculés : {len(lignes)} ; non recalculables : {len(manquants)}.", ""]
    out += ["| run | decision | canal | source | code v4 | code v5 | défauts | claude | écart v4 | écart v5 |", "|---|---|---|---|---|---|---|---|---|---|"]
    for x in lignes:
        out.append(f"| {x['run']} | {x['decision_id']} | {x['canal']} | {x['source']} | {x['code_v4']} | {x['code_v5']} | "
                   f"{', '.join(x['defauts']) or '—'} | {x['claude'] if x['claude'] is not None else '—'} | "
                   f"{x['ecart_v4'] if x['ecart_v4'] is not None else '—'} | {x['ecart_v5'] if x['ecart_v5'] is not None else '—'} |")
    if manquants:
        out += ["", "**Non recalculables (aucune alerte appariée) :** " + ", ".join("/".join(m) for m in manquants)]
    for cle, titre in (("ecart_v4", "v4 (4 dimensions)"), ("ecart_v5", "v5 (5 dimensions + plafond)")):
        s = synthese(lignes, cle)
        out += ["", f"## Synthèse {titre}"]
        if not s["n"]:
            out.append("Aucun texte LLM jugé."); continue
        out += [f"- Textes LLM comparables : {s['n']}",
                f"- Écart **> 0,2** (critère fixé d'avance) : {s['strict']}/{s['n']} = {s['strict_pct']} % → **{s['strict_verdict']}**",
                f"- Écart **≥ 0,2** (lecture inclusive) : {s['inclusif']}/{s['n']} = {s['inclusif_pct']} % → **{s['inclusif_verdict']}**",
                f"- Écart signé moyen (code − Claude) : {s['ecart_signe_moyen']:+.3f} ; code plus haut que Claude : {s['code_plus_haut']}/{s['n']}"]
    out += ["", "> Test de non-régression sur des textes déjà vus : ne valide pas la v5. Valider = nouveaux scénarios + nouveau jugement de Claude."]
    return "\n".join(out)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("dossier", help="dossier d'une expérience (contient resultats.json)")
    p.add_argument("--jugements", help="evaluation_claude.json ou liste jugements_textes")
    p.add_argument("--ecrire", action="store_true", help="écrit revalidation_v5.md dans le dossier")
    a = p.parse_args(argv)
    with open(os.path.join(a.dossier, "resultats.json"), encoding="utf-8") as f:
        resultat = json.load(f)
    jug = _charger_jugements(a.jugements) if a.jugements else None
    lignes, manquants, origine = recalculer(resultat, jug)
    md = rapport_md(lignes, manquants, origine, os.path.basename(os.path.normpath(a.dossier)))
    print(md)
    if a.ecrire:
        with open(os.path.join(a.dossier, "revalidation_v5.md"), "w", encoding="utf-8") as f:
            f.write(md)
    return 0


if __name__ == "__main__":
    sys.exit(main())
