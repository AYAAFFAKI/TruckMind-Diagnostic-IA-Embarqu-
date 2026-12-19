# TruckMind v6 — Tests & validation

## Tests automatisés v6

Commande complète :

```bash
conda run -n venvAI1 python main/tests/test_truckmind_v6.py
```

Le fichier `main/tests/test_truckmind_v6.py` contient **13 tests** exécutés contre une base SQLite temporaire isolée. La base active n'est pas modifiée et les tests n'appellent pas réellement Groq.

| Test | Périmètre |
|---|---|
| `test_01_health_and_pages` | `/health`, `/`, aliases de compatibilité `/simulator` et `/notifications` |
| `test_02_db_integrity_and_volumes` | `PRAGMA integrity_check`, clés étrangères, volumes (1 000 véhicules, 3 618 maintenances, 3 071 DTC, 22 seuils, 150 chauffeurs, 25 employés) |
| `test_03_companies_isolation` | isolation stricte `atlas` / `logimaroc` et rejet d'entreprise invalide |
| `test_04_fleet_crud` | création, doublon, isolation 404, mise à jour et suppression véhicule |
| `test_05_e2e_mission_simulator_notification_report` | mission → transitions → simulateur → notification → rapport/événements |
| `test_06_dtc_thresholds_finance_quality_dashboard` | DTC, seuils, finance MAD, qualité 5D et agrégats dashboard |
| `test_07_ai_no_fake_fallback` | sans `GROQ_API_KEY` : pas de fausse réponse IA, statut explicite |
| `test_08_reports_generation_and_path_traversal_block` | PDF réel ReportLab et blocage de `../../.env` |
| `test_09_auth_session_strict_isolation_and_chat_vehicle_ids` | sessions par rôle, isolation entreprise et contexte IA véhicule |
| `test_10_vehicle_finance_sql_multitruck_pdf_and_role_notifs` | finance véhicule, SQL, PDF multi-camions et notifications par rôle |
| `test_11_map_creates_mission_pdf_4pages_and_dtc_fallback` | création de mission carte, PDF 4 pages et fallback DTC |
| `test_12_simulator_live_mission_persisted_and_chat_context` | trajet simulateur persisté dans `missions` + `trip_events` puis visible dans le contexte SQL du Chat IA |
| `test_13_auth_logout_ui_and_finance_notification_access_regression` | retour à l'écran de connexion après logout, sortie démo, responsive header et accès Finance aux notifications |

Résultat validé : **13/13**.

## Tests hérités v5.x (référence figée)

Depuis `experiments/simulateur` :

```bash
python tests_decision.py
python tests_v51.py
python tests_qualite_v5.py --long
```

Résultats validés : **19/19**, **11/11**, **16/16**.

Remarque environnement : le `.env` local peut définir `LLM_INTERVALLE_MIN_S=10` et `LLM_COUPE_APRES_ECHECS=4` pour l'exploitation réelle. Les tests de robustesse figés attendent les valeurs par défaut (`0` et `2`). Pour reproduire exactement la validation sans modifier les fichiers protégés ni `.env` :

```bash
PYTHONIOENCODING=utf-8 python tests_decision.py
PYTHONIOENCODING=utf-8 python tests_v51.py
PYTHONIOENCODING=utf-8 LLM_INTERVALLE_MIN_S=0 LLM_COUPE_APRES_ECHECS=2 python tests_qualite_v5.py --long
```

`PYTHONIOENCODING=utf-8` est nécessaire sous Windows si la console est en cp1252, car les scripts affichent `✓` et `✗`.

## Vérifications manuelles HTTP

Serveur démarré avec `python main/wsgi.py` :

| URL | Résultat attendu |
|---|---|
| `http://localhost:5000/` | 200, SPA v6 |
| `http://localhost:5000/simulator` | 200, alias de compatibilité vers la SPA |
| `http://localhost:5000/notifications` | 200, alias de compatibilité vers la SPA |
| `http://localhost:5000/api/status` | 200, état DB/RAG/LLM |
| `http://localhost:5000/api/report` | 200, rapport HTML legacy simplifié |
| `http://localhost:5000/health` | 200 |

## Vérification manuelle du trajet simulateur → DB → Chat IA

1. Ouvrir la SPA, sélectionner la carte du Maroc.
2. Lancer un trajet (exemple validé : `V0003`, Tanger → Casablanca).
3. Pendant et après le trajet, vérifier SQLite :

```sql
SELECT id, vehicule_id, statut, is_simulated, progress_percent,
       current_lat, current_lon, distance_parcourue_km,
       current_speed_kmh, remaining_eta_h, last_telemetry_at
FROM missions
WHERE vehicule_id = 'V0003'
ORDER BY id DESC;

SELECT event_type, description, lat, lon, source
FROM trip_events
WHERE mission_id = <id_mission>
ORDER BY created_at;
```

4. Dans le Chat IA, demander : « Où est le véhicule V0003 ? »

Le contexte SQL transmis au LLM doit contenir les blocs `MISSION LIVE VÉHICULE`, `TELEMETRIE`, `CAPTEURS LIVE` et `EVENEMENT MISSION`. Exemple validé en navigateur : mission simulée terminée à Casablanca, progression `100 %`, événements `SIM_START`, `SIM_TELEMETRY_START` puis `ARRIVAL`, et réponse du chat mentionnant la position simulée.
