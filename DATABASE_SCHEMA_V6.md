# TruckMind v6 — Schéma de Base de Données (`DATABASE_SCHEMA_V6.md`)

- **Moteur** : SQLite 3 (`PRAGMA foreign_keys = ON`, `PRAGMA journal_mode = WAL`)
- **Script de construction** : `main/knowledge/build_db_v6.py`
- **Migration initiale** : `main/knowledge/migrations/001_initial_v6.sql`
- **Fichier cible** : `main/knowledge/truckmind_v6.db` (non suivi par Git)
- **Source vérifiée** : `main/knowledge/truck_diagnostic.db` (schéma V9.5 à 10 tables, identique à `experiments/knowledge/truckmind_v2.db`).

## Segmentation multi-company
- Trois entreprises de démonstration : `atlas` (Transport Atlas), `logimaroc` (LogiMaroc), `transnord` (TransNord).
- **Méthode déterministe documentée comme démo** : chaque `vehicule_id` est affecté à une seule entreprise via l'index numérique `% 3`.
- `maintenance`, `trips` et `fleet_costs` héritent strictement du `company_id` de leur `vehicule_id` (`0` fuite inter-entreprise vérifiée).
- Les tables de référence `knowledge` (3 071 codes DTC), `thresholds` (22 seuils Volvo FH/FM) et `routes` (20 itinéraires) restent **universelles**.

## Volumes vérifiés après reconstruction
| Table | Lignes | Périmètre |
|---|---:|---|
| `companies` | 3 | Référentiel démo |
| `vehicles` | 1 000 | `company_id` |
| `drivers` | 150 | `company_id` |
| `employees` | 25 | `company_id` |
| `routes` | 20 | Universel |
| `knowledge` | 3 071 | Universel |
| `thresholds` | 22 | Universel |
| `maintenance` | 3 618 | `company_id` (hérité du véhicule) |
| `maintenance_alerts` | 15 156 | Via `maintenance` |
| `trips` | 3 618 | `company_id` (hérité du véhicule) |
| `fleet_costs` | 3 618 | `company_id` (hérité du véhicule) |
| `notifications` / `notification_groups` | 30 / 30 | `company_id` |
| `quality_evaluations` | 86 | Import réel `resultats.json` |
| `reports_history` | 20 | 20 PDF existants indexés |

## Persistance des trajets simulateur
- Un trajet lancé depuis la carte/simulateur crée immédiatement une ligne `missions` (`is_simulated = 1`, statut `en_cours`) et un événement `trip_events` (`SIM_START`).
- Les colonnes additives `scenario_id`, `progress_percent`, `distance_parcourue_km`, `current_lat`, `current_lon`, `current_speed_kmh`, `remaining_eta_h`, `sensors_json` et `last_telemetry_at` sont mises à jour à chaque polling du simulateur.
- Les arrivées, arrêts et injections de scénarios sont tracés dans `trip_events` avec `source = 'simulated'`.
- Les bases existantes sont migrées sans reconstruction par `app.db.ensure_mission_live_columns()` au démarrage de l'application.
