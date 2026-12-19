# TruckMind v6 — Guide Utilisateur (`USER_GUIDE.md`)

## Lancement rapide
```bash
conda run -n venvAI1 python main/knowledge/build_db_v6.py
conda run -n venvAI1 python main/wsgi.py
```
Ouvrir `http://127.0.0.1:5000`.

## Navigation & fonctionnalités
- **Header global** : sélecteur d'**entreprise** (`Transport Atlas`, `LogiMaroc`, `TransNord`), sélecteur de **rôle de démonstration** (`Manager`, `Maintenance`, `Logistique`, `Finance` — vue UI stockée dans `localStorage`, sans authentification), compteur de **notifications** et bouton **Aide / Onboarding**.
- **Dashboard** : KPIs temps réel et 4 graphiques Chart.js (statut véhicules, maintenance préventive/corrective, finance MAD, qualité 5D).
- **Flotte** : recherche, filtres, pagination, création/suppression véhicule, fiche détaillée + **estimateur de tournée** paramétré.
- **Missions** : création avec véhicule disponible, transitions contrôlées (`planifiee` → `en_cours` → `terminee`/`annulee`).
- **Carte Maroc** : Leaflet + OpenStreetMap avec simulateur intégré (15 scénarios) — les positions sont explicitement signalées comme **simulées**.
- **Maintenance & DTC** : recherche dans les 3 071 codes DTC et les 22 seuils Volvo FH/FM.
- **Finance & Qualité** : montants en MAD distinguant `real` (base SQLite) et `estimated` (référence expérimentale), et évaluations qualité 5D issues de `resultats.json`.
- **Assistant IA** : requêtes scoped sur l'entreprise active. Sans `GROQ_API_KEY` dans `.env`, un message d'indisponibilité explicite s'affiche avec le contexte SQL vérifié (aucune réponse IA fictive).
- **Rapports PDF** : accès sécurisé aux 20 PDF de référence et génération à la demande de rapports Flotte/Finance.
