# TruckMind v6 — Plan d'Implémentation (`PLAN_IMPLEMENTATION_V6.md`)

> **Branche unique** : `main` (aucune branche secondaire, aucun force-push, aucun reset destructif).
> **Workflow par phase** : Implémentation dans `main/` → Tests → `git status` / `git diff` → Commit ciblé → Push `origin/main` → Rapport.
> **Statut** : Phase 0 terminée — en attente de validation avant de démarrer la **Phase 1**.

---

## Vue d'ensemble des phases

| Phase | Intitulé | Livrables principaux | Critère de passage |
|---|---|---|---|
| **0** | Audit et conception détaillée | `AUDIT_V6.md`, `ARCHITECTURE_V6.md`, `PLAN_IMPLEMENTATION_V6.md` | Validation utilisateur |
| **1** | Fondations techniques | App factory Flask, `config.py`, `db.py`, `errors.py`, `validators.py`, `wsgi.py`, `requirements.txt` nettoyé, `.env.example`, base de tests `pytest` | Démarrage propre + tests santé verts |
| **2** | Reconstruction des données | `build_db_v6.py`, migrations SQL, `truckmind_v6.db` (backup préalable), répartition multi-company par `vehicule_id`, `DATABASE_SCHEMA_V6.md` | `integrity_check = ok`, `foreign_key_check = 0`, volumes validés |
| **3** | Design System et navigation | `tokens.css`, `layout.css`, `components.css`, shell SPA 13 sections, sidebar rétractable, header global, `api.js`, `state.js`, `ui.js`, `router.js` | Palette unique cohérente, responsive validé |
| **4** | Organisation et gestion de flotte | Blueprints + services + UI : Entreprises, Véhicules (CRUD, recherche, filtres, pagination, tri, fiche complète), Chauffeurs, Employés | Tests CRUD + isolation multi-company verts |
| **5** | Missions, trajets, logistique & carte | Blueprints + services + UI : Missions (machine à états), Logistique, Simulateur (`{"lat","lon"}`, 15 scénarios, reset), Carte Maroc Leaflet/OSM | Scénario mission complet + polling carte maîtrisé |
| **6** | Maintenance et notifications | Blueprints + services + UI : Maintenance prédictive/corrective, DTC, seuils, moteur décisionnel, centre notifications (`alerte_id`, filtres, badge clignotant, audio) | Tests DTC/seuils/groupement verts |
| **7** | Finance et qualité | `finance_service.py` (MAD, `real` vs `estimated`, logique `rapport_voyage._bilan`), `quality_service.py` (5D depuis `resultats.json`), vues + graphiques Chart.js | Zéro chiffre inventé, badges d'origine visibles |
| **8** | Intelligence artificielle (RAG) | `ai_service.py` (LangGraph → SQL filtré multi-company → ChromaDB → Groq), historique SQLite, erreur propre si Groq indisponible (pas de faux texte) | Tests isolation SQL + fallback erreur verts |
| **9** | Reporting PDF | `report_service.py` (service sécurisé des 20 PDF existants + génération rapports flotte/véhicule/mission/finance/maintenance/qualité) | Tests anti path-traversal + téléchargement verts |
| **10** | Finalisation, rôles, onboarding & docs | 4 rôles UI (démo `localStorage`), onboarding 5 étapes, responsive/accessibilité finale, tests E2E & non-régression, `README.md`, `API_DOCUMENTATION.md`, `TESTING.md`, `USER_GUIDE.md` | Tous les critères d'acceptation validés |

---

## Détail des livrables et tests par phase

### Phase 1 — Fondations techniques
- Nettoyage `requirements.txt` (retrait `sqlite3` et doublons) et mise à jour `.env.example` (sans secret).
- Création de `main/app/__init__.py`, `config.py`, `db.py`, `errors.py`, `schemas/validators.py`, `wsgi.py`.
- Configuration CORS restrictive (configurable via `.env`), `flask-limiter` raisonnable, headers de sécurité.
- Création `main/tests/conftest.py` (DB temporaire isolée) et `test_health.py`.
- **Commit cible** : `V6 Phase 1: Modular Flask foundations and config`

### Phase 2 — Reconstruction des données
- Backup horodaté de `main/knowledge/truck_diagnostic.db`.
- Création `main/knowledge/migrations/001_initial_v6.sql` et `main/knowledge/build_db_v6.py` (reprend la logique V9.5 avec chemins relatifs `uploads/`).
- Construction en fichier temporaire → validation `PRAGMA integrity_check` & `PRAGMA foreign_key_check` → comparaison des comptages → bascule atomique vers `truckmind_v6.db`.
- Affectation multi-company déterministe par `vehicule_id` (`atlas`, `logimaroc`, `transnord`), propagée vers `maintenance`, `trips`, `fleet_costs`. Tables `knowledge` (3 071 DTC) et `thresholds` (22) strictement universelles.
- Import des évaluations qualité réelles depuis `main/data/reference/resultats.json` et des conversations depuis `main/conversations_history.json`.
- Documentation `DATABASE_SCHEMA_V6.md`.
- **Commit cible** : `V6 Phase 2: Database v6 rebuild and multi-company segmentation`

### Phase 3 — Design System et navigation
- Unification des 3 palettes CSS existantes dans `main/static/css/tokens.css`, `layout.css`, `components.css`.
- Création du shell SPA (`templates/index.html`) avec sidebar rétractable (13 sections), header global (logo, entreprise, recherche, notifications, rôle démo, aide).
- Modules JS socles : `api.js`, `state.js`, `ui.js`, `router.js`.
- **Commit cible** : `V6 Phase 3: Unified dark design system and SPA navigation`

### Phase 4 — Organisation et gestion de flotte
- Repositories + services + routes : `organization`, `fleet`, `personnel`.
- UI : Flotte (tableau/cartes, recherche, filtres, pagination, tri, CRUD, fiche détaillée véhicule), Chauffeurs, Employés.
- Tests : `test_companies_isolation.py`, `test_fleet_crud.py`.
- **Commit cible** : `V6 Phase 4: Organization, fleet CRUD, drivers and employees`

### Phase 5 — Missions, trajets, logistique et carte du Maroc
- Repositories + services + routes : `missions`, `logistics`, `simulator` (`position: {"lat": ..., "lon": ...}`).
- Estimation centralisée de tournée (distance, durée à 60 km/h, carburant `0,30 L/km × 11 MAD/L`, risques).
- Machine à états stricte côté backend (`planifiee` → `en_attente` → `en_cours` → `terminee` / `annulee` / `en_retard`).
- UI : Missions & trajets, Logistique, Simulateur, Carte interactive Maroc (Leaflet `1.9.4` + OSM, polling pausé si onglet inactif, légende, popups, mention claire des positions simulées).
- Tests : `test_missions_workflow.py`, `test_simulator_map.py`.
- **Commit cible** : `V6 Phase 5: Missions, logistics, simulator and Morocco map`

### Phase 6 — Maintenance et notifications
- Repositories + services + routes : `maintenance`, `notifications` (préservation `/notifications`, `/api/notifications`, audio).
- Groupement par `alerte_id`, filtres (niveau, famille, période, non vues), modal détail (chaîne de décisions, `regles.raison`), actions `lue` / `traitée`, badge header clignotant sur critique non lue.
- Tests : `test_maintenance_dtc.py`, `test_notifications.py`.
- **Commit cible** : `V6 Phase 6: Predictive maintenance and enhanced notifications`

### Phase 7 — Finance et qualité
- `finance_service.py` (réutilisation `config_metier` + logique `rapport_voyage._bilan` + SQLite `fleet_costs`/`expenses`/`revenues`, distinction `real`/`estimated`/`simulated`).
- `quality_service.py` (5 dimensions réelles depuis `resultats.json` / `quality_evaluations`, taux de repli LLM→gabarit, défauts).
- `dashboard_service.py` (agrégation pilotage global : KPIs + graphiques Chart.js).
- UI : Dashboard général, Finance, Qualité.
- Tests : `test_finance_quality.py`.
- **Commit cible** : `V6 Phase 7: Dashboard, finance profitability and quality module`

### Phase 8 — Intelligence artificielle (RAG)
- `ai_service.py` (LangGraph : intent → SQL strictement filtré `company_id` → ChromaDB → Groq).
- Suppression de tout faux texte de démonstration présenté comme réponse Groq ; message d'erreur explicite si clé absente / LLM indisponible.
- Persistance historique SQLite (`conversations`/`messages`) filtrée par entreprise.
- Tests : `test_ai_fallback.py` (sans appel réseau).
- **Commit cible** : `V6 Phase 8: LangGraph RAG assistant with multi-company isolation`

### Phase 9 — Reporting PDF
- `report_service.py` : exposition sécurisée des 20 PDF existants de `main/data/reference/rapports/` (protection anti path-traversal via `realpath` + contrôle dossier autorisé) + génération de rapports flotte/véhicule/mission/finance/maintenance/qualité.
- UI : Espace Rapports (liste, filtres, aperçu, téléchargement).
- Tests : `test_reports_security.py`.
- **Commit cible** : `V6 Phase 9: Secure PDF reporting center`

### Phase 10 — Finalisation, rôles, onboarding et documentation
- Gestion des 4 rôles UI (`Maintenance`, `Logistique`, `Finance`, `Manager`) via `applyRole()` + `localStorage.truckmind_role` (mention explicite : vue démo sans authentification).
- Onboarding interactif 5 étapes (`localStorage.truckmind_onboarding_done`) réouvrable via bouton Aide.
- Tests d'intégration bout en bout (création mission → affectation → simulation → événement → notification → historique → rapport).
- Mise à jour finale : `README.md`, `API_DOCUMENTATION.md`, `TESTING.md`, `USER_GUIDE.md`.
- Vérification `git status` (`experiments/` 100 % intact, aucun secret).
- **Commit cible** : `V6 Phase 10: Roles, onboarding, E2E validation and docs`

---

## Règles de gouvernance continues
1. Ne jamais modifier, supprimer ou déplacer un fichier dans `experiments/`.
2. Ne jamais utiliser `git add .` : ajouter uniquement les fichiers vérifiés de la phase.
3. Ne jamais inventer de résultat de test ni masquer une erreur.
4. Maintenir la distinction visuelle et API entre `real`, `estimated`, `simulated` et `unavailable`.
