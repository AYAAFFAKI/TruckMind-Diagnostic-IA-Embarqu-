"""
evaluation_notifications.py — Évaluation PAR LOTS des textes générés (et non un par un).

Flux :
  1. preparer_packs(corpus)            → écrit des fichiers pack_juges_XX.txt : le prompt du juge + N textes à noter.
                                         On colle UN fichier = UN lot dans Claude / DeepSeek / Z.ai.
  2. (dans le notebook) coller la réponse JSON de chaque juge, pour chaque lot, dans le dict EVALUATIONS.
  3. importer_evaluations(...)         → valide, vérifie la couverture, calcule le score pondéré par texte,
                                         agrège par canal / niveau / événement / modèle, relève les désaccords
                                         entre juges, écrit evaluation_notifications.json.

Grille (0 à 10 par critère, notée par le juge) :
  fidelite       aucun fait inventé, tout est dans le JSON de l'alerte          poids 0.35
  actionnable    l'action est claire, unique, immédiate                         poids 0.25
  format         respecte le format du canal (e-mail structuré / appel court)   poids 0.20
  destinataire   ton et contenu adaptés au rôle et à la gravité                 poids 0.20
Règle dure : fidelite < 5 plafonne la note finale à 5 (un texte faux ne doit jamais bien noter).
"""
import json
import os
import re
import statistics
from collections import defaultdict

DOSSIER = os.path.dirname(os.path.abspath(__file__))
POIDS = {"fidelite": 0.35, "actionnable": 0.25, "format": 0.20, "destinataire": 0.20}
CRITERES = list(POIDS)

PROMPT_JUGE = """Tu es un évaluateur rigoureux de notifications automatiques de gestion de flotte de camions (e-mails et appels vocaux).
Tu reçois une liste de TEXTES. Pour chacun : l'ALERTE SOURCE (JSON = seule source de vérité), le canal, et le TEXTE GÉNÉRÉ.

Note chaque texte de 0 à 10 sur 4 critères :
- fidelite : tout chiffre, nom, heure, montant ou cause du texte est dans le JSON. Un fait inventé ou déformé = note ≤ 4. Une omission mineure n'est pas pénalisée ici.
- actionnable : l'action à mener est claire, immédiate, adaptée à la gravité (un seul geste prioritaire pour un appel).
- format : e-mail = objet court avec niveau et valeur, sections claires, texte brut, longueur raisonnable ; appel = 45 mots maximum, lisible à voix haute (pas de symboles, pas d'abréviations), se termine par « Appuyez sur 1 pour confirmer la prise en charge. »
- destinataire : ton et contenu adaptés aux destinataires listés (maintenance = technique, logistique = délai/client, finance = coûts) ; pour APPEL_ESCALADE, mentionne bien que l'alerte n'est pas prise en charge ; pour tentative_appel ≥ 2, mentionne l'appel précédent resté sans réponse ; pour RESOLU, ton rassurant.

Sois sévère et cohérent : 10 = irréprochable, 7 = bon avec défauts mineurs, 5 = passable, 3 = problématique. N'accorde pas de points par défaut.

SORTIE : UNIQUEMENT un tableau JSON valide (aucun texte autour, pas de balises ```), un objet par texte, dans le même ordre :
[{"id": "<id exact>", "fidelite": 0-10, "actionnable": 0-10, "format": 0-10, "destinataire": 0-10, "probleme": "<5 à 15 mots, vide si note ≥ 8 partout>"}]
"""


# ───────────────────────── 1. Préparer les lots ─────────────────────────
def _bloc(i, t):
    txt = t.get("texte", {})
    texte = f"OBJET : {txt['objet']}\n{txt['corps']}" if "objet" in txt else txt.get("script", "(erreur de génération)")
    return (f"### TEXTE {i}\nid: {t['id']}\ncanal: {t['canal']} | événement: {t['evenement']} | niveau: {t['niveau']}\n"
            f"ALERTE SOURCE (JSON) : {json.dumps(t['alerte_json'], ensure_ascii=False)}\n"
            f"TEXTE GÉNÉRÉ :\n{texte}\n")


def preparer_packs(corpus, taille_lot=20, dossier=None):
    """Découpe le corpus en lots et écrit un fichier .txt par lot (prompt + textes). → liste de chemins."""
    dossier = dossier or os.path.join(DOSSIER, "packs_juges")
    os.makedirs(dossier, exist_ok=True)
    textes = [t for t in corpus["textes"] if "texte" in t]
    chemins = []
    for k in range(0, len(textes), taille_lot):
        lot = textes[k:k + taille_lot]
        n = k // taille_lot + 1
        ch = os.path.join(dossier, f"pack_juges_{n:02d}.txt")
        with open(ch, "w", encoding="utf-8") as f:
            f.write(PROMPT_JUGE + f"\n\n=== LOT {n} : {len(lot)} textes ===\n\n")
            f.write("\n".join(_bloc(i, t) for i, t in enumerate(lot, 1)))
        chemins.append(ch)
    with open(os.path.join(dossier, "index_lots.json"), "w", encoding="utf-8") as f:
        json.dump({f"lot_{k // taille_lot + 1:02d}": [t["id"] for t in textes[k:k + taille_lot]]
                   for k in range(0, len(textes), taille_lot)}, f, ensure_ascii=False, indent=1)
    return chemins


# ───────────────────────── 2. Importer et agréger ─────────────────────────
def _extraire_tableaux(texte):
    """Récupère TOUS les tableaux JSON d'une réponse de juge (plusieurs lots collés à la suite, balises ```,
    texte autour, virgules finales tolérées). → liste d'objets."""
    t = re.sub(r"```(?:json)?", "", str(texte))
    t = re.sub(r",\s*([\]}])", r"\1", t)
    dec, i, out = json.JSONDecoder(), 0, []
    while True:
        i = t.find("[", i)
        if i == -1:
            break
        try:
            obj, fin = dec.raw_decode(t, i)
            out += [o for o in obj if isinstance(o, dict)] if isinstance(obj, list) else []
            i = fin
        except json.JSONDecodeError:
            i += 1
    if not out:
        raise ValueError("aucun tableau JSON exploitable")
    return out


def note_ponderee(ev):
    """Note finale /10 d'un jugement {fidelite, actionnable, format, destinataire}."""
    n = sum(POIDS[c] * float(ev[c]) for c in CRITERES)
    if float(ev["fidelite"]) < 5:
        n = min(n, 5.0)
    return round(n, 2)


def importer_evaluations(evaluations, corpus, ecrire=True, fichier=None):
    """evaluations = {"juge": "texte collé (un ou plusieurs tableaux JSON concaténés)"} — ou liste de textes par juge.
    → dict {notes (par texte), par_groupe, desaccords, couverture, pires}"""
    par_id = {t["id"]: t for t in corpus["textes"] if "texte" in t}
    notes = defaultdict(dict)                         # id → {juge: ev}
    couverture, erreurs = {}, []
    for juge, contenu in evaluations.items():
        morceaux = contenu if isinstance(contenu, (list, tuple)) else [contenu]
        n_ok = 0
        for m in morceaux:
            if not str(m).strip():
                continue
            try:
                for ev in _extraire_tableaux(m):
                    if ev.get("id") in par_id and all(c in ev for c in CRITERES):
                        notes[ev["id"]][juge] = {**{c: float(ev[c]) for c in CRITERES}, "probleme": ev.get("probleme", "")}
                        n_ok += 1
                    else:
                        erreurs.append(f"{juge}: entrée ignorée ({str(ev.get('id'))[:50]})")
            except Exception as ex:
                erreurs.append(f"{juge}: texte illisible ({ex})")
        couverture[juge] = {"notes_valides": n_ok, "textes_total": len(par_id), "manquants": len(par_id) - n_ok}

    lignes = []
    for tid, par_juge in notes.items():
        t = par_id[tid]
        finales = {j: note_ponderee(ev) for j, ev in par_juge.items()}
        moy = statistics.mean(finales.values())
        crit = {c: round(statistics.mean(ev[c] for ev in par_juge.values()), 2) for c in CRITERES}
        lignes.append({"id": tid, "canal": t["canal"], "niveau": t["niveau"], "evenement": t["evenement"],
                       "regle_id": t["regle_id"], "famille": t.get("famille"), "modele": t.get("modele"),
                       "prompt_id": t.get("prompt_id"), "latence_s": t.get("latence_s"), "mots": t.get("mots"),
                       "qc_ok": t.get("controle_qualite", {}).get("ok"),
                       "note": round(moy, 2), "ecart_juges": round(max(finales.values()) - min(finales.values()), 2),
                       "notes_juges": finales, **{f"c_{c}": v for c, v in crit.items()},
                       "problemes": [f"{j}: {ev['probleme']}" for j, ev in par_juge.items() if ev["probleme"]]})

    def agreger(cle):
        g = defaultdict(list)
        for l in lignes:
            g[l[cle]].append(l)
        return {k: {"n": len(v), "note_moyenne": round(statistics.mean(x["note"] for x in v), 2),
                    "fidelite": round(statistics.mean(x["c_fidelite"] for x in v), 2),
                    "latence_moyenne_s": (round(statistics.mean(x["latence_s"] for x in v if x["latence_s"] is not None), 2)
                                          if any(x["latence_s"] is not None for x in v) else None)}
                for k, v in sorted(g.items(), key=lambda kv: str(kv[0]))}

    par_juge_moy = {}
    for l in lignes:
        for j, n in l["notes_juges"].items():
            par_juge_moy.setdefault(j, []).append(n)
    resultat = {
        "couverture": couverture, "erreurs_import": erreurs[:20], "nb_textes_notes": len(lignes),
        "note_globale": round(statistics.mean(l["note"] for l in lignes), 2) if lignes else None,
        "note_par_juge": {j: round(statistics.mean(v), 2) for j, v in par_juge_moy.items()},
        "par_canal": agreger("canal"), "par_niveau": agreger("niveau"), "par_evenement": agreger("evenement"),
        "par_modele": agreger("modele"), "par_prompt": agreger("prompt_id"),
        "taux_fidelite_critique_%": round(100 * sum(l["c_fidelite"] < 5 for l in lignes) / max(1, len(lignes)), 1),
        "desaccords_forts": sorted([l for l in lignes if l["ecart_juges"] >= 2.0], key=lambda l: -l["ecart_juges"])[:15],
        "pires": sorted(lignes, key=lambda l: l["note"])[:15],
        "lignes": lignes,
    }
    if ecrire:
        # reporter la note moyenne dans le champ evaluation_humaine du corpus
        for t in corpus["textes"]:
            l = next((x for x in lignes if x["id"] == t["id"]), None)
            if l:
                t["evaluation_humaine"] = {"note_sur_10": l["note"], "commentaire": " | ".join(l["problemes"])}
        fichier = fichier or os.path.join(DOSSIER, "evaluation_notifications.json")
        with open(fichier, "w", encoding="utf-8") as f:
            json.dump(resultat, f, ensure_ascii=False, indent=2, default=str)
    return resultat


def afficher(res):
    """Affichage compact des résultats (utilisable hors notebook)."""
    print(f"Note globale : {res['note_globale']}/10 sur {res['nb_textes_notes']} textes   (par juge : {res['note_par_juge']})")
    print(f"Textes à fidélité critique (<5) : {res['taux_fidelite_critique_%']} %")
    for j, c in res["couverture"].items():
        print(f"  {j}: {c['notes_valides']}/{c['textes_total']} notes valides" + (f"  ⚠ {c['manquants']} manquantes" if c["manquants"] else ""))
    for titre in ("par_canal", "par_niveau", "par_evenement", "par_modele"):
        print(f"\n{titre} :")
        for k, v in res[titre].items():
            print(f"  {str(k):<16} n={v['n']:<4} note={v['note_moyenne']:<5} fidélité={v['fidelite']:<5} latence={v['latence_moyenne_s']}")
