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


def appeler_llm(systeme: str, utilisateur: str, temperature=0.2, max_tokens=900, modele=None) -> str:
    cle = os.getenv("GROQ_API_KEY")
    if not cle:
        raise RuntimeError("GROQ_API_KEY absente")
    utilisateur = utilisateur + "\n\n/no_think"          # Qwen3 : pas de raisonnement dans la sortie
    try:
        from langchain_groq import ChatGroq
        llm = ChatGroq(model=modele or MODELE, temperature=temperature, max_tokens=max_tokens, api_key=cle)
        texte = llm.invoke([("system", systeme), ("human", utilisateur)]).content
    except ImportError:
        from groq import Groq
        rep = Groq(api_key=cle).chat.completions.create(
            model=modele or MODELE, temperature=temperature, max_tokens=max_tokens,
            messages=[{"role": "system", "content": systeme}, {"role": "user", "content": utilisateur}])
        texte = rep.choices[0].message.content
    return re.sub(r"<think>.*?</think>", "", texte, flags=re.S).strip()


# ───────────────────────── Préparation du JSON pour le LLM ─────────────────────────
def alerte_pour_llm(a: dict) -> dict:
    """Version compacte de l'alerte : uniquement les faits utiles à la rédaction."""
    c = a.get("contexte", {})
    heure = a["timestamp"][11:16]
    d = {
        "evenement": a["evenement"], "niveau": a["niveau"], "camion": a["camion"],
        "camion_parle": a["camion"].replace("_", " "), "heure": heure,
        "regle": a["regle_nom"], "domaine": a["domaine"], "capteur": a["capteur"],
        "valeur_mesuree": a["valeur_mesuree"], "unite": a["unite"], "seuil_depasse": a["seuil_depasse"],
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


# ───────────────────────── Gabarits (secours sans LLM) ─────────────────────────
def _fmt(n):
    return f"{n:,.0f}".replace(",", " ")


def _gabarit_email(a):
    i = a.get("impact") or {}
    corps = ["Bonjour,", "",
             f"{a['regle_nom']} sur {a['camion']} ({a['evenement'].lower()}).", "", "Données clés :",
             f"- {a['capteur']} : {a['valeur_mesuree']} {a['unite']} (seuil : {a['seuil_depasse']})",
             f"- Heure : {a['timestamp'][11:16]}"]
    if i.get("details"):
        corps += ["", "Impact :"] + [f"- {x}" for x in i["details"][:3]]
    corps += ["", "Action recommandée :", f"- {a['action_recommandee']}"]
    if a.get("appel_apres_min"):
        corps.append(f"Sans prise en charge sous {a['appel_apres_min']} min, un appel automatique sera déclenché.")
    corps += ["", "TruckMind — Surveillance de flotte"]
    return {"objet": f"[{a['niveau']}] {a['camion']} — {a['regle_nom']} ({a['valeur_mesuree']} {a['unite']})",
            "corps": "\n".join(corps)}


def _gabarit_appel(a):
    t = f"Alerte critique, {a['camion'].replace('_', ' ')}. {a['regle_nom']} : {a['valeur_mesuree']} {a['unite']}. "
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
        brut = appeler_llm(systeme or SYSTEME_EMAIL, "Alerte (JSON) :\n" + json.dumps(alerte_pour_llm(alerte), ensure_ascii=False, indent=1), modele=modele)
        j = _json_depuis_texte(brut)
        if j and "objet" in j and "corps" in j:
            return {"objet": j["objet"], "corps": j["corps"], "source": "llm", "brut": brut}
        return {"objet": f"[{alerte['niveau']}] {alerte['camion']}", "corps": brut, "source": "llm (JSON invalide)", "brut": brut}
    g = _gabarit_email(alerte)
    return {**g, "source": "gabarit", "brut": ""}


def generer_appel(alerte: dict, utiliser_llm=True, modele=None, systeme=None) -> dict:
    """→ {"script", "source", "brut"}"""
    if utiliser_llm and llm_disponible():
        brut = appeler_llm(systeme or SYSTEME_APPEL, "Alerte (JSON) :\n" + json.dumps(alerte_pour_llm(alerte), ensure_ascii=False, indent=1), max_tokens=300, modele=modele)
        return {"script": brut.strip().strip('"'), "source": "llm", "brut": brut}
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
