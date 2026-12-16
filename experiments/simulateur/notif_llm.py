"""
notif_llm.py — Rédaction des notifications (e-mail et appel vocal) par le LLM.

Principe : le MOTEUR DE RÈGLES décide (quoi, qui, quel canal, quel impact chiffré) ;
le LLM ne fait que RÉDIGER à partir du JSON de l'alerte. Un contrôle qualité automatique
vérifie ensuite que le texte n'invente pas de chiffres.

Backend LLM : Groq (modèle LLM_MODEL du .env, sinon qwen/qwen3-32b), via langchain_groq ou le SDK groq.
Sans clé API → gabarits déterministes (mode "gabarit"), utile pour tester sans LLM.
"""
import json
import os
import re

try:                                    # lit le .env du projet (dossier courant ou dossiers parents)
    from dotenv import find_dotenv, load_dotenv
    load_dotenv(find_dotenv(usecwd=True))
except ImportError:
    pass

# Même variable que le reste de TruckMind (LLM_MODEL) ; GROQ_MODEL reste possible
MODELE = os.getenv("GROQ_MODEL") or os.getenv("LLM_MODEL") or "qwen/qwen3-32b"

SYSTEME_EMAIL = """Tu es l'assistant de notification de TruckMind, un système de surveillance de flotte de camions Volvo FH.
Tu rédiges des e-mails d'alerte destinés à des responsables (maintenance, logistique, finance).

RÈGLES STRICTES
1. Utilise UNIQUEMENT les faits du JSON fourni. N'invente aucun chiffre, nom, heure, cause ni montant.
2. Si une information manque, omets-la ou écris "non précisé". Ne devine pas la cause réelle de la panne : reprends seulement description_technique.
3. Les montants sont des ESTIMATIONS : écris "estimé" ou "jusqu'à", en MAD, avec une espace pour les milliers (ex. 12 500 MAD).
4. Adapte le contenu aux destinataires : maintenance = action technique ; logistique = délai, client, chauffeur ; finance = coût et exposition.
5. Texte brut uniquement : pas de Markdown, pas de gras, pas d'émojis. Les listes utilisent un tiret "- ".
6. Type d'événement : OUVERTURE = nouvelle alerte ; ESCALADE = situation aggravée ; RESOLU = alerte levée (ton rassurant, rappeler la durée).
7. Si appel_apres_min est renseigné, termine par une phrase indiquant qu'un appel automatique sera déclenché si l'alerte n'est pas prise en charge dans ce délai.

FORMAT DE SORTIE : un objet JSON valide et RIEN d'autre : {"objet": "...", "corps": "..."}
- objet : "[NIVEAU] camion — sujet court avec la valeur mesurée", 90 caractères maximum.
- corps : "Bonjour,", une phrase de situation, "Données clés :" (3 à 5 tirets), "Impact :" (1 à 3 tirets, seulement si un impact est fourni), "Action recommandée :" (1 à 3 tirets), puis la signature "TruckMind — Surveillance de flotte".
- Longueur : 130 mots maximum (CRITIQUE) ou 100 mots (WARNING / INFO)."""

SYSTEME_APPEL = """Tu écris le script d'un APPEL TÉLÉPHONIQUE AUTOMATIQUE (synthèse vocale) pour une alerte de flotte de camions.

RÈGLES STRICTES
1. Utilise UNIQUEMENT les faits du JSON. N'invente rien.
2. 45 mots maximum (environ 15 secondes de parole). Phrases courtes.
3. Le texte est LU À VOIX HAUTE : aucun symbole ni abréviation. Écris "degrés Celsius" (pas °C), "pour cent" (pas %), "dirhams" (pas MAD), "kilomètres par heure", "PSI", "litres". Les nombres en chiffres, arrondis à l'unité.
4. Structure : (a) "Alerte critique" + camion_parle ; (b) ce qui se passe, avec la valeur ; (c) UNE seule action immédiate ; (d) termine EXACTEMENT par : "Appuyez sur 1 pour confirmer la prise en charge."
5. Si evenement = APPEL_ESCALADE, précise que l'alerte envoyée par e-mail n'est pas prise en charge depuis alerte_initiale_il_y_a_min minutes. Si tentative_appel vaut 2 ou plus, dis qu'un premier appel est resté sans prise en charge et que cet appel s'adresse au contact suivant.
6. Ne cite un montant que s'il est essentiel (marchandise exposée, perte). Un seul montant maximum.

FORMAT : uniquement le texte à lire. Pas de guillemets, pas de titre, pas de JSON."""


# ───────────────────────── Appel du LLM ─────────────────────────
def llm_disponible() -> bool:
    return bool(os.getenv("GROQ_API_KEY"))


# ───────────────────────── Robustesse : délai, 429, coupe-circuit (v5) ─────────────────────────
# Constat v4 : un texte a pris 531 s (retry automatique du SDK sur un 429 + « retry-after » long).
# En v5 : AUCUN retry caché du SDK (max_retries=0), délai dur par appel, une seule attente courte sur 429,
# sinon repli immédiat sur le gabarit ; après 2 échecs de suite, le LLM est coupé pendant quelques minutes.
TIMEOUT_S = float(os.getenv("LLM_TIMEOUT_S", "30"))
RETRY_AFTER_MAX_S = float(os.getenv("LLM_RETRY_AFTER_MAX_S", "20"))   # on n'attend un 429 que s'il demande ≤ cette durée
INTERVALLE_MIN_S = float(os.getenv("LLM_INTERVALLE_MIN_S", "0"))      # pause minimale entre 2 appels (0 = aucune)
COUPE_APRES_ECHECS = int(os.getenv("LLM_COUPE_APRES_ECHECS", "2"))
COUPE_DUREE_S = float(os.getenv("LLM_COUPE_DUREE_S", "180"))


class LLMIndisponible(RuntimeError):
    """Le LLM n'a pas répondu à temps ou a refusé : l'appelant doit retomber sur le gabarit. `raison` est loguée."""
    def __init__(self, raison, detail=""):
        super().__init__(f"{raison}: {detail}" if detail else raison)
        self.raison = raison


_etat = {"echecs": 0, "coupe_jusqua": 0.0, "dernier_appel": 0.0}


def reinitialiser_robustesse():
    _etat.update({"echecs": 0, "coupe_jusqua": 0.0, "dernier_appel": 0.0})


def _retry_after_s(exc):
    """Durée demandée par l'API (en-tête retry-after), ou None."""
    try:
        h = getattr(getattr(exc, "response", None), "headers", None) or {}
        v = h.get("retry-after") or h.get("Retry-After")
        return float(v) if v is not None else None
    except (TypeError, ValueError):
        return None


def _est_429(exc):
    return type(exc).__name__ == "RateLimitError" or getattr(exc, "status_code", None) == 429


def _appel_groq(systeme, utilisateur, temperature, max_tokens, modele, cle):
    """Un seul appel réseau, SANS retry caché. → (texte, modèle_renvoyé_par_l_API)"""
    try:
        from langchain_groq import ChatGroq
        llm = ChatGroq(model=modele, temperature=temperature, max_tokens=max_tokens, api_key=cle,
                       timeout=TIMEOUT_S, max_retries=0)
        rep = llm.invoke([("system", systeme), ("human", utilisateur)])
        meta = getattr(rep, "response_metadata", None) or {}
        return rep.content, meta.get("model_name") or meta.get("model")
    except ImportError:
        from groq import Groq
        rep = Groq(api_key=cle, timeout=TIMEOUT_S, max_retries=0).chat.completions.create(
            model=modele, temperature=temperature, max_tokens=max_tokens,
            messages=[{"role": "system", "content": systeme}, {"role": "user", "content": utilisateur}])
        return rep.choices[0].message.content, getattr(rep, "model", None)


def appeler_llm_detail(systeme: str, utilisateur: str, temperature=0.2, max_tokens=900, modele=None):
    """→ (texte, {"modele_reponse", "duree_s", "tentatives"}). Lève LLMIndisponible (raison : coupe_circuit, rate_limit, timeout, erreur_api)."""
    import random
    import time
    cle = os.getenv("GROQ_API_KEY")
    if not cle:
        raise RuntimeError("GROQ_API_KEY absente")
    if time.monotonic() < _etat["coupe_jusqua"]:
        raise LLMIndisponible("coupe_circuit", f"LLM coupé encore {_etat['coupe_jusqua'] - time.monotonic():.0f} s")
    utilisateur = utilisateur + "\n\n/no_think"          # Qwen3 : pas de raisonnement dans la sortie
    modele = modele or MODELE
    t0 = time.monotonic()
    tentatives = 0
    while True:
        attente = _etat["dernier_appel"] + INTERVALLE_MIN_S - time.monotonic()
        if attente > 0:
            time.sleep(attente)
        tentatives += 1
        _etat["dernier_appel"] = time.monotonic()
        try:
            texte, mod_rep = _appel_groq(systeme, utilisateur, temperature, max_tokens, modele, cle)
            _etat["echecs"] = 0
            texte = re.sub(r"<think>.*?</think>", "", texte, flags=re.S).strip()
            return texte, {"modele_reponse": mod_rep, "duree_s": round(time.monotonic() - t0, 3), "tentatives": tentatives}
        except Exception as e:                                   # noqa: BLE001
            if _est_429(e) and tentatives == 1:
                ra = _retry_after_s(e)
                if ra is not None and ra <= RETRY_AFTER_MAX_S:
                    time.sleep(ra + random.uniform(0, 1.0))      # une seule attente courte, avec jitter
                    continue
            nom = type(e).__name__
            raison = "rate_limit" if _est_429(e) else ("timeout" if "Timeout" in nom or "timed out" in str(e).lower() else "erreur_api")
            _etat["echecs"] += 1
            if _etat["echecs"] >= COUPE_APRES_ECHECS:
                _etat["coupe_jusqua"] = time.monotonic() + COUPE_DUREE_S
            raise LLMIndisponible(raison, f"{nom}: {str(e)[:160]}") from e


def appeler_llm(systeme: str, utilisateur: str, temperature=0.2, max_tokens=900, modele=None) -> str:
    """Point d'entrée unique (les tests le remplacent par un faux LLM). Les métadonnées de l'appel
    (modèle réellement renvoyé par l'API, durée, tentatives) sont déposées dans `_etat["meta"]`."""
    texte, meta = appeler_llm_detail(systeme, utilisateur, temperature, max_tokens, modele)
    _etat["meta"] = meta
    return texte


def _appeler_avec_meta(systeme, utilisateur, **kw):
    """Appelle `appeler_llm` et renvoie (texte, meta). meta vide si `appeler_llm` a été remplacé (tests)."""
    _etat["meta"] = {}
    texte = appeler_llm(systeme, utilisateur, **kw)
    return texte, dict(_etat.get("meta") or {})


# ───────────────────────── Préparation du JSON pour le LLM ─────────────────────────
def alerte_pour_llm(a: dict) -> dict:
    """Version compacte de l'alerte : uniquement les faits utiles à la rédaction."""
    c = a.get("contexte", {})
    heure = a["timestamp"][11:16]
    d = {
        "evenement": a["evenement"], "niveau": a["niveau"], "camion": a["camion"],
        "camion_parle": a["camion"].replace("_", " "), "heure": heure,
        "regle": a["regle_nom"], "domaine": a["domaine"], "capteur": libelle_capteur(a["capteur"]),
        "valeur_mesuree": a["valeur_mesuree"], "unite": a["unite"], "seuil_depasse": seuil_lisible(a),
        "description_technique": a["description_technique"], "action_recommandee": a["action_recommandee"],
        "destinataires": a["destinataires"], "appel_apres_min": a.get("appel_apres_min"),
        "contexte": {
            "chauffeur": c.get("chauffeur"), "client": c.get("client"),
            "client_strategique": c.get("client_strategique"), "vitesse_kmh": c.get("vitesse_kmh"),
            "progression_pct": c.get("progression_pct"), "zone": c.get("zone"),
            "marge_livraison_min": c.get("marge_livraison_min"),
            "type_cargaison": c.get("type_cargaison"),
        },
    }
    for k in ("alerte_initiale_il_y_a_min", "duree_alerte_min", "niveau_max_atteint", "tentative_appel"):
        if k in a:
            d[k] = a[k]
    if a.get("impact"):
        i = a["impact"]
        d["impact"] = {"retard_estime_min": i["retard_estime_min"], "cout_estime_mad": i["cout_estime_mad"],
                       "exposition_max_mad": i["exposition_max_mad"], "details": i["details"]}
    return d


def _json_depuis_texte(t: str):
    deb, fin = t.find("{"), t.rfind("}")
    if deb == -1 or fin == -1:
        return None
    try:
        return json.loads(t[deb:fin + 1])
    except json.JSONDecodeError:
        return None


# ───────────────────────── Libellés lisibles (v5.1) ─────────────────────────
# Les clés techniques des capteurs (« temperature_moteur », « charge_t »…) ne doivent jamais apparaître dans un texte envoyé
# à un humain. Chaque `capteur` de rules.yaml a ici un libellé ; test_v51 vérifie qu'aucun capteur n'est oublié.
LIBELLES_CAPTEURS = {
    "temperature_moteur": "Température moteur",
    "temperature_freins": "Température des freins",
    "pression_pneus": "Pression des pneus",
    "etat_batterie": "Niveau de la batterie",
    "temperature_cargaison": "Température de la cargaison",
    "marge_livraison_min": "Marge avant l'heure limite de livraison",
    "charge_t": "Charge transportée",
    "ecart_carburant_l": "Perte de carburant inexpliquée",
    "ecart_trajet_km": "Écart avec l'itinéraire prévu",
    "vitesse": "Vitesse du camion",
    "niveaux_vibration": "Indice de vibration",
    "freins_usure_percent": "Usure des freins",
    "alertes_critiques_actives": "Alertes critiques ouvertes",
    "reouvertures_alerte": "Réouvertures de l'alerte",
}


def libelle_capteur(cle) -> str:
    """Libellé lisible d'un capteur. Capteur inconnu : la clé sans « _ » (jamais la clé technique brute)."""
    if cle in LIBELLES_CAPTEURS:
        return LIBELLES_CAPTEURS[cle]
    t = str(cle or "").replace("_", " ").strip()
    return (t[:1].upper() + t[1:]) if t else "Mesure"


def _limite_legale_t():
    """Limite légale de charge (t), lue comme le fait config_metier (LIMITE_LEGALE_T du .env, sinon 36). None si illisible."""
    try:
        import config_metier
        return float(config_metier._env("LIMITE_LEGALE_T", 36.0))
    except Exception:
        return None


_RE_LIMITE_SANS_VALEUR = re.compile(r"limite légale(?! de \d)")


def seuil_lisible(a: dict):
    """Seuil à afficher. « > limite légale » devient « > limite légale de 36 t » (valeur du .env) : un chiffre vérifiable.
    Les autres seuils sont déjà chiffrés dans rules.yaml ou n'ont pas de valeur dans l'alerte (ils restent tels quels)."""
    s = a.get("seuil_depasse")
    if not isinstance(s, str):
        return s
    lim = _limite_legale_t()
    if lim is None:
        return s
    return _RE_LIMITE_SANS_VALEUR.sub("limite légale de " + _valeur(lim, "t"), s)


# ───────────────────────── Gabarits (secours sans LLM) ─────────────────────────
def _fmt(n):
    return f"{n:,.0f}".replace(",", " ")


def nom_affiche(camion: str) -> str:
    """Nom lisible du camion pour un humain : « Volvo_FH_001 » → « Volvo FH 001 »."""
    return camion.replace("_", " ")


def _valeur(v, unite):
    """Valeur lisible : entier sans « .0 », 1 décimale sinon ; accord de « alertes » (0 ou 1 → singulier)."""
    if v is None:
        return "non précisée"
    if isinstance(v, (int, float)) and abs(v - round(v)) < 1e-9:
        txt = str(int(round(v)))
        u = unite or ""
        if u in ("alertes", "ouvertures") and abs(v) <= 1:
            u = u[:-1]
    else:
        txt = f"{v:.1f}" if isinstance(v, (int, float)) else str(v)
        u = unite or ""
    return f"{txt} {u}".strip()


def _gabarit_email(a):
    nom = nom_affiche(a["camion"])
    val = _valeur(a["valeur_mesuree"], a["unite"])
    i = a.get("impact") or {}
    heure = a["timestamp"][11:16]
    if a.get("evenement") == "RESOLU":
        # Clôture : on informe du retour à la normale. Aucune consigne d'urgence ni « action recommandée » de l'alerte.
        duree = a.get("duree_alerte_min")
        phrase = f"{a['regle_nom']} sur {nom} : situation revenue à la normale (alerte levée)."
        if duree is not None:
            phrase = phrase[:-1] + f" après {_fmt(duree)} min."
        corps = ["Bonjour,", "", phrase, "", "Données clés :",
                 f"- {libelle_capteur(a['capteur'])} : {val} (valeur actuelle)",
                 f"- Seuil de l'alerte : {seuil_lisible(a)}",
                 f"- Heure : {heure}", "",
                 "Aucune action requise pour cette alerte.", "", "TruckMind — Surveillance de flotte"]
        return {"objet": f"[INFO] {nom} — {a['regle_nom']} : alerte levée ({val})", "corps": "\n".join(corps)}
    corps = ["Bonjour,", "",
             f"{a['regle_nom']} sur {nom} ({a['evenement'].lower()}).", "", "Données clés :",
             f"- {libelle_capteur(a['capteur'])} : {val} (seuil : {seuil_lisible(a)})",
             f"- Heure : {heure}"]
    if i.get("details"):
        corps += ["", "Impact :"] + [f"- {x}" for x in i["details"][:3]]
    corps += ["", "Action recommandée :", f"- {a['action_recommandee']}"]
    if a.get("appel_apres_min"):
        corps.append(f"Sans prise en charge sous {a['appel_apres_min']} min, un appel automatique sera déclenché.")
    corps += ["", "TruckMind — Surveillance de flotte"]
    return {"objet": f"[{a['niveau']}] {nom} — {a['regle_nom']} ({val})", "corps": "\n".join(corps)}


def _gabarit_appel(a):
    t = f"Alerte critique, {nom_affiche(a['camion'])}. {a['regle_nom']} : {_valeur(a['valeur_mesuree'], a['unite'])}. "
    if a.get("evenement") == "APPEL_ESCALADE":
        t += f"L'alerte envoyée par e-mail n'est pas prise en charge depuis {round(a.get('alerte_initiale_il_y_a_min', 0))} minutes. "
        if a.get("tentative_appel", 1) >= 2:
            t += "Un premier appel est resté sans prise en charge, cet appel s'adresse au contact suivant. "
    t += a["action_recommandee"].split(";")[0].rstrip(".") + ". Appuyez sur 1 pour confirmer la prise en charge."
    return t


# ───────────────────────── Fonctions publiques ─────────────────────────
def generer_email(alerte: dict, utiliser_llm=True, modele=None, systeme=None) -> dict:
    """→ {"objet", "corps", "source": "llm" | "gabarit", "brut": texte brut du LLM}"""
    if utiliser_llm and llm_disponible():
        brut, meta = _appeler_avec_meta(systeme or SYSTEME_EMAIL, "Alerte (JSON) :\n" + json.dumps(alerte_pour_llm(alerte), ensure_ascii=False, indent=1), modele=modele)
        j = _json_depuis_texte(brut)
        if j and "objet" in j and "corps" in j:
            return {"objet": j["objet"], "corps": j["corps"], "source": "llm", "brut": brut, **meta}
        return {"objet": f"[{alerte['niveau']}] {nom_affiche(alerte['camion'])}", "corps": brut, "source": "llm (JSON invalide)", "brut": brut, **meta}
    g = _gabarit_email(alerte)
    return {**g, "source": "gabarit", "brut": ""}


def generer_appel(alerte: dict, utiliser_llm=True, modele=None, systeme=None) -> dict:
    """→ {"script", "source", "brut"}"""
    if utiliser_llm and llm_disponible():
        brut, meta = _appeler_avec_meta(systeme or SYSTEME_APPEL, "Alerte (JSON) :\n" + json.dumps(alerte_pour_llm(alerte), ensure_ascii=False, indent=1), max_tokens=300, modele=modele)
        return {"script": brut.strip().strip('"'), "source": "llm", "brut": brut, **meta}
    return {"script": _gabarit_appel(alerte), "source": "gabarit", "brut": ""}


# ───────────────────────── Contrôle qualité anti-hallucination ─────────────────────────
_NB = re.compile(r"\d{1,3}(?:[ \u202f\u00a0]\d{3})+(?:[.,]\d+)?|\d+(?:[.,]\d+)?")


def _nombres(texte):
    out = []
    for m in _NB.findall(texte):
        try:
            out.append(float(re.sub(r"[ \u202f\u00a0]", "", m).replace(",", ".")))
        except ValueError:
            pass
    return out


def _autorises(alerte):
    a = alerte_pour_llm(alerte)
    a["timestamp"] = alerte["timestamp"]
    ok = set(_nombres(json.dumps(a, ensure_ascii=False)))
    ok |= {0.0, 1.0}
    return ok


def controle_qualite(texte: str, alerte: dict, canal: str) -> dict:
    """Vérifie un texte généré. → {"ok": bool, "problemes": [...]}"""
    p = []
    low = texte.lower()
    if canal == "email":
        if "**" in texte or "#" in texte:
            p.append("Markdown détecté")
        if len(texte.split()) > 170:
            p.append(f"trop long ({len(texte.split())} mots)")
        if alerte["camion"].lower() not in low and alerte["camion"].replace("_", " ").lower() not in low:
            p.append("camion non cité")
    else:
        n = len(texte.split())
        if n > 60:
            p.append(f"script trop long ({n} mots)")
        for sym in ("°", "%", "MAD", "/", "*", "#"):
            if sym in texte:
                p.append(f"symbole non lisible à voix haute : {sym!r}")
        if "appuyez sur 1" not in low:
            p.append("confirmation 'Appuyez sur 1' absente")
    autorises = _autorises(alerte)
    inconnus = sorted({x for x in _nombres(texte)
                       if not any(abs(x - a) <= 0.51 for a in autorises)})
    if inconnus:
        p.append(f"nombres absents du JSON (à vérifier) : {inconnus}")
    return {"ok": not p, "problemes": p}
