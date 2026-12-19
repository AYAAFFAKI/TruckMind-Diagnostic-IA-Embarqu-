# TruckMind v6 — Plateforme IA de Maintenance Prédictive et Gestion de Flotte

<div align="center">

![TruckMind](https://img.shields.io/badge/TruckMind-v6-blue)
![Python](https://img.shields.io/badge/Python-3.11-green)
![Flask](https://img.shields.io/badge/Flask-3.x-red)
![SQLite](https://img.shields.io/badge/SQLite-WAL-lightgrey)
![License](https://img.shields.io/badge/License-Academic-orange)

**Diagnostic embarqué, maintenance prédictive, simulation de trajets et pilotage multi-entreprises pour camions Volvo FH/FM**

</div>

---

## Statut du projet

**Projet académique initial** développé dans le cadre d'un stage. Toute évolution postérieure au **18/07/2026** est une continuation indépendante décidée par l'auteure, en dehors du cadre académique initial.

La version actuelle est **TruckMind v6** : refonte modulaire de l'application web, avec séparation multi-entreprises, vues par rôle métier, carte du Maroc interactive, simulateur multi-camions persistant en SQLite et centre de notifications décisionnelles.

---

## Auteure

**Aya Affaki**

- École Supérieure de Technologie de Tétouan (ESTT)
- Filière Intelligence Artificielle — DUT 2025-2026
- Entreprise d'accueil du stage : **Smart Automation Technologies**

---

## Vue d'ensemble

TruckMind combine :

- une base SQLite structurée (véhicules, maintenances, seuils, missions, notifications, coûts) ;
- une recherche documentaire vectorielle ChromaDB ;
- un agent IA LangGraph interconnecté à Groq ;
- un simulateur de trajets et de capteurs ;
- une interface web monopage (SPA) sans framework frontend lourd.

L'objectif est d'aider les équipes **maintenance**, **logistique**, **finance** et **management** à anticiper les pannes, comprendre les alertes, estimer les tournées et suivre les coûts opérationnels.

---

## Fonctionnalités principales v6

### 1. Accès démo sans login obligatoire

- L'application s'ouvre directement en mode démonstration.
- Onboarding en **5 étapes** au premier lancement.
- Sélecteur de rôle : **Maintenance**, **Logistique**, **Finance**, **Manager**.
- Sélecteur d'entreprise : **Transport Atlas**, **LogiMaroc**, **TransNord**.
- Une connexion serveur reste disponible en option pour tester l'isolation stricte par session.
- Après une déconnexion explicite, l'écran de connexion réapparaît ; il reste possible de continuer en mode démonstration.

### 2. Dashboards adaptés au rôle

- **Maintenance** : alertes critiques, santé capteurs, score prédictif, qualité des textes.
- **Logistique** : missions actives, retards, ETA, attente moyenne, livraisons à l'heure (proxy documenté).
- **Finance** : coûts en MAD, nominal vs réel, amendes, pénalités, réparations, rentabilité.
- **Manager** : synthèse multi-catégories avec KPIs transverses.

### 3. Flotte sous forme de cartes camions cliquables

Chaque carte affiche notamment :

- identifiant, immatriculation, modèle et kilométrage ;
- statut opérationnel ;
- score prédictif de santé ;
- route, vitesse et ETA si le camion est réellement en mouvement ;
- badge d'alertes actives.

Le clic ouvre une fiche détaillée avec trois onglets :

1. **Télémétrie** — 9 capteurs avec seuils visuels ;
2. **Alertes** — historique et filtres par niveau ;
3. **Destination / tournée** — estimation de distance, durée, carburant, risques et coût, puis démarrage simulé de la tournée.

### 4. Carte du Maroc interactive et volontairement épurée

- Leaflet + OpenStreetMap, sans clé API.
- Camions live animés uniquement lorsqu'ils sont réellement `running`.
- Camions statiques colorés par santé : vert, orange, rouge.
- Vue par défaut limitée aux **camions actifs + critiques** afin d'éviter la surcharge visuelle.
- Filtre carte : actifs seulement, critiques seulement, actifs + à risque ou échantillon élargi.
- Popup live avec injection de scénario (Manager), rapport PDF et ouverture de la fiche camion.

### 5. Simulateur multi-camions persisté en SQLite

- 60 scénarios de simulation.
- Chaque trajet lancé crée une mission `en_cours` persistée.
- La télémétrie live est synchronisée dans `missions` et `trip_events` : progression, position, vitesse, ETA et capteurs.
- Le type de cargaison, la charge et le caractère stratégique du client sont conservés.
- Le Chat IA peut ensuite interroger ces trajets via le contexte SQL.
- La réinitialisation du simulateur ferme les missions simulées et libère correctement les véhicules.

### 6. Notifications décisionnelles

- Groupement par `alerte_id` plutôt qu'une ligne isolée par événement.
- Filtres par niveau, famille, période et notifications non vues.
- Modal de détail avec mémoire de l'alerte, chaîne d'événements, justification et extrait du dernier message.
- Marquage lu / traité persistant côté serveur.
- Filtrage métier selon le rôle actif.

### 7. Assistant IA RAG

Pipeline LangGraph :

`router → SQL scoped company → ChromaDB → analyse → Groq`

- 3 071 codes DTC et données de maintenance accessibles par SQL.
- Recherche vectorielle lazy-loaded dans les extraits documentaires.
- Historique des conversations persisté.
- Sans `GROQ_API_KEY`, l'application affiche une erreur explicite et le contexte vérifié : **aucune réponse IA fictive**.

### 8. Finance, logistique et qualité

- Indicateurs financiers en MAD distinguant `real`, `estimated`, `simulated` et `unavailable`.
- Coûts par famille : moteur, freins, pneus, batterie, surcharge, retard, chaîne du froid, carburant.
- Métriques logistiques de référence issues des runs v5.1.1, avec proxy clairement documenté lorsque la mesure exacte est indisponible.
- Qualité texte sur 5 dimensions, replis gabarit et adéquation au contexte.

### 9. Rapports PDF

- Rapports de trajet et rapports flotte générés avec ReportLab.
- Téléchargement sécurisé avec protection anti path-traversal.
- Génération automatique d'un rapport PDF à la fin d'un trajet simulé.

---

## Données et volumes actuels

Base active : `main/knowledge/truckmind_v6.db`

| Donnée | Volume |
|---|---:|
| Véhicules | 1 000 |
| Transport Atlas | 333 véhicules |
| LogiMaroc | 334 véhicules |
| TransNord | 333 véhicules |
| Enregistrements maintenance | 3 618 |
| Codes DTC / connaissances | 3 071 |
| Seuils techniques | 22 |
| Chauffeurs | 150 |
| Employés | 25 |
| Itinéraires Maroc | 20 |
| Scénarios simulateur | 60 |

Les positions de la carte et les données du simulateur sont explicitement marquées comme **simulées**. Les coûts issus des paramètres métier ou des runs de référence sont marqués **estimated**.

---

## Structure du projet

```text
.
├── main/
│   ├── app/
│   │   ├── __init__.py             # App factory Flask
│   │   ├── config.py               # Configuration centralisée
│   │   ├── db.py                   # SQLite WAL + helpers paramétrés
│   │   ├── errors.py               # Erreurs API structurées
│   │   ├── routes/
│   │   │   ├── ai_api.py           # Chat, statut IA, historique
│   │   │   ├── auth_api.py         # Sessions serveur optionnelles
│   │   │   ├── core_api.py         # Dashboard, logistique, qualité, rapports
│   │   │   ├── fleet_api.py        # Véhicules, chauffeurs, employés
│   │   │   ├── ops_api.py          # Missions, maintenance, notifications, simulateur
│   │   │   └── pages.py            # SPA + health
│   │   ├── schemas/
│   │   │   └── validators.py       # Validation entrées, company, transitions
│   │   └── services/
│   │       ├── ai_service.py       # LangGraph + SQL + ChromaDB + Groq
│   │       ├── business_config.py  # Constantes métier
│   │       ├── finance_service.py  # Finance MAD + référence v5
│   │       ├── impact_service.py   # Estimation tournées/risques
│   │       ├── logistics_service.py  # KPIs logistiques réels/référence
│   │       ├── mission_live_service.py # Persistance télémétrie missions
│   │       ├── quality_service.py  # Qualité 5D
│   │       ├── report_service.py   # PDF/HTML sécurisés
│   │       └── simulator_service.py # Simulateur multi-camions
│   ├── knowledge/
│   │   ├── build_db_v6.py          # Construction/reconstruction DB v6
│   │   ├── migrations/             # Migrations SQL
│   │   ├── truckmind_v6.db         # Base active v6
│   │   └── truck_diagnostic.db     # Base legacy / source de migration
│   ├── data/
│   │   ├── reference/              # resultats.json + rapports de référence
│   │   └── generated_reports/      # PDF générés localement
│   ├── static/
│   │   ├── css/tokens.css          # Palette sombre v6
│   │   ├── css/v6.css              # Layout et composants
│   │   └── js/v6/                  # SPA vanilla JS (api/app/icons)
│   ├── templates/v6.html           # Shell HTML de la SPA
│   ├── tests/test_truckmind_v6.py  # 13 tests automatisés v6
│   └── wsgi.py                     # Point d'entrée serveur
├── experiments/                    # Référence expérimentale figée — ne pas modifier
├── uploads/                        # Documents techniques source
├── API_DOCUMENTATION.md
├── USER_GUIDE.md
├── TESTING.md
├── DATABASE_SCHEMA_V6.md
├── CREDENTIALS_DEMO.md
├── requirements.txt
├── environment.yml
└── README.md
```

---

## Installation et lancement

### Prérequis

- Python **3.11** recommandé
- pip ou conda
- Une clé Groq uniquement si vous voulez activer les réponses LLM réelles

### Option A — environnement conda

```bash
conda env create -f environment.yml
conda activate truckmind-v6
```

Sur la machine de développement actuelle, l'environnement historique se nomme `venvAI1` :

```bash
conda run -n venvAI1 python main/wsgi.py
```

### Option B — environnement virtuel Python

```bash
python -m venv .venv
# Windows PowerShell : .venv\Scripts\Activate.ps1
# Linux/macOS      : source .venv/bin/activate
pip install -r requirements.txt
```

### Configuration `.env`

Copier le modèle puis compléter localement :

```bash
cp .env.example .env
```

Sous Windows, copier manuellement le fichier si `cp` n'est pas disponible.

Variables importantes :

```bash
GROQ_API_KEY=
LLM_MODEL=qwen/qwen3-32b
TRUCKMIND_PORT=5000
CORS_ORIGINS=http://127.0.0.1:5000,http://localhost:5000
```

`GROQ_API_KEY` peut rester vide : l'interface fonctionne, mais le Chat IA indique explicitement que le service LLM n'est pas configuré.

### Base de données

La base `main/knowledge/truckmind_v6.db` est déjà présente dans le projet. Pour la reconstruire proprement :

```bash
python main/knowledge/build_db_v6.py
```

### Lancer TruckMind

```bash
python main/wsgi.py
```

Puis ouvrir :

```text
http://127.0.0.1:5000
```

---

## Utilisation rapide

1. Laisser l'onboarding s'ouvrir au premier lancement.
2. Choisir le rôle et l'entreprise.
3. Explorer le Dashboard adapté au rôle.
4. Ouvrir **Flotte**, cliquer une carte camion, puis estimer une tournée.
5. Ouvrir **Carte Maroc**, lancer un camion et observer son avancement.
6. Vérifier dans **Notifications** les alertes critiques générées.
7. Interroger le Chat IA, par exemple :
   - « Où est le véhicule V0003 et quel est son ETA ? »
   - « Que signifie le code P0118 ? »
   - « Quelles missions sont en cours actuellement ? »
   - « Quels camions ont un risque critique de freinage ? »

Les identifiants de démonstration pour les sessions serveur optionnelles sont documentés dans `CREDENTIALS_DEMO.md`.

---

## Tests automatisés

Commande principale :

```bash
python -m unittest main.tests.test_truckmind_v6 -v
```

ou avec l'environnement conda local :

```bash
conda run -n venvAI1 python -m unittest main.tests.test_truckmind_v6 -v
```

Périmètre validé :

- intégrité SQLite et clés étrangères ;
- isolation multi-company ;
- CRUD véhicules ;
- workflow missions ;
- démarrage simulateur et persistance SQLite ;
- visibilité du trajet simulé dans le contexte SQL du Chat IA ;
- notifications par rôle ;
- finance, logistique, qualité et DTC ;
- génération PDF et blocage path-traversal ;
- comportement honnête sans clé Groq.

Dernier résultat validé : **13/13 tests OK**.

Voir `TESTING.md` pour le détail complet, y compris les tests hérités v5.x.

---

## Documentation complémentaire

| Fichier | Contenu |
|---|---|
| `USER_GUIDE.md` | Guide utilisateur de la SPA v6 |
| `API_DOCUMENTATION.md` | Endpoints REST et conventions de réponse |
| `DATABASE_SCHEMA_V6.md` | Schéma SQLite v6 |
| `TESTING.md` | Tests automatisés et vérifications manuelles |
| `ARCHITECTURE_V6.md` | Vision architecturale de la refonte |
| `CREDENTIALS_DEMO.md` | Comptes de démonstration optionnels |

---

## Sécurité et honnêteté des données

- `.env` n'est pas versionné et ne doit jamais être commité.
- Requêtes SQL paramétrées.
- Filtrage `company_id` côté serveur.
- Téléchargements PDF protégés contre les chemins relatifs malveillants.
- Rate limiting Flask-Limiter.
- Headers de sécurité HTTP.
- Les données sont étiquetées selon leur provenance :
  - `real` — base SQLite ou source vérifiable ;
  - `estimated` — calcul métier/paramètre ou extraction de référence ;
  - `simulated` — simulateur ou position de démonstration ;
  - `unavailable` — donnée absente.

Le sélecteur de rôle sans login est une facilité de démonstration. Il ne constitue pas un mécanisme de sécurité pour une mise en production réelle.

---

## Limites connues

- Les positions géographiques des camions sont simulées.
- Les coûts et risques de tournée sont des estimations paramétrées, pas des devis comptables.
- Le taux exact de livraison à l'heure à 95 % de progression n'est pas toujours disponible dans les runs figés ; un proxy documenté est affiché.
- L'authentification serveur est volontairement simple et destinée à la démonstration.

---

## Licence et utilisation

Projet développé dans un cadre académique. Pour toute réutilisation commerciale ou adaptation importante, contacter l'auteure.

---

## Remerciements

- **Smart Automation Technologies** — entreprise d'accueil du stage
- **École Supérieure de Technologie de Tétouan** — encadrement académique
- **Groq** — API LLM
- **Volvo** — documentation technique utilisée comme référence métier

---

<div align="center">

**TruckMind v6 — maintenance prédictive, décision opérationnelle et intelligence embarquée au service du transport.**

</div>
