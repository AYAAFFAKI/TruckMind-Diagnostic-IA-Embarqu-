# TruckMind v6 — Architecture Cible (`ARCHITECTURE_V6.md`)

> **Statut** : Phase 0 — Conception détaillée (en attente de validation avant Phase 1).
> **Référence Git** : branche `main` @ `756831a` (synchronisée avec `origin/main`).
> **Espace expérimental** : `experiments/` est strictement en **lecture seule**.
> **Appuis factuels** : basé sur l'audit réel documenté dans [AUDIT_V6.md](AUDIT_V6.md).

---

## 1. Vision et principes architecturaux

TruckMind v6 transforme l'application monolithique TruckMind v5.1.1 (`main/app.py`, 1 429 lignes orientées maintenance prédictive) en une **plateforme modulaire multi-entreprises de gestion et d'exploitation du transport routier marocain** couvrant 12 modules fonctionnels :

1. Dashboard général (pilotage global)
2. Flotte (véhicules, statuts, CRUD, fiches détaillées)
3. Chauffeurs et employés
4. Missions et trajets (cycle de vie contrôlé côté backend)
5. Maintenance prédictive et corrective (DTC, seuils, risque, interventions)
6. Finance et rentabilité (MAD, réel vs estimé, coûts par famille)
7. Logistique (planification, affectations, itinéraires, retards)
8. Carte interactive du Maroc (Leaflet + OpenStreetMap, coordonnées structurées)
9. Centre de notifications (groupement `alerte_id`, traçabilité décisionnelle, audio)
10. Qualité opérationnelle (5 dimensions issues de `resultats.json` et modules d'éval)
11. Assistant IA & RAG (LangGraph → SQL filtré multi-company + ChromaDB + Groq)
12. Rapports PDF (consultation sécurisée des 20 PDF existants + génération)

### Principes directeurs
- **Backend responsable** : Flask modulaire (App Factory + Blueprints), routes minces, logique métier isolée dans `services/`, accès SQLite centralisé et paramétré.
- **Multi-company natif côté serveur** : toute requête flotte/chauffeurs/employés/missions/maintenance/finance/notifications/IA filtre sur `company_id` côté backend (`atlas`, `logimaroc`, `transnord`).
- **Honnêteté des données** : distinction explicite `real` (SQLite/sources), `estimated` (`[PLACEHOLDER]` métier / calculs paramétrés), `simulated` (simulateur / coordonnées démo), `unavailable` (donnée absente).
- **Rôles UI clairement documentés** : sélecteur `Maintenance | Logistique | Finance | Manager` stocké en `localStorage` (vue métier de démonstration, **pas** d'authentification sécurisée).
- **Zéro secret versionné** : configuration via `.env` (documentée par `.env.example`).

---

## 2. Structure de dossiers cible dans `main/`

```text
main/
├── app/
│   ├── __init__.py              # Factory create_app(config) + enregistrement blueprints, CORS, limiter, headers
│   ├── config.py                # Configuration centralisée (DB_PATH, CHROMA_DIR, LLM, coûts métier, entreprises)
│   ├── db.py                    # Connexion SQLite (WAL, foreign_keys=ON), helpers paramétrés, runner de migrations
│   ├── errors.py                # Gestion centralisée des erreurs API (JSON structuré)
│   ├── routes/                  # Routes Flask minces (Blueprints)
│   │   ├── __init__.py
│   │   ├── pages.py             # GET / (SPA), /simulator, /notifications, /health
│   │   ├── organization.py      # /api/companies, /api/roles (métadonnées vues métier)
│   │   ├── dashboard.py         # /api/dashboard/overview, /api/dashboard/charts
│   │   ├── fleet.py             # /api/vehicles (CRUD, filtres, pagination, tri), /api/fleet/* (rétrocompat)
│   │   ├── personnel.py         # /api/drivers, /api/employees
│   │   ├── missions.py          # /api/missions, /api/routes, transitions d'état contrôlées
│   │   ├── maintenance.py       # /api/maintenance, /api/dtc/<code>, /api/thresholds, /api/knowledge/search
│   │   ├── finance.py           # /api/finance/summary, /api/finance/expenses, /api/finance/revenues, /api/finance/profitability
│   │   ├── logistics.py         # /api/logistics/overview, /api/logistics/assignments, /api/logistics/delays
│   │   ├── simulator.py         # /api/simulator/start|stop|status|reset|estimate
│   │   ├── notifications.py     # /api/notifications, /read, /resolve, groupement alerte_id
│   │   ├── quality.py           # /api/quality/overview, /api/quality/evaluations
│   │   ├── ai.py                # /api/chat, /api/status, /api/history (LangGraph + SQL filtré + ChromaDB + Groq)
│   │   └── reports.py           # /api/reports, /api/reports/<name>/download, /api/report (rétrocompat)
│   ├── schemas/                 # Validation légère des entrées (sans dépendance lourde)
│   │   ├── __init__.py
│   │   └── validators.py        # Types, plages, enums statuts, transitions autorisées, anti path-traversal
│   ├── repositories/            # Requêtes SQL paramétrées par domaine
│   │   ├── __init__.py
│   │   ├── company_repo.py
│   │   ├── vehicle_repo.py
│   │   ├── personnel_repo.py
│   │   ├── mission_repo.py
│   │   ├── maintenance_repo.py
│   │   ├── finance_repo.py
│   │   ├── notification_repo.py
│   │   └── audit_repo.py
│   └── services/                # Logique métier pure (testable sans HTTP)
│       ├── __init__.py
│       ├── business_config.py   # Adapté de experiments/simulateur/config_metier.py (marqué [ESTIMATION])
│       ├── impact_service.py    # Adapté de experiments/simulateur/impact.py
│       ├── dashboard_service.py
│       ├── fleet_service.py
│       ├── personnel_service.py
│       ├── mission_service.py   # Machine à états + estimation distance/durée/carburant/risque
│       ├── maintenance_service.py
│       ├── finance_service.py   # Logique rapport_voyage._bilan / _financier + SQLite fleet_costs
│       ├── logistics_service.py
│       ├── quality_service.py   # Lecture réelle resultats.json + logique 5D
│       ├── notification_service.py  # Adapté de main/services/notification_service.py + groupement alerte_id
│       ├── simulator_service.py # Adapté avec position structurée {"lat": ..., "lon": ...} et 15 scénarios
│       ├── ai_service.py        # Pipeline LangGraph (intent → SQL multi-company → ChromaDB → Groq, sans démo trompeuse)
│       └── report_service.py    # Listing sécurisé des 20 PDF + génération rapports HTML/PDF
├── knowledge/
│   ├── migrations/              # Scripts SQL versionnés (001_initial_v6.sql, ...)
│   ├── build_db_v6.py           # Générateur reproductible basé sur V9.5 + chemins relatifs + backup + checks
│   └── truckmind_v6.db          # Base SQLite cible (reconstruite en fichier temporaire puis validée)
├── data/
│   └── reference/
│       ├── resultats.json       # Conservé intact (EXP-20261212-130111-2be427)
│       └── rapports/            # 20 rapports PDF existants conservés intacts
├── static/
│   ├── css/
│   │   ├── tokens.css           # Variables CSS globales (palette unique #0A1722 / #0E1F2F / #14293C / #F59E0B)
│   │   ├── layout.css           # Header, sidebar rétractable, responsive mobile/tablette/desktop
│   │   └── components.css       # KPI cards, tableaux, badges, modals, timeline, forms, états vides/erreurs
│   ├── js/
│   │   ├── api.js               # Client HTTP centralisé (injecte company, gestion erreurs uniformisée)
│   │   ├── state.js             # État UI (entreprise active, rôle démo, onboarding, cache)
│   │   ├── ui.js                # Helpers composants (modals, toasts, badges, formatage MAD/dates/états)
│   │   ├── router.js            # Navigation SPA entre les 13 sections + filtrage rôle
│   │   └── modules/             # Un fichier JS par module fonctionnel
│   │       ├── dashboard.js
│   │       ├── fleet.js
│   │       ├── personnel.js
│   │       ├── missions.js
│   │       ├── maintenance.js
│   │       ├── finance.js
│   │       ├── logistics.js
│   │       ├── map.js           # Leaflet + OpenStreetMap + polling intelligent
│   │       ├── notifications.js # Filtres, groupement alerte_id, audio, modal détail
│   │       ├── quality.js
│   │       ├── ai.js            # Chat IA + historique + affichage sources/erreurs LLM
│   │       ├── reports.js
│   │       ├── settings.js
│   │       └── onboarding.js    # Parcours 5 étapes + réouverture via Aide
│   └── assets/                  # icon.png, historique.png, notification.png, iphone_ringtone.mp3
├── templates/
│   └── index.html               # Shell SPA unique + partials modulaires dans templates/partials/
├── tests/                       # Tests automatisés pytest (base SQLite isolée, aucun appel Groq réel)
│   ├── conftest.py
│   ├── test_db_integrity.py
│   ├── test_companies_isolation.py
│   ├── test_fleet_crud.py
│   ├── test_missions_workflow.py
│   ├── test_maintenance_dtc.py
│   ├── test_finance_quality.py
│   ├── test_notifications.py
│   ├── test_simulator_map.py
│   ├── test_ai_fallback.py
│   └── test_reports_security.py
└── wsgi.py                      # Point d'entrée unique (exécute create_app())
```

---

## 3. Modèle de données cible (SQLite v6)

### 3.1 Entités conservées (compatibilité V9.5) et nouvelles entités

```mermaid
erDiagram
    companies ||--o{ vehicles : owns
    companies ||--o{ drivers : employs
    companies ||--o{ employees : employs
    companies ||--o{ missions : operates
    companies ||--o{ notifications : receives
    companies ||--o{ audit_logs : tracks

    vehicles ||--o{ maintenance : undergoes
    vehicles ||--o{ trips : executes
    vehicles ||--o{ missions : assigned_to
    vehicles ||--o{ fleet_costs : incurs
    vehicles ||--o{ vehicle_status_history : logs

    drivers ||--o{ trips : drives
    drivers ||--o{ missions : drives
    employees ||--o{ trips : supervises
    routes ||--o{ trips : defines
    routes ||--o{ missions : defines

    knowledge ||--o{ maintenance : explains
    thresholds ||--o{ maintenance_alerts : triggers
    maintenance ||--o{ maintenance_alerts : generates

    missions ||--o{ trip_events : records
    missions ||--o{ expenses : incurs
    missions ||--o{ revenues : generates

    notification_groups ||--o{ notifications : groups
    conversations ||--o{ messages : contains
```

### 3.2 Détail des tables clés

| Domaine | Table | Colonnes principales / Rôle | Universel vs Multi-company |
|---|---|---|---|
| **Organisation** | `companies` | `id` (`atlas`, `logimaroc`, `transnord`), `name`, `code`, `is_demo`, `created_at` | Référentiel |
| **Flotte** | `vehicles` | `vehicule_id` PK, `company_id` FK, `immatriculation`, `marque`, `modele`, `annee_fabrication`, `heures_utilisation`, `capacite_charge_t`, `categorie_age`, `facteur_age`, `valeur_achat_mad`, `valeur_actuelle_mad`, `statut_operationnel` (`disponible`/`en_mission`/`en_maintenance`/`immobilise`/`hors_service`), `kilometrage_km`, `data_origin` | `company_id` |
| **Flotte** | `vehicle_status_history` | `id`, `vehicule_id` FK, `company_id` FK, `ancien_statut`, `nouveau_statut`, `raison`, `changed_at` | `company_id` |
| **Personnel** | `drivers` | `chauffeur_id` PK, `company_id` FK, `nom`, `experience_annees`, `permis_*`, `salaire_base_mensuel_mad`, `prime_activite_mad`, `statut_disponibilite` | `company_id` |
| **Personnel** | `employees` | `employe_id` PK, `company_id` FK, `nom`, `departement`, `poste` | `company_id` |
| **Transport** | `routes` | `route_id` PK, `route_nom`, `origine`, `destination`, `distance_km`, `duree_estimee_h`, `type_itineraire` | Universel |
| **Transport** | `trips` | Historique issu de V9.5 (`trajet_id_externe`, `vehicule_id`, `company_id`, `chauffeur_id`, `employe_id`, `route_id`, `date`, `charge_reelle_t`, `carburant_estime_litres`, `cout_carburant_mad`, `revenu_estime_mad`, ...) | `company_id` |
| **Transport** | `missions` | Opérations gérées en CRUD (`id`, `company_id`, `vehicule_id`, `chauffeur_id`, `employe_id`, `route_id`, `origine`, `destination`, `distance_estimee_km`, `date_depart`, `date_arrivee_prevue`, `statut` [`planifiee`/`en_attente`/`en_cours`/`terminee`/`annulee`/`en_retard`], `type_cargaison`, `charge_t`, `client_strategique`, `cout_estime_mad`, `revenu_estime_mad`, `is_simulated`, `created_at`, `updated_at`) | `company_id` |
| **Transport** | `trip_events` | `id`, `mission_id` FK, `company_id` FK, `event_type`, `description`, `lat`, `lon`, `source` (`real`/`simulated`), `created_at` | `company_id` |
| **Maintenance** | `maintenance` | Schéma V9.5 + `company_id` FK (hérité du véhicule !), `type_maintenance` (`preventive`/`corrective`), `priorite` | `company_id` |
| **Maintenance** | `maintenance_alerts` | Schéma V9.5 (`maintenance_id` FK, `threshold_id` FK, `valeur_mesuree`, `depassement`) | Via `maintenance` |
| **Diagnostic** | `knowledge` | 3 071 codes DTC (`dtc` PK, `symptome`, `systeme`, `piece`, `gravite`) | **Universel** |
| **Diagnostic** | `thresholds` | 22 seuils Volvo FH/FM (`id`, `parametre`, `colonne_csv`, `valeur_min`, `valeur_max`, `valeur_critique`, `sens_critique`, `unite`, `lampe`, `niveau_alerte`, `action`, `source`) | **Universel** |
| **Finance** | `fleet_costs` | Schéma V9.5 + `company_id` FK (hérité du véhicule) | `company_id` |
| **Finance** | `expenses` | `id`, `company_id` FK, `vehicule_id`, `mission_id`, `categorie`, `montant_mad`, `nature` (`real`/`estimated`/`simulated`), `description`, `date` | `company_id` |
| **Finance** | `revenues` | `id`, `company_id` FK, `vehicule_id`, `mission_id`, `montant_mad`, `nature` (`real`/`estimated`/`simulated`), `description`, `date` | `company_id` |
| **Notifications** | `notification_groups` | `alerte_id` PK, `company_id` FK, `vehicule_id`, `famille`, `niveau`, `statut` (`active`/`lue`/`traitee`/`non_repondue`), `nb_emails`, `nb_appels`, `created_at`, `updated_at` | `company_id` |
| **Notifications** | `notifications` | `id`, `alerte_id` FK, `company_id` FK, `vehicule_id`, `type`, `famille`, `niveau`, `titre`, `message`, `origine`, `raison_decision`, `is_read`, `is_resolved`, `is_simulated`, `created_at` | `company_id` |
| **Qualité** | `quality_evaluations` | `id`, `run_id`, `company_id` (NULL si global), `urgence`, `clarte`, `pertinence`, `fiabilite`, `globale`, `source_texte` (`llm`/`gabarit`), `defauts_json`, `evaluated_at` | Global / `company_id` |
| **IA** | `conversations` / `messages` | Historique persisté en SQLite (importable depuis `conversations_history.json`) filtré par `company_id` | `company_id` |
| **Traçabilité** | `audit_logs` | `id`, `company_id`, `entity_type`, `entity_id`, `action`, `details_json`, `actor_role`, `created_at` | `company_id` |

### 3.3 Contraintes d'intégrité & Index clés
- `PRAGMA foreign_keys = ON` systématique sur chaque connexion.
- `PRAGMA journal_mode = WAL` pour lectures/écritures concurrentes (boucle simulateur + requêtes API).
- Index obligatoires : `vehicles(company_id, statut_operationnel)`, `maintenance(company_id, vehicule_id)`, `maintenance(score_predictif)`, `trips(company_id, vehicule_id)`, `missions(company_id, statut)`, `fleet_costs(company_id, vehicule_id)`, `notifications(company_id, alerte_id, is_read, created_at)`, `audit_logs(company_id, entity_type)`.

---

## 4. Stratégie de reconstruction des données (Phase 2)

1. **Sauvegarde préalable** : copier `main/knowledge/truck_diagnostic.db` vers un fichier backup horodaté (`*.bak`, exclu de Git).
2. **Reconstruction isolée** : `main/knowledge/build_db_v6.py` génère d'abord `truckmind_v6.tmp.db` (sans modifier `experiments/`).
3. **Sources utilisées** :
   - `uploads/codes_erreur.csv` → `knowledge` (3 071 DTC universels)
   - `uploads/truckmind_dataset_complet.csv` + logique V9.5 de `experiments/knowledge/truck_diagnostic.py` → `vehicles` (1 000), `drivers` (150), `employees` (25), `routes` (20), `maintenance` (3 618), `maintenance_alerts` (15 156), `trips` (3 618), `fleet_costs` (3 618), `thresholds` (22 universels)
   - `main/data/reference/resultats.json` → import des évaluations qualité réelles (`quality_evaluations`)
   - `main/conversations_history.json` → import initial dans `conversations`/`messages`
4. **Répartition multi-company déterministe et cohérente (DOCUMENTÉE comme démo)** :
   - Chaque véhicule `vehicule_id` est affecté à **une seule** entreprise (`atlas`, `logimaroc`, `transnord`) de façon déterministe (index numérique `% 3`).
   - Cette valeur `company_id` est **propagée** vers `maintenance`, `trips` et `fleet_costs` par jointure sur `vehicule_id`.
   - `drivers` et `employees` sont répartis de façon équilibrée par index `% 3`.
   - `knowledge`, `thresholds` et `routes` restent strictement **universels**.
5. **Validation avant bascule** :
   - `PRAGMA integrity_check` == `ok`
   - `PRAGMA foreign_key_check` == `0` erreur
   - Comparaison des comptages avant/après (3 071 DTC, 22 seuils, 1 000 véhicules, 150 chauffeurs, 25 employés, 3 618 maintenances, 3 618 trajets, 3 618 coûts, 15 156 alertes)
   - Remplacement atomique uniquement si toutes les validations passent.

---

## 5. Modules fonctionnels & API REST

Les endpoints historiques (`/api/status`, `/api/chat`, `/api/history`, `/api/fleet/stats`, `/api/fleet/alerts`, `/api/fleet/top-risk`, `/api/vehicle/<id>`, `/api/dtc/<code>`, `/api/thresholds`, `/api/knowledge/search`, `/api/simulator/*`, `/api/notifications`, `/api/report`) sont **préservés** (en délégant aux nouveaux services et en ajoutant `?company=atlas` par défaut).

Les nouvelles routes v6 suivent la convention `/api/<domaine>/...` avec réponses JSON structurées :
- Succès : `{"data": ..., "meta": {"company_id": ..., "data_origin": ...}}`
- Erreur : `{"error": {"code": ..., "message": ..., "details": ...}}`

---

## 6. Direction artistique & UI

- **Palette unique globale (`tokens.css`)** :
  - Backgrounds : `--bg-0: #0A1722`, `--bg-1: #0E1F2F`, `--bg-2: #14293C`, `--bg-3: #1A334A`, `--bg-4: #24364A`
  - Textes : `--text-0: #F8FAFC`, `--text-1: #94A3B8`, `--text-2: #FFFFFF`, `--text-3: #6B7A8D`
  - Accents : `--accent-primary: #F59E0B`, `--accent-secondary: #FBBF24`, `--accent-info: #60A5FA`, `--accent-success: #34D399`, `--accent-danger: #F87171`
- **Navigation latérale rétractable** : 13 sections regroupées logiquement (Pilotage, Opérations, Technique, Analyse, Système).
- **Header global** : Logo TruckMind, Sélecteur d'entreprise, Recherche rapide, Badge Notifications (clignotant si critique non lue), Sélecteur de rôle (démo), Bouton Aide / Onboarding.
- **États standardisés** : `loading`, `empty`, `error`, badges d'origine des données (`RÉEL`, `ESTIMATION`, `SIMULÉ`).

---

## 7. Dépendances nécessaires

| Catégorie | Packages | Remarque |
|---|---|---|
| Core | `flask`, `flask-cors`, `flask-limiter`, `python-dotenv` | Déjà présents dans `requirements.txt` |
| Data | `pandas`, `pyyaml` | Déjà présents dans `requirements.txt` |
| IA / RAG | `groq`, `langgraph`, `chromadb`, `sentence-transformers` | Optionnels au démarrage : l'app démarre et renvoie une erreur explicite si indisponibles |
| PDF | `reportlab`, `pypdf` | Vérifiés pour la génération/lecture PDF |
| Tests | `pytest` | Pour les tests automatisés (base temporaire isolée, mocks LLM) |
| Frontend CDN | Leaflet `1.9.4` + OpenStreetMap, Chart.js `4.x` | Aucune clé API requise |
| **À nettoyer dans `requirements.txt`** | Supprimer `sqlite3` (stdlib) et les doublons (`python-dotenv`, `groq`) | Bug identifié lors de l'audit Phase 0 |

---

## 8. Risques techniques et mesures de mitigation

| Risque | Impact | Mitigation |
|---|---|---|
| **Environnement Python / conda** | Certains packages (Flask, pandas, reportlab) absents du Python Anaconda base | Identifier/documenter l'environnement virtuel exact avant la Phase 1 ; éviter d'installer des packages inutiles |
| **Fragmentation multi-company** | Données d'un véhicule mélangées entre entreprises | Affectation déterministe par `vehicule_id` + propagation FK + tests `test_companies_isolation.py` |
| **ChromaDB / SentenceTransformers lourds** | Démarrage lent ou erreur en test | Chargement paresseux (lazy init) + mode dégradé explicite si LLM/Chroma absent |
| **Confusion réel vs estimé** | Risque de présenter des `[PLACEHOLDER]` comme comptabilité réelle | Champ `data_origin`/`nature` retourné par l'API et affiché en badge UI |
| **Sécurité PDF / SQL** | Path traversal ou injection SQL | `os.path.realpath` + whitelist répertoire pour les PDF ; requêtes SQL 100 % paramétrées |
| **Régression `experiments/`** | Altération de l'historique expérimental | Interdiction stricte d'écriture dans `experiments/` vérifiée via `git status` à chaque phase |
