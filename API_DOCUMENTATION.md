# TruckMind v6 — Documentation API (`API_DOCUMENTATION.md`)

Toutes les réponses suivent l'enveloppe standard :
- Succès : `{"data": ..., "meta": {...}}`
- Erreur : `{"error": {"code": "...", "message": "...", "details": ...}}`

Le filtrage multi-company s'applique côté serveur via `?company=<atlas|logimaroc|transnord>` (défaut : `atlas`).

| Méthode | Endpoint | Description |
|---|---|---|
| `GET` | `/health` | État serveur & connexion SQLite |
| `GET` | `/api/companies` | Liste des 3 entreprises et volumes |
| `GET` | `/api/dashboard/overview` | KPIs + données graphiques du Dashboard |
| `GET` | `/api/vehicles` | Liste paginée (`?page=&per_page=&q=&statut=&sort=&order=`) |
| `POST` | `/api/vehicles` | Création véhicule |
| `GET` | `/api/vehicles/<id>` (alias `/api/vehicle/<id>`) | Détail complet véhicule |
| `PUT/PATCH` | `/api/vehicles/<id>` | Mise à jour véhicule & historique statut |
| `DELETE` | `/api/vehicles/<id>` | Suppression sécurisée (refusée si mission active) |
| `GET` | `/api/fleet/stats`, `/api/fleet/top-risk`, `/api/fleet/alerts` | Endpoints flotte rétrocompatibles filtrés `company` |
| `GET` | `/api/drivers`, `/api/employees` | Chauffeurs & employés filtrés `company` |
| `GET` | `/api/routes` | 20 itinéraires Maroc (universel) |
| `GET` / `POST` | `/api/missions` | Liste & création de mission avec estimation |
| `PATCH/POST` | `/api/missions/<id>/status` | Transition contrôlée par machine à états |
| `GET` | `/api/missions/<id>/events` | Historique d'événements de la mission |
| `GET` | `/api/logistics/overview` | Vue logistique, ETA actifs et métriques de référence v5.1.1 (proxy clairement marqué) |
| `GET` | `/api/maintenance` | Interventions prioritaires |
| `GET` | `/api/dtc/<code>`, `/api/knowledge/search?q=`, `/api/thresholds` | Base DTC & seuils universels |
| `GET` | `/api/notifications` | Liste filtrée (`niveau`, `famille`, `unread`) ; en mode démo non authentifié, `role` peut être passé en query pour reproduire le filtrage métier |
| `POST` | `/api/notifications/<id>/read`, `/resolve` | Marquage lue / traitée |
| `GET` | `/api/simulator/scenarios`, `/api/simulator/status` | Scénarios et état temps réel (`position: {lat, lon}`) |
| `POST` | `/api/simulator/estimate`, `/start`, `/stop`, `/reset` | Estimation et contrôle simulateur ; `/start` crée une mission SQLite persistée et la télémétrie live est synchronisée dans `missions`/`trip_events` |
| `GET` | `/api/finance/summary`, `/api/finance/profitability` | Finance MAD (`real` vs `estimated`) |
| `GET` | `/api/quality/overview`, `/api/quality/evaluations` | Évaluations qualité 5D réelles |
| `GET` | `/api/status`, `/api/history` | Statut IA & historique SQLite |
| `POST` | `/api/chat` | Assistant RAG sécurisé (erreur explicite si Groq absent) ; le contexte SQL inclut les missions/positions/ETA simulées persistées |
| `GET` | `/api/reports`, `/api/reports/download/<filename>` | Liste & téléchargement sécurisé PDF |
| `POST` | `/api/reports/generate` | Génération PDF réelle (`reportlab`) |
