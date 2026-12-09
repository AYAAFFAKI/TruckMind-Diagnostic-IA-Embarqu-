"""
main.py — Simulateur TruckMind v5 (FastAPI, port 8000)

Nouveautés par rapport à v4 :
  • scénarios d'incidents progressifs et multi-capteurs (scenarios.py) au lieu de tirages aléatoires indépendants
  • contexte de mission (client, échéance, valeur de la marchandise, chauffeur) dans le payload
  • moteur de règles métier branché sur le flux : /alerts, /alerts/{id}/ack
  • mode démonstration : lancement d'un incident à la demande + temps accéléré
  • nom du scénario masqué dans /data (vérité terrain séparée : /ground_truth)

Lancement :  python main.py        (ou : uvicorn main:app --port 8000)
Variables du .env (toutes facultatives) :
  SIM_PORT=8000           port du simulateur (PORT=5000 reste réservé à Flask)
  SIM_HOST=localhost
  STEP_REAL_SEC=30        durée réelle d'un step (30 s = temps réel ; 2 = démo accélérée)
  AUTO_SCENARIOS=0        1 = déclenche un incident au hasard de temps en temps
  TRUCKMIND_JSON_PATH     fichier JSON lu par l'agent / l'API Flask (défaut : data_reelle/camion_volvo.json)
"""
import asyncio
import json
import os
import random
from contextlib import asynccontextmanager

try:                                    # lit le .env du projet (dossier courant ou dossiers parents)
    from dotenv import find_dotenv, load_dotenv
    load_dotenv(find_dotenv(usecwd=True))
except ImportError:
    pass

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, StreamingResponse

from rules_engine import MoteurRegles
from scenarios import SCENARIOS
from truck_sim import STEP_SEC, TruckState

DOSSIER = os.path.dirname(os.path.abspath(__file__))
JSON_FILE_PATH = os.getenv("TRUCKMIND_JSON_PATH", os.path.join(DOSSIER, "data_reelle", "camion_volvo.json"))
WRITE_INTERVAL_SEC = 120
AUTO_SCENARIOS = os.getenv("AUTO_SCENARIOS", "0").strip() == "1"
SIM_HOST = os.getenv("SIM_HOST", "localhost")
SIM_PORT = int(os.getenv("SIM_PORT", "8000"))        # ≠ PORT (Flask)
PROBA_AUTO = 0.012            # par step, uniquement si AUTO_SCENARIOS=1 et aucun incident en cours

state = {"step_real_sec": float(os.getenv("STEP_REAL_SEC") or STEP_SEC), "ecriture_forcee": False}
sim = TruckState()
moteur = MoteurRegles()
ALERTES: list = []


def ecrire_json():
    try:
        os.makedirs(os.path.dirname(JSON_FILE_PATH), exist_ok=True)
        with open(JSON_FILE_PATH, "w", encoding="utf-8") as f:
            json.dump(sim.to_dict(), f, indent=2, ensure_ascii=False)
    except Exception as e:
        print(f"  Erreur écriture JSON : {e}")


async def boucle_simulation():
    steps_depuis_ecriture = 0
    while True:
        try:
            if sim.is_finished:
                print("✓ Trajet terminé — redémarrage dans 10 s")
                await asyncio.sleep(10)
                sim.reset_journey()
                moteur.reinitialiser(sim.truck_id)
            if AUTO_SCENARIOS and sim.scenario is None and random.random() < PROBA_AUTO:
                nom = random.choice(list(SCENARIOS))
                sim.lancer_scenario(nom)
                print(f"  [auto] scénario lancé : {nom}")
            sim.step(STEP_SEC)
            payload = sim.to_dict()
            nouveaux = moteur.evaluer(payload)
            for e in nouveaux:
                ALERTES.append(e)
                print(f"  🔔 {e['alerte_id']} {e['evenement']:<15} {e['niveau']:<8} {e['regle_nom']} "
                      f"= {e['valeur_mesuree']} {e['unite']} | canaux={e['canaux']}")
            del ALERTES[:-500]
            steps_depuis_ecriture += 1
            if nouveaux or state["ecriture_forcee"] or steps_depuis_ecriture * state["step_real_sec"] >= WRITE_INTERVAL_SEC:
                ecrire_json()
                steps_depuis_ecriture, state["ecriture_forcee"] = 0, False
        except Exception as e:
            print(f"  Erreur simulation : {e}")
            await asyncio.sleep(2)
        await asyncio.sleep(state["step_real_sec"])


@asynccontextmanager
async def lifespan(app):
    print("=" * 78)
    print("  TruckMind — Simulateur v5 (scénarios d'incidents + moteur de règles)")
    print(f"  {len(SCENARIOS)} scénarios : {', '.join(SCENARIOS)}")
    print(f"  Step réel : {state['step_real_sec']} s | auto-scénarios : {AUTO_SCENARIOS}")
    print(f"  JSON : {JSON_FILE_PATH}")
    print(f"  Lancer un incident : http://{SIM_HOST}:{SIM_PORT}/scenario/perte_refroidissement")
    print("=" * 78)
    tache = asyncio.create_task(boucle_simulation())
    yield
    tache.cancel()


app = FastAPI(title="TruckMind - Simulation du camion Volvo", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_credentials=True,
                   allow_methods=["*"], allow_headers=["*"])


@app.get("/")
async def accueil():
    index = os.path.join(DOSSIER, "index.html")
    if os.path.exists(index):
        return FileResponse(index)
    return {"service": "TruckMind simulateur", "endpoints": ["/data", "/stream", "/status", "/scenarios",
                                                              "/scenario/{nom}", "/scenario/stop", "/alerts",
                                                              "/alerts/{id}/ack", "/ground_truth", "/vitesse/{sec}", "/reset"]}


async def flux_sse():
    yield f"data: {json.dumps(sim.to_dict(), ensure_ascii=False)}\n\n"
    dernier = sim.sim_now
    while True:
        if sim.sim_now != dernier:
            dernier = sim.sim_now
            yield f"data: {json.dumps(sim.to_dict(), ensure_ascii=False)}\n\n"
        await asyncio.sleep(0.5)


@app.get("/stream")
async def stream_data():
    return StreamingResponse(flux_sse(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@app.get("/data")
async def get_data():
    return sim.to_dict()


@app.get("/status")
async def get_status():
    return {"truck_id": sim.truck_id, "status": sim.to_dict()["journey_status"], "position": sim.get_position(),
            "progress": round(sim.distance_km / 60.0 * 100, 1), "current_speed": round(sim.speed_kmh, 2),
            "load_tonnes": sim.load_tonnes, "is_finished": sim.is_finished,
            "step_real_sec": state["step_real_sec"], "alertes_total": len(ALERTES)}


# ───────────── Scénarios ─────────────
@app.get("/scenarios")
async def liste_scenarios():
    return [{"nom": k, "label": v["label"], "description": v["description"], "domaines": v["domaines"]}
            for k, v in SCENARIOS.items()]


@app.api_route("/scenario/stop", methods=["GET", "POST"])
async def stop_scenario():
    sim.arreter_scenario()
    return {"message": "Scénario arrêté"}


@app.api_route("/scenario/{nom}", methods=["GET", "POST"])
async def lancer_scenario(nom: str):
    if nom not in SCENARIOS:
        raise HTTPException(404, f"Scénario inconnu : {nom}. Disponibles : {list(SCENARIOS)}")
    moteur.reinitialiser(sim.truck_id)
    sim.lancer_scenario(nom)
    state["ecriture_forcee"] = True
    return {"message": f"Scénario lancé : {SCENARIOS[nom]['label']}", "nom": nom}


@app.get("/ground_truth")
async def ground_truth():
    """Vérité terrain (pour l'évaluation uniquement — jamais utilisée par le moteur de règles)."""
    return {"scenarios": sim.scenario_log,
            "attendu": {k: v.get("attendu", v.get("attendu_regles", [])) for k, v in SCENARIOS.items()}}


# ───────────── Alertes ─────────────
@app.get("/alerts")
async def get_alerts(niveau: str = None, limit: int = 100):
    a = [x for x in ALERTES if not niveau or x["niveau"] == niveau.upper()]
    return {"total": len(a), "alertes": a[-limit:][::-1]}


@app.post("/alerts/{alerte_id}/ack")
async def ack_alerte(alerte_id: str):
    if not moteur.acquitter(alerte_id):
        raise HTTPException(404, "Alerte introuvable ou déjà résolue")
    return {"message": f"{alerte_id} prise en charge — aucun appel ne sera déclenché"}


# ───────────── Contrôle ─────────────
@app.api_route("/vitesse/{sec}", methods=["GET", "POST"])
async def regler_vitesse(sec: float):
    """Durée réelle d'un step (30 = temps réel ; 1 à 3 = démo accélérée)."""
    state["step_real_sec"] = max(0.05, sec)
    return {"step_real_sec": state["step_real_sec"]}


@app.api_route("/reset", methods=["GET", "POST"])
async def reset_journey():
    sim.reset_journey()
    moteur.reinitialiser(sim.truck_id)
    return {"message": "Trajet redémarré"}


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main:app", host=SIM_HOST, port=SIM_PORT, reload=True)
