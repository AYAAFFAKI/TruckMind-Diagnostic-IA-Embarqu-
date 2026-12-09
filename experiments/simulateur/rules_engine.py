"""
rules_engine.py — Moteur de règles métier TruckMind.

Entrée  : un payload de télémétrie + contexte de mission (toutes les 30 s)
Sortie  : une liste d'ÉVÉNEMENTS (alertes) — uniquement lors des TRANSITIONS d'état :
            OUVERTURE | ESCALADE | RESOLU | APPEL_ESCALADE
Le moteur ne connaît pas le nom du scénario simulé : il détecte à partir des données.
Le LLM n'intervient pas ici ; il rédigera les messages à partir de ces événements (notif_llm.py).

Sécurité : les conditions des règles sont évaluées avec eval() SANS builtins. Le fichier
rules.yaml doit rester un fichier de confiance (local), jamais une entrée utilisateur.
"""
import os
from collections import defaultdict, deque
from datetime import datetime, timedelta

import yaml

import config_metier as cfg
import geo
import impact

DOSSIER = os.path.dirname(os.path.abspath(__file__))


class MoteurRegles:
    def __init__(self, chemin_regles=None, params_impact=None):
        chemin = chemin_regles or os.path.join(DOSSIER, "rules.yaml")
        with open(chemin, encoding="utf-8") as f:
            data = yaml.safe_load(f)
        self.regles = data["regles"]
        pol = {"relance_appel_min": 10, "max_appels": 2, "fenetre_recidive_min": 45,
               "chaine_contacts": {"maintenance": "logistique", "logistique": "finance", "finance": "logistique"}}
        pol.update(data.get("politique") or {})
        self.politique = pol
        for r in self.regles:
            r["_code"] = compile(r["condition"], r["id"], "eval")
            r["_code_appel"] = compile(r["appel_si"], r["id"] + "-appel", "eval") if r.get("appel_si") else None
            r["_code_valeur"] = compile(r["valeur"], r["id"] + "-valeur", "eval")
            r.setdefault("duree_steps", 1)
            r.setdefault("resolution_steps", 3)
        self.par_id = {r["id"]: r for r in self.regles}
        self.familles_noms = sorted({r["famille"] for r in self.regles})
        self.params = params_impact or cfg.PARAMS_IMPACT
        self.reinitialiser_tout()

    # ───────────────────────── État ─────────────────────────
    def reinitialiser_tout(self):
        self.hist = defaultdict(lambda: deque(maxlen=60))
        self.etat_regles = {}
        self.familles = {}
        self.perte_carb = defaultdict(float)
        self.evenements = []
        self.erreurs = []
        self.journal = defaultdict(list)       # MÉMOIRE : alertes closes par camion (récidive, rapports)
        self._n = 0

    def reinitialiser(self, camion):
        self.hist.pop(camion, None)
        self.journal.pop(camion, None)
        self.perte_carb.pop(camion, None)
        for d in (self.etat_regles, self.familles):
            for k in [k for k in d if k[0] == camion]:
                del d[k]

    # ───────────────────────── Contexte d'évaluation ─────────────────────────
    def _contexte(self, p, hist):
        m = p["mission"]
        ts = datetime.fromisoformat(p["timestamp"])
        try:
            marge = (datetime.fromisoformat(m["heure_limite_livraison"])
                     - datetime.fromisoformat(p["eta_iso"])).total_seconds() / 60.0
        except Exception:
            marge = 999.0
        fuel, dist, conso = p["fuel_level_liters"], p["distance_covered_km"], p["consommation_carburant"]
        prev = hist[-1] if hist else None
        attendu = conso / 100.0 * max(0.0, dist - prev["_dist"]) if prev else 0.0
        ecart = 0.0
        fen = list(hist)[-6:]
        if len(fen) >= 3:
            chute = fen[0]["_fuel"] - fuel
            ecart = max(0.0, chute - (sum(h["_attendu"] for h in fen[1:]) + attendu))
        tc = p.get("temperature_cargaison")
        return {
            "temperature_moteur": p["temperature_moteur"], "temperature_freins": p["temperature_freins"],
            "pression_pneus": p["pression_pneus"], "etat_batterie": p["etat_batterie"],
            "niveaux_vibration": p["niveaux_vibration"], "vitesse": p["current_speed_kmh"],
            "usure_freins": p["freins_usure_percent"],
            "charge_t": p["load_tonnes"], "charge_max_t": p["charge_max_autorisee_tonnes"],
            "limite_legale_t": m["limite_legale_t"], "zone": p["zone_courante"],
            "moteur_on": p["engine_status"] == "Moteur en marche",
            "type_cargaison": m["type_cargaison"],
            "temperature_cargaison": -99.0 if tc is None else tc,
            "temp_cargaison_max_c": m["temp_cargaison_max_c"],
            "valeur_marchandise_mad": m["valeur_marchandise_mad"],
            "client_strategique": m["client_strategique"],
            "ecart_trajet_km": geo.ecart_au_trajet_km(p["position"]["lat"], p["position"]["lon"], m["itineraire"]),
            "marge_livraison_min": marge, "ecart_carburant_l": ecart, "fuel_l": fuel,
            "_fuel": fuel, "_dist": dist, "_attendu": attendu, "_ts": ts,
        }

    META = ("correlation", "recidive")          # familles produites par la mémoire (pas par un capteur)

    def _memoire(self, camion, ts):
        """Variables issues de la MÉMOIRE du moteur (alertes ouvertes + historique récent)."""
        ouvertes = [(f, e) for (c, f), e in self.familles.items()
                    if c == camion and f not in self.META and not e.get("consequence")]
        fen = self.politique["fenetre_recidive_min"]
        compte = defaultdict(int)
        for j in self.journal[camion]:
            if (ts - j["ouverte"]).total_seconds() / 60.0 <= fen:
                compte[j["famille"]] += 1
        for f, e in ouvertes:
            compte[f] += 1
        return {"nb_critiques_actifs": sum(e["niveau"] == "CRITIQUE" for _, e in ouvertes),
                "nb_familles_actives": len(ouvertes),
                "reouvertures_fenetre": max([v for f, v in compte.items() if f not in self.META] or [0])}

    @staticmethod
    def _fonctions(ctx, hist):
        def pente(cle, n=3):
            vals = [h[cle] for h in list(hist)[-(n - 1):]] + [ctx[cle]]
            return 0.0 if len(vals) < n else (vals[-1] - vals[0]) / (len(vals) - 1)
        return {"pente": pente}

    # ───────────────────────── Évaluation ─────────────────────────
    def evaluer(self, p):
        camion = p["truck_id"]
        ts = datetime.fromisoformat(p["timestamp"])
        hist = self.hist[camion]
        ctx = self._contexte(p, hist)
        if hist and ctx["_fuel"] < hist[-1]["_fuel"] - ctx["_attendu"] - 0.5:
            self.perte_carb[camion] += hist[-1]["_fuel"] - ctx["_fuel"] - ctx["_attendu"]
        ctx.update(self._memoire(camion, ts))
        env = {**ctx, **self._fonctions(ctx, hist)}

        actives = defaultdict(list)
        for r in self.regles:
            et = self.etat_regles.setdefault((camion, r["id"]), {"vrai": 0, "faux": 0, "actif": False})
            try:
                ok = bool(eval(r["_code"], {"__builtins__": {}}, env))
            except Exception as e:                      # une règle cassée ne doit pas bloquer les autres
                self.erreurs.append(f"{r['id']}: {e}")
                ok = False
            if ok:
                et["vrai"] += 1; et["faux"] = 0
            else:
                et["faux"] += 1; et["vrai"] = 0
            if not et["actif"] and et["vrai"] >= r["duree_steps"]:
                et["actif"] = True
            elif et["actif"] and et["faux"] >= r["resolution_steps"]:
                et["actif"] = False
            if et["actif"]:
                actives[r["famille"]].append(r)

        evts = []
        for fam in self.familles_noms:
            cle = (camion, fam)
            top = max(actives[fam], key=lambda r: r["gravite"]) if actives.get(fam) else None
            etat = self.familles.get(cle)
            if top and etat is None:
                evts.append(self._emettre("OUVERTURE", top, ctx, p, camion, ts, None))
            elif top and top["gravite"] > etat["gravite"]:
                evts.append(self._emettre("ESCALADE", top, ctx, p, camion, ts, etat))
            elif top:                                    # désescalade : silencieuse
                etat["gravite"], etat["regle_id"], etat["niveau"] = top["gravite"], top["id"], top["niveau"]
            elif etat is not None:
                evts.append(self._resolu(ctx, p, camion, ts, etat))
                self.journal[camion].append({"famille": fam, "ouverte": etat["ouverte"], "fermee": ts,
                                             "niveau_max": etat["niveau_max"], "acquittee": etat["acquittee"],
                                             "alerte_id": etat["alerte_id"]})
                del self.journal[camion][:-100]
                del self.familles[cle]

        evts += self._verifier_escalades(ctx, p, camion, ts, env)
        hist.append(ctx)
        self.evenements.extend(evts)
        return evts

    # ───────────────────────── Construction des événements ─────────────────────────
    def _contexte_evt(self, ctx, p):
        m = p["mission"]
        return {
            "position": p["position"], "zone": p["zone_courante"], "vitesse_kmh": p["current_speed_kmh"],
            "charge_t": p["load_tonnes"], "progression_pct": p["progress_percent"],
            "chauffeur": m["chauffeur"], "client": m["client"], "client_strategique": m["client_strategique"],
            "type_cargaison": m["type_cargaison"], "valeur_marchandise_mad": m["valeur_marchandise_mad"],
            "heure_limite_livraison": m["heure_limite_livraison"], "eta": p["eta_iso"],
            "marge_livraison_min": round(ctx["marge_livraison_min"], 1),
        }

    def _base_evt(self, type_evt, r, ctx, p, camion, ts, canaux, alerte_id):
        env = {**ctx}
        try:
            valeur = round(float(eval(r["_code_valeur"], {"__builtins__": {}}, env)), 2)
        except Exception:
            valeur = None
        return {
            "alerte_id": alerte_id, "timestamp": p["timestamp"], "step": p.get("step"),
            "camion": camion, "mission_id": p["mission"]["mission_id"],
            "evenement": type_evt, "niveau": r["niveau"],
            "regle_id": r["id"], "regle_nom": r["nom"], "famille": r["famille"], "domaine": r["domaine"],
            "capteur": r["capteur"], "valeur_mesuree": valeur, "unite": r.get("unite", ""),
            "seuil_depasse": r["seuil"], "description_technique": r["description"],
            "action_recommandee": r["action"],
            "destinataires": list(r["destinataires"]), "canaux": canaux,
            "appel_apres_min": None, "contexte": self._contexte_evt(ctx, p),
        }

    def _emettre(self, type_evt, r, ctx, p, camion, ts, etat):
        if etat is None:
            self._n += 1
            etat = {"alerte_id": f"ALR-{self._n:05d}", "ouverte": ts, "acquittee": False, "appel_gravite": -1,
                    "echeance": None, "regle_echeance": None, "niveau_max": r["niveau"], "niveau": r["niveau"],
                    "nb_appels": 0, "relance": None, "consequence": bool(r.get("consequence")),
                    "regle_max": r["id"], "gravite": r["gravite"], "regle_id": r["id"], "domaine": r["domaine"]}
            self.familles[(camion, r["famille"])] = etat
        else:
            etat["gravite"], etat["regle_id"], etat["niveau"] = r["gravite"], r["id"], r["niveau"]
            etat["consequence"] = bool(r.get("consequence"))
            etat["acquittee"] = False        # une aggravation exige une NOUVELLE prise en charge (l'ancien accusé ne couvre plus la situation)
            if r["niveau"] == "CRITIQUE":
                etat["niveau_max"] = "CRITIQUE"
            etat["regle_max"] = r["id"]
        canaux = list(r["canaux"])
        appel = r.get("appel_apres_min")
        if appel is not None and r["_code_appel"] is not None:
            try:
                if not eval(r["_code_appel"], {"__builtins__": {}}, ctx):
                    appel = None
            except Exception as e:
                self.erreurs.append(f"{r['id']} appel_si: {e}")
                appel = None
        appel_evt = None
        if appel == 0:
            if not etat["acquittee"] and etat["appel_gravite"] < r["gravite"]:
                canaux.append("appel")
                etat["appel_gravite"] = r["gravite"]
                etat["echeance"] = None          # l'appel immédiat remplace tout appel différé
                etat["nb_appels"] += 1
                etat["relance"] = ts + timedelta(minutes=self.politique["relance_appel_min"])
        elif appel:
            appel_evt = appel
            if etat["echeance"] is None and etat["appel_gravite"] < r["gravite"]:
                etat["echeance"] = ts + timedelta(minutes=appel)
                etat["regle_echeance"] = r["id"]
        evt = self._base_evt(type_evt, r, ctx, p, camion, ts, canaux, etat["alerte_id"])
        evt["appel_apres_min"] = appel_evt
        extra = {"duree_min": (ts - etat["ouverte"]).total_seconds() / 60.0,
                 "perte_carburant_total_l": self.perte_carb[camion]}
        evt["impact"] = impact.calculer(r.get("impact"), ctx, p, self.params, extra)
        return evt

    def _resolu(self, ctx, p, camion, ts, etat):
        r = self.par_id[etat["regle_max"]]
        canaux = ["dashboard"] + (["email"] if etat["niveau_max"] == "CRITIQUE" else [])
        evt = self._base_evt("RESOLU", r, ctx, p, camion, ts, canaux, etat["alerte_id"])
        evt["niveau"] = "INFO"
        evt["niveau_max_atteint"] = etat["niveau_max"]
        evt["duree_alerte_min"] = round((ts - etat["ouverte"]).total_seconds() / 60.0, 1)
        evt["description_technique"] = f"Retour à la normale après : {r['nom']}."
        evt["impact"] = None
        return evt

    def _verifier_escalades(self, ctx, p, camion, ts, env):
        evts = []
        pol = self.politique
        for (c, fam), etat in self.familles.items():
            if c != camion or etat["acquittee"]:
                continue
            # 1) appel différé : e-mail envoyé, personne n'a pris en charge dans le délai
            if etat["echeance"] is not None and ts >= etat["echeance"]:
                r = self.par_id[etat["regle_echeance"]]
                if etat["appel_gravite"] >= r["gravite"] or not self.etat_regles[(camion, r["id"])]["actif"]:
                    etat["echeance"] = None             # appel plus grave déjà passé, ou problème résorbé
                else:
                    evts.append(self._evt_appel(r, ctx, p, camion, ts, etat, tentative=1,
                                                destinataires=list(r["destinataires"])))
                    etat["appel_gravite"] = max(etat["appel_gravite"], r["gravite"])
                    etat["echeance"] = None
                    etat["nb_appels"] += 1
                    etat["relance"] = ts + timedelta(minutes=pol["relance_appel_min"])
                    continue
            # 2) relance : un appel a été passé, toujours aucune prise en charge → contact suivant de la chaîne
            if etat["relance"] is not None and ts >= etat["relance"]:
                if etat["nb_appels"] >= pol["max_appels"]:
                    etat["relance"] = None
                    continue
                r = self.par_id[etat["regle_id"]]
                if r["niveau"] != "CRITIQUE" or not self.etat_regles[(camion, r["id"])]["actif"]:
                    etat["relance"] = None
                    continue
                suivant = sorted({pol["chaine_contacts"].get(d, d) for d in r["destinataires"]})
                evts.append(self._evt_appel(r, ctx, p, camion, ts, etat, tentative=etat["nb_appels"] + 1,
                                            destinataires=suivant))
                etat["nb_appels"] += 1
                etat["relance"] = None
        return evts

    def _evt_appel(self, r, ctx, p, camion, ts, etat, tentative, destinataires):
        evt = self._base_evt("APPEL_ESCALADE", r, ctx, p, camion, ts, ["appel"], etat["alerte_id"])
        evt["destinataires"] = destinataires
        evt["tentative_appel"] = tentative
        evt["alerte_initiale_il_y_a_min"] = round((ts - etat["ouverte"]).total_seconds() / 60.0, 1)
        evt["impact"] = impact.calculer(r.get("impact"), ctx, p, self.params, {
            "duree_min": (ts - etat["ouverte"]).total_seconds() / 60.0,
            "perte_carburant_total_l": self.perte_carb[camion]})
        return evt

    # ───────────────────────── Acquittement ─────────────────────────
    def acquitter(self, alerte_id):
        """Marque l'alerte comme prise en charge (annule les appels à venir)."""
        trouve = False
        for etat in self.familles.values():
            if etat["alerte_id"] == alerte_id:
                etat["acquittee"], etat["echeance"] = True, None
                trouve = True
        return trouve
