# TruckMind v6 — Rapport d'Audit Initial (Phase 1)

> **Date** : 2026-12-19
> **Périmètre** : Audit technique complet en lecture seule de `main/` et `experiments/` avant tout développement v6.
> **Statut** : Aucun code applicatif modifié, aucune base reconstruite, aucun fichier de `experiments/` touché, aucun commit/push effectué.

---

## 1. État Git initial

| Vérification | Résultat réel |
|---|---|
| Répertoire courant | `D:\1er_projet_de_maitenance_predicitive` |
| Branche active | `main` |
| `HEAD` | `756831a` (`v5.1.1: full 15-scenario test (Claude 7.3/10, 65 LLM) + PDF voyage redesign (paysage, 8-12 pages)`) |
| Synchronisation `main` ↔ `origin/main` | `0` commit local d'avance / `0` commit distant de retard (`git rev-list --left-right --count`) |
| Working tree | Propre (`nothing to commit, working tree clean`) |
| Autres branches présentes | `notification-branch` (`756831a`), `logisticETfinance-branch` (`3b933fa`), `master` (`193f41a`) |

Toutes les conditions Git préalables sont réunies pour démarrer la Phase 2 ultérieurement.

---

## 2. Architecture actuelle de `main/`

### 2.1 Arborescence réelle

```text
main/
├── app.py                          # Backend Flask monolithique (1 429 lignes) : RAG LangGraph, ChromaDB, API flotte/DTC, simulateur, notifications
├── conversations_history.json      # Persistance JSON de l'historique des conversations chat
├── data/
│   └── reference/
│       ├── resultats.json          # Résultats complets EXP-20261212-130111-2be427 (1,07 Mo, 20 runs, 15 scénarios, 3 groupes)
│       └── rapports/               # 20 rapports PDF paysage déjà présents (rapport_R-G1-A.pdf ... rapport_R-S15.pdf)
├── knowledge/
│   ├── setup_db.py                 # Script OBSOLÈTE (chemins OneDrive C:\Users\ayaaf\..., ancien schéma)
│   └── truck_diagnostic.db         # Base SQLite3 active (2 093 056 octets, schéma V9.5 à 10 tables)
├── services/
│   ├── __init__.py
│   ├── history_service.py          # Persistance/lecture historique camion & notifications_ram.json
│   ├── notification_service.py     # Pipeline LangGraph de notifications (44 Ko)
│   ├── notifications_ram.json      # Fichier RAM des notifications du trajet courant (2 octets = [])
│   ├── report_service.py           # Génération rapport HTML basique du trajet courant (4 Ko)
│   └── simulator_service.py        # Simulateur de trajet TruckState + SimulatorService (37 Ko)
├── static/
│   ├── style.css                   # Design system principal (34 Ko, palette cyan #00d4ff / noir #0a0c10)
│   ├── main.js                     # Logique UI principale (chat, dashboard, DTC search, onglets, historique)
│   ├── simulator.css / .js         # Styles et polling simulateur (palette slate/sky #38bdf8)
│   ├── notifications.css / .js     # Styles et polling notifications (palette slate/red #e74c3c)
│   ├── iphone_ringtone.mp3         # Audio alerte notification
│   └── icon.png, historique.png, notification.png
└── templates/
    ├── index.html                  # SPA à 5 onglets (Chat IA, Dashboard, DTC Search, Simulateur, Notifications)
    ├── simulator.html              # Page dédiée /simulator
    └── notifications.html          # Page dédiée /notifications
```

### 2.2 Routes Flask et contrats API existants

| Méthode | Route | Rôle | Statut réel |
|---|---|---|---|
| `GET` | `/` | Interface principale (`index.html`) | Opérationnelle |
| `GET` | `/simulator` | Page dédiée simulateur | Opérationnelle |
| `GET` | `/notifications` | Page dédiée notifications | Opérationnelle |
| `GET` | `/api/status` | État système (DB, ChromaDB, LLM) | Opérationnelle |
| `POST` | `/api/chat` | Pipeline LangGraph (Router → SQL + ChromaDB → LLM Groq) | Opérationnelle (mais fallback démo actif) |
| `GET` / `POST` | `/api/history` | Lecture / sauvegarde conversations JSON | Opérationnelle |
| `GET` | `/api/history/count/<int:conv_id>` | Nombre de messages par conversation | Opérationnelle |
| `GET` | `/api/fleet/stats` | Statistiques globales flotte (`maintenance`, `maintenance_alerts`, `thresholds`) | Opérationnelle (sans filtre `company`) |
| `GET` | `/api/fleet/alerts` | Alertes actives issues de `maintenance_alerts` | Opérationnelle (sans filtre `company`) |
| `GET` | `/api/fleet/top-risk` | Top N véhicules à risque (`score_max`, `niveau_risque`) | Opérationnelle (sans filtre `company`) |
| `GET` | `/api/vehicle/<vehicule_id>` | Détail d'un véhicule | Opérationnelle (sans filtre `company`) |
| `GET` | `/api/dtc/<code>` | Diagnostic d'un code DTC | Opérationnelle |
| `GET` | `/api/thresholds` | Seuils techniques Volvo FH/FM | Opérationnelle |
| `GET` | `/api/knowledge/search?q=` | Recherche dans la table `knowledge` | Opérationnelle |
| `POST` | `/api/simulator/start` | Démarre un trajet (reset RAM + mémoire) | Opérationnelle |
| `POST` | `/api/simulator/stop` | Arrête le trajet | Opérationnelle |
| `GET` | `/api/simulator/status` | Retourne `simulator.get_data()` | Opérationnelle (`position` = string `"lat=X, lon=Y"`) |
| `GET` | `/api/report` | Génère un rapport HTML depuis `notifications_ram.json` | Opérationnelle (HTML simple, pas PDF voyage) |
| `GET` | `/api/notifications` | Retourne les 20 dernières notifications RAM | Opérationnelle (sans filtre `company` ni groupement `alerte_id`) |

### 2.3 État réel des fonctionnalités dans `main/`

| Fonctionnalité | État réel | Constats factuels |
|---|---|---|
| Chat IA & RAG LangGraph | **Opérationnelle** (avec réserve) | Pipeline `StateGraph` complet (`noeud_router`, `noeud_sql`, `noeud_vector`, `noeud_skip_vector`, `noeud_analyser`, `noeud_llm`). Réserve : `_generate_demo_response` (l. 857) retourne une réponse démo si Groq échoue. |
| Dashboard | **Partielle** | Orienté uniquement score prédictif flotte (jauge, freins, paramètres moyens, top 10, entretiens, alertes par lampe). Aucune vue Finance, Logistique ou Qualité. |
| Recherche DTC | **Opérationnelle** | Connectée à `/api/knowledge/search` et `/api/dtc/<code>` sur les 3 071 codes DTC. |
| Simulateur | **Opérationnelle** | `SimulatorService` + thread de fond + 9 capteurs + destinations marocaines. `score_predictif` codé en dur à `0.0` dans `to_dict()` (l. 722). `position` sérialisée en string `"lat=X, lon=Y"` (l. 688). |
| Notifications | **Opérationnelle (basique)** | LangGraph + persistance RAM + audio MP3. Absence de filtres (niveau, famille, période), de compteur non-lues dans le header, de modal de détail, de bouton « marquer traitée » et de groupement par `alerte_id`. |
| Rapports PDF | **Présents en données de référence, non exposés** | 20 PDF existent dans `main/data/reference/rapports/`, mais aucune route Flask ne les sert. `/api/report` ne produit qu'un HTML basique. |
| Carte interactive Maroc | **Absente** | Aucun Leaflet/OpenStreetMap, aucun onglet « Carte ». |
| Cartes véhicules / prochaine tournée | **Absentes** | Seul le tableau Top 10 existe ; pas de grille de véhicules uniques ni d'estimateur de tournée. |
| Gestion des rôles | **Absente** | Aucun sélecteur de rôle ni logique `applyRole()`. |
| Multi-company | **Absente** | Aucune colonne `company_id` dans SQLite, aucun filtre `?company=` sur les endpoints API. |
| Onboarding 5 étapes | **Absent** | Aucun modal ni gestion `truckmind_onboarding_done`. |
| Palette graphique v6 | **Incohérente / ancienne** | 3 palettes différentes entre `style.css` (`#0a0c10` / `#00d4ff`), `simulator.css` (`#0f172a` / `#38bdf8`) et `notifications.css` (`rgba(15,23,42,0.7)` / `#e74c3c`). |
| Authentification / Sécurité | **Partielle** | Pas de login/JWT (hors périmètre v6). `CORS` autorise `*`, `default_limits` est excessivement large (`1000000 per day`), headers de sécurité présents. |
| Tests automatisés dans `main/` | **Absents** | Aucun script de test dans `main/`. |

---

## 3. Audit du dossier `experiments/` (lecture seule)

> Aucun fichier de `experiments/` n'a été modifié, déplacé, renommé ou supprimé.

| Composant / Emplacement | Objectif | Dépendances | Intérêt pour TruckMind v6 | Risques / Limites |
|---|---|---|---|---|
| `experiments/knowledge/truck_diagnostic.py` | Script de référence V9.5 générant `truckmind_v2.db` (10 tables avec FK) | `pandas`, `sqlite3`, `hashlib` | **Critique** : référence officielle du schéma SQLite | Chemins CSV codés en dur sur `E:\1er_projet_de_maitenance_predicitive\uploads\...` (obsolète) ; message de log erroné (« 9 tables » au lieu de 10). |
| `experiments/knowledge/truckmind_v2.db` | Base générée par la logique V9.5 | SQLite3 | **Référence de contrôle** (déjà identique à `main/knowledge/truck_diagnostic.db`) | Non modifiée, sert uniquement à la comparaison. |
| `experiments/simulateur/config_metier.py` | Paramètres métier centralisés (`ITINERAIRE`, `CONTACTS`, `PARAMS_IMPACT`, `nouvelle_mission`) | `dotenv` (optionnel) | **Très élevé** : source unique de vérité pour coûts carburant, pénalités, amendes et distances | Valeurs `[PLACEHOLDER]` à documenter comme estimations. |
| `experiments/simulateur/rapport_voyage.py` | Génération PDF paysage 8-12 pages + logique `_cout_alertes`, `_bilan`, `_carburant_nominal`, `_metriques`, `_financier` | `reportlab`, `config_metier`, `catalogue` | **Très élevé** : base exacte des calculs Finance/Logistique/Qualité du Dashboard (Chantier 2) | Dépend de la structure `resultats.json` (`runs`, `decisions`, `evenements_textes`). |
| `experiments/simulateur/impact.py` | Chiffrage financier des incidents en MAD (`cout_estime_mad`, `exposition_max_mad`) | `config_metier` | **Élevé** : réutilisable pour l'estimation des risques et tournées (Chantier 4) | Nécessite adaptation propre en service `main/services/`. |
| `experiments/simulateur/decision.py` + `rules_engine.py` + `decisions.yaml` + `rules.yaml` | Moteur décisionnel, anti-doublons, mémoire, séquençage | `pyyaml` | **Moyen à élevé** : source des champs `alerte_id`, `regles.raison`, chaîne des décisions (Chantier 5) | Ne pas remplacer brutalement `main/services/notification_service.py` sans tests de non-régression. |
| `experiments/simulateur/qualite_contexte.py` + `evaluation_notifications.py` + `rescorer_textes.py` | Score qualité 5 dimensions, détection de défauts, repli LLM→gabarit | Python stdlib / JSON | **Élevé** : alimente la section Qualité du Dashboard (Chantier 2) | Basé sur les runs de `resultats.json`. |
| `experiments/simulateur/experience_15.yaml` + `scenarios.py` + `catalogue.py` + `geo.py` | Catalogue des 15 scénarios, distances/géo | `pyyaml` | **Moyen** : utile pour métadonnées scénarios et distances | `geo.py` très court (31 lignes) ; vérifier les villes couvertes. |
| `experiments/data/` | Stockage ChromaDB existant (`chroma.sqlite3`) | `chromadb` | **Informationnel** | Ne pas écraser l'index géré par `main/`. |
| `experiments/simulateur_v5_backup/` | Sauvegarde v5 du simulateur | — | **Aucun** (archive) | Ignorer pour l'intégration. |
| `experiments/evolution/` | Jeux d'évaluation JSON du RAG PDF | — | **Faible** (référence QA) | Hors périmètre UI v6. |

---

## 4. Comparaison `main/` vs `experiments/`

| Fonctionnalité | Implémentation `main/` | Implémentation `experiments/` | Décision v6 |
|---|---|---|---|
| **RAG / LangGraph** | Complet dans `main/app.py` (SQL + ChromaDB + Groq + fallback démo) | Notebook d'éval + `experiments/data/` | **Conserver `main/`** et supprimer/encadrer le fallback démo en cas d'échec LLM |
| **Simulateur** | `main/services/simulator_service.py` (thread Flask, 9 capteurs) | `truck_sim.py` + `experience.py` (CLI/batch) | **Conserver `main/services/simulator_service.py`**, enrichir avec position structurée (`lat`/`lon`) et paramètres centralisés |
| **Moteur de décision / Notifications** | `main/services/notification_service.py` (LangGraph RAM) | `decision.py`, `rules_engine.py`, `notif_llm.py` (mémoire, `alerte_id`, `regles.raison`) | **Conserver et enrichir** `main/` avec filtres, groupement `alerte_id`, modal détail et statut traité |
| **Finance / Logistique / Coûts** | Absents de l'UI (mais `fleet_costs` et `trips` existent en DB !) | `config_metier.py`, `impact.py`, `rapport_voyage.py` (`_bilan`, `_financier`) | **Intégrer la logique métier** dans un service dédié `main/services/analytics_service.py` (ou équivalent) |
| **Qualité des textes** | Absente | `qualite_contexte.py`, `evaluation_notifications.py` + métriques dans `resultats.json` | **Lire les vraies métriques** de `main/data/reference/resultats.json` sans données fictives |
| **Rapports PDF** | `/api/report` (HTML simple) + 20 PDF statiques présents dans `main/data/reference/rapports/` | `rapport_voyage.py` | **Exposer les 20 PDF existants** via une route sécurisée (avec vérification d'existence et path traversal) |
| **Base de données** | `truck_diagnostic.db` (déjà au schéma V9.5, 10 tables, intègre) ; `setup_db.py` obsolète | `truck_diagnostic.py` (V9.5) + `truckmind_v2.db` (identique) | **Remplacer la logique de `setup_db.py`** par un générateur maintenable basé sur V9.5 avec chemins relatifs + backup + vérifications |

---

## 5. Audit spécifique de la base de données

### 5.1 Vérification factuelle des deux bases SQLite

Exécution en lecture seule de `PRAGMA integrity_check`, `PRAGMA foreign_key_check` et comptages :

| Table | `main/knowledge/truck_diagnostic.db` | `experiments/knowledge/truckmind_v2.db` | Remarques |
|---|---:|---:|---|
| Taille fichier | `2 093 056` octets | `2 093 056` octets | Identiques |
| `vehicules` | `1 000` | `1 000` | `vehicule_id` PK (V0001…) |
| `chauffeurs` | `150` | `150` | `chauffeur_id` PK |
| `employes` | `25` | `25` | Finance/Logistique (V9.5) |
| `routes` | `20` | `20` | Itinéraires Maroc |
| `knowledge` | `3 071` | `3 071` | Codes DTC **universels** |
| `thresholds` | `22` | `22` | Seuils Volvo FH/FM **universels** |
| `maintenance` | `3 618` | `3 618` | `1 000` `vehicule_id` distincts, contient `niveau_risque` & `historique_pannes` |
| `maintenance_alerts` | `15 156` | `15 156` | Lien `maintenance` ↔ `thresholds` |
| `trips` | `3 618` | `3 618` | Contient `trajet_id_externe`, `employe_id`, `cout_carburant_mad`, `revenu_estime_mad` |
| `fleet_costs` | `3 618` | `3 618` | Coûts entretien/carburant, valeur achat/actuelle, rentabilité nette |
| `PRAGMA integrity_check` | **`ok`** | **`ok`** | Intégrité parfaite |
| `PRAGMA foreign_key_check` | **`0` erreur** | **`0` erreur** | Intégrité référentielle parfaite |

### 5.2 Données sources CSV

Les deux CSV requis par `experiments/knowledge/truck_diagnostic.py` sont présents dans le workspace :
- `uploads/codes_erreur.csv`
- `uploads/truckmind_dataset_complet.csv`

En revanche :
- `experiments/knowledge/truck_diagnostic.py` pointe à tort vers `E:\1er_projet_de_maitenance_predicitive\uploads\...`.
- `main/knowledge/setup_db.py` pointe à tort vers `C:\Users\ayaaf\OneDrive\Belgeler\truck_rag_sys\uploads\...` et utilise un schéma obsolète.

### 5.3 Point d'attention critique pour le Multi-company (Chantier 7)

La table `maintenance` contient **3 618 enregistrements** mais seulement **1 000 `vehicule_id` distincts**.
- Si l'on fait `UPDATE maintenance SET company_id = ... WHERE id % 3 = ...`, un même véhicule aura des maintenances dispersées dans 3 entreprises différentes !
- **Stratégie recommandée** : affecter `company_id` de manière déterministe **par `vehicule_id`** (ex. `CAST(SUBSTR(vehicule_id, 2) AS INTEGER) % 3` ou via un mapping sur `vehicules.company_id` propagé vers `maintenance`), afin qu'un véhicule appartienne à **une seule entreprise**. Les tables `knowledge` (3 071 DTC) et `thresholds` (22 seuils) restent strictement universelles.

### 5.4 Stratégie de reconstruction fiable (pour Phase 2)

1. Créer une sauvegarde horodatée de `main/knowledge/truck_diagnostic.db` (non commitée si ignorée par `.gitignore`).
2. Adapter la logique V9.5 dans `main/knowledge/setup_db.py` avec des chemins relatifs dynamiques (`PROJECT_ROOT/uploads/...`), gestion `--force` et `PRAGMA foreign_keys = ON`.
3. Ne jamais modifier `experiments/knowledge/truck_diagnostic.py`.
4. Régénérer la base dans un fichier temporaire, exécuter `PRAGMA integrity_check`, `PRAGMA foreign_key_check`, et comparer les comptages des 10 tables avec `truckmind_v2.db`.
5. Vérifier la compatibilité des requêtes de `main/app.py` (`/api/fleet/stats`, `/api/fleet/top-risk`, `/api/vehicle/<id>`, `/api/dtc/<code>`, `/api/thresholds`, RAG SQL).

---

## 6. Matrice d'intégration des 9 chantiers v6

| # | Chantier | État actuel `main/` | Sources `experiments/` | Fichiers principaux concernés | Dépendances | Difficulté | Risques clés |
|---|---|---|---|---|---|---|---|
| 1 | **Chat IA & RAG LangGraph** | Opérationnel (avec fallback démo `_generate_demo_response`) | `experiments/data/` (référence) | `main/app.py`, `main/static/main.js`, `main/templates/index.html` | Base SQLite + ChromaDB + `GROQ_API_KEY` | Faible | Ne pas casser `/api/chat`, `/api/status`, `/api/history` ; remplacer la réponse démo par une erreur propre si LLM indisponible |
| 2 | **Dashboard Finance, Logistique, Qualité & Flotte** | Flotte uniquement | `config_metier.py`, `rapport_voyage.py`, `main/data/reference/resultats.json` | Nouveau `main/services/analytics_service.py`, `main/app.py`, `index.html`, `main.js`, `style.css` | Chantier 9 (thème), `resultats.json` | Élevée | Ne jamais inventer de métriques si un champ manque ; distinguer clairement données DB vs données de runs |
| 3 | **Carte interactive du Maroc** | Absente | `geo.py` | `index.html`, `main.js`, `style.css`, `simulator_service.py` (exposer `lat`/`lon`) | Leaflet 1.9.4 CDN, OpenStreetMap | Moyenne | Positions des 1 000 véhicules de la flotte à étiqueter explicitement « positions de démonstration » ; éviter surcharge marqueurs |
| 4 | **Cartes véhicules & prochaine tournée** | Tableau Top 10 uniquement | `config_metier.py`, `impact.py`, 20 PDF `main/data/reference/rapports/` | `main/app.py`, `index.html`, `main.js`, `style.css`, `simulator_service.py` | Multi-company (Chantier 7) | Élevée | Ne pas confondre 3 618 maintenances avec 1 000 véhicules uniques ; sécuriser la route PDF contre path traversal |
| 5 | **Notifications améliorées** | Basique (RAM + audio) | `decision.py`, `rules_engine.py`, structure `resultats.json` | `notification_service.py`, `history_service.py`, `notifications.js`, `notifications.css`, `index.html` | Multi-company (Chantier 7) | Moyenne | Préserver `/notifications`, `/api/notifications` et l'audio ; séparer état UI (`localStorage`) et état métier |
| 6 | **Gestion des rôles** | Absente | — | `index.html`, `main.js`, `style.css` | Chantiers 2, 3, 4, 5 | Faible | Bien documenter que c'est une vue démo (`localStorage.truckmind_role`), **pas** de l'authentification |
| 7 | **Multi-company** | Absente | — | `setup_db.py`, `app.py`, `history_service.py`, `main.js`, `index.html` | Reconstruction DB (Phase 2) | Moyenne | Garantir cohérence `vehicule_id` ↔ `company_id` ; filtrer côté backend sur tous les endpoints + RAM |
| 8 | **Onboarding 5 étapes** | Absent | — | `index.html`, `main.js`, `style.css` | Chantiers 6 et 7 | Faible | Ne pas afficher de chiffres non confirmés par la base réelle (ici 3 071 DTC / 3 618 maintenances / 1 000 véhicules confirmés) |
| 9 | **Nouvelle palette sombre CSS** | 3 palettes incohérentes | — | `style.css`, `simulator.css`, `notifications.css` | Aucune (transverse, à faire tôt) | Faible | Assurer le contraste et la cohérence sur les 5 onglets, modals, tableaux, formulaires et états hover/focus |

---

## 7. Problèmes prioritaires identifiés

1. **Scripts DB obsolètes** : `main/knowledge/setup_db.py` et `experiments/knowledge/truck_diagnostic.py` contiennent des chemins absolus cassés (`C:\Users\ayaaf\...` et `E:\...`).
2. **Incohérence `requirements.txt`** : entrée invalide `sqlite3` (stdlib) et doublons (`python-dotenv`, `groq`).
3. **Fallback démo trompeur dans le chat** : `_generate_demo_response` retourne un contenu synthétique en cas d'échec LLM (contraire à l'exigence Chantier 1).
4. **Hétérogénéité CSS** : 3 feuilles de style avec des palettes différentes (`style.css`, `simulator.css`, `notifications.css`).
5. **Données `simulator_service.py`** : `position` est une string `"lat=X, lon=Y"` (peu pratique pour Leaflet) et `score_predictif` est figé à `0.0`.
6. **Sécurité API** : `CORS` ouvert à `*` et `report_service.py` minimaliste (les 20 PDF existants ne sont pas servis).
7. **Absence de filtres multi-company** et **risque de fragmentation véhicule/entreprise** si on partitionne `maintenance` naïvement par `id % 3`.

---

## 8. Plan d'exécution ordonné proposé (Phases suivantes)

Chaque phase suivra strictement : Implémentation dans `main/` → Tests → `git diff` → Commit ciblé sur `main` → Push `origin/main` → Rapport.

1. **Phase 2 — Reconstruction/alignement DB & nettoyage config** : backup DB, refonte `main/knowledge/setup_db.py` (V9.5 + chemins relatifs + support `company_id` cohérent par `vehicule_id`), nettoyage `requirements.txt`, validation `integrity_check` & `foreign_key_check`.
2. **Phase 3 — Palette graphique globale (Chantier 9)** : harmonisation des variables CSS dans `style.css`, `simulator.css`, `notifications.css` sur la palette `#0A1722` / `#0E1F2F` / `#14293C` / `#F59E0B`.
3. **Phase 4 — Chat IA & RAG LangGraph (Chantier 1)** : vérification bout en bout `/api/chat`, `/api/status`, `/api/history`, suppression/encadrement strict du fallback démo, gestion d'erreurs LLM propre.
4. **Phase 5 — Multi-company backend (Chantier 7)** : filtrage `?company=` sur `/api/fleet/stats`, `/api/fleet/alerts`, `/api/fleet/top-risk`, `/api/vehicle/<id>`, `/api/notifications`, sélecteur UI dans le header.
5. **Phase 6 — Dashboard Finance, Logistique, Qualité & Flotte (Chantier 2)** : création `main/services/analytics_service.py` (réutilisant `config_metier` / logique `rapport_voyage._bilan` + lecture réelle de `main/data/reference/resultats.json`), 4 sections KPI + graphiques Chart.js.
6. **Phase 7 — Carte interactive du Maroc (Chantier 3)** : onglet « Carte », Leaflet + OSM, exposition `lat`/`lon` dans `/api/simulator/status`, polling 2-3 s avec pause quand onglet inactif, légende et popups.
7. **Phase 8 — Cartes véhicules, estimation de tournée & PDF (Chantier 4)** : grille des 1 000 véhicules uniques (pagination/recherche), modal 3 onglets (Télémétrie, Alertes, Prochaine tournée), estimation centralisée, démarrage explicite via `/api/simulator/start`, route sécurisée pour les 20 PDF.
8. **Phase 9 — Notifications améliorées (Chantier 5)** : filtres (niveau, famille, période, non vues), compteur badge header clignotant, modal détail avec chaîne de décisions, bouton « Marquer comme traitée », groupement par `alerte_id`.
9. **Phase 10 — Rôles (Chantier 6), Onboarding (Chantier 8) & validation finale** : `applyRole()` (4 rôles), modal onboarding 5 étapes + bouton « Aide / Onboarding », tests de non-régression globaux.

---

## 9. Critères d'acceptation par chantier

- **Chantier 1 (Chat IA)** : `/api/chat`, `/api/status`, `/api/history` opérationnels ; pas de réponse fictive si le LLM échoue ; palette v6 appliquée ; vraie question technique testée.
- **Chantier 2 (Dashboard)** : 4 sections visibles (Finance, Logistique, Qualité, Flotte) ; toutes les valeurs issues de SQLite, `resultats.json` ou simulateur ; absence explicite si métrique indisponible ; comparaison nominal/réel en MAD.
- **Chantier 3 (Carte)** : onglet « Carte » avec Leaflet/OSM sans clé API ; camion simulateur animé en direct via `/api/simulator/status` ; positions flotte clairement marquées de démonstration ; légende et popups interactifs.
- **Chantier 4 (Véhicules)** : véhicules regroupés par `vehicule_id` unique (1 000 max, pas 3 618) ; modal 3 onglets ; calcul d'estimation cohérent et paramétré ; démarrage uniquement sur confirmation utilisateur ; liens PDF vérifiés existants.
- **Chantier 5 (Notifications)** : `/notifications` et `/api/notifications` conservés ; filtres niveau/famille/période/non-vues ; badge header avec clignotement critique ; modal détail ; groupement `alerte_id`.
- **Chantier 6 (Rôles)** : sélecteur header `Maintenance`, `Logistique`, `Finance`, `Manager` ; persistance `localStorage.truckmind_role` ; onglets et accents adaptés via `applyRole()` ; aucune authentification ajoutée.
- **Chantier 7 (Multi-company)** : 3 entreprises (`atlas`, `logimaroc`, `transnord`) ; filtrage backend réel sur les 5 endpoints + notifications RAM ; `knowledge` et `thresholds` universels ; commentaires `TODO` présents.
- **Chantier 8 (Onboarding)** : modal 5 étapes au 1er lancement (`truckmind_onboarding_done !== "true"`) ; volumes réels exacts (3 071 DTC, 3 618 maintenances) ; réouverture via bouton header.
- **Chantier 9 (Palette)** : variables CSS exactes appliquées dans `style.css`, `simulator.css`, `notifications.css` ; contraste vérifié sur toutes les vues et composants.
