# TruckMind v6 — Guide Utilisateur (`USER_GUIDE.md`)

## Lancement rapide
```bash
conda run -n venvAI1 python main/knowledge/build_db_v6.py
conda run -n venvAI1 python main/wsgi.py
```
Ouvrir `http://127.0.0.1:5000`.

## Premier lancement
Au premier accès, un onboarding en 5 étapes s’ouvre sans exiger de compte. Le rôle par défaut est **Maintenance** et l’entreprise par défaut **Transport Atlas** ; les deux sélecteurs du header peuvent être modifiés à tout moment. Le bouton **Connexion** est seulement optionnel pour tester les sessions serveur. Après **Déconnexion**, l'écran de connexion réapparaît directement ; le bouton “Continuer en mode démonstration” permet de revenir au mode local sans compte.

## Navigation & fonctionnalités
- **Header global** : sélecteur d'**entreprise** (`Transport Atlas`, `LogiMaroc`, `TransNord`), sélecteur de **rôle de démonstration** (`Manager`, `Maintenance`, `Logistique`, `Finance` — vue UI stockée dans `localStorage`, sans authentification), compteur de **notifications** et bouton **Aide / Onboarding**.
- **Dashboard** : vues adaptées au rôle — Maintenance (alertes/santé/qualité), Logistique (ponctualité, retards, ETA, attente), Finance (coûts, nominal vs réel, rentabilité), Manager (synthèse multi-catégories).
- **Flotte** : cartes camions cliquables (statut, route live, vitesse, ETA, score et alertes), recherche/pagination, création/suppression, modal à onglets **Télémétrie / Alertes / Destination** avec estimation puis démarrage de tournée simulée.
- **Missions** : création avec véhicule disponible, transitions contrôlées (`planifiee` → `en_cours` → `terminee`/`annulee`).
- **Carte Maroc** : Leaflet + OpenStreetMap, camions live animés et camions statiques colorés par santé (vert/orange/rouge). Pour éviter la surcharge visuelle, la vue affiche par défaut **actifs + critiques seulement** ; un filtre permet d’élargir aux véhicules à risque ou à un échantillon complet. Légende, clic véhicule et scénarios injectables — positions explicitement **simulées**.
- **Notifications** : accessibles à tous les rôles depuis la cloche ou le menu, avec filtrage métier côté serveur (par exemple carburant/surcharge/retards pour Finance), filtres par niveau/famille/période, mode non vues, groupement par alerte, détail avec mémoire, chaîne d’événements, justification et bouton “Marquer comme traitée”.
- **Maintenance & DTC** : recherche dans les 3 071 codes DTC et les 22 seuils Volvo FH/FM.
- **Finance & Qualité** : montants en MAD distinguant `real` (base SQLite) et `estimated` (référence expérimentale), et évaluations qualité 5D issues de `resultats.json`.
- **Assistant IA** : requêtes scoped sur l'entreprise active. Sans `GROQ_API_KEY` dans `.env`, un message d'indisponibilité explicite s'affiche avec le contexte SQL vérifié (aucune réponse IA fictive).
- **Rapports PDF** : accès sécurisé aux 20 PDF de référence et génération à la demande de rapports Flotte/Finance.
