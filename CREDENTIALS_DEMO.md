# TruckMind v6 — Comptes de démonstration (`CREDENTIALS_DEMO.md`)

> Chaque compte est strictement lié à **une seule entreprise** et **un seul rôle**.
> Après connexion, le backend Flask impose `session["company_id"]` sur toutes les requêtes API : un utilisateur de **TransNord** ne peut jamais consulter les données de **Transport Atlas** ou **LogiMaroc**.
> Les mots de passe sont stockés **hachés** (`werkzeug.security`) dans la table SQLite `users`.

## 1. Transport Atlas (`atlas`)

| Rôle | Username | Password | Accès autorisés |
|---|---|---|---|
| **Manager** | `atlas_manager` | `Atlas@2026!` | Toutes les vues + Scénarios Live |
| **Maintenance** | `atlas_maintenance` | `AtlasMnt@2026!` | Dashboard, Flotte, Carte Maroc/Simulateur, Maintenance, Notifications, Assistant IA, Rapports, Paramètres |
| **Logistique** | `atlas_logistique` | `AtlasLog@2026!` | Dashboard, Flotte, Chauffeurs, Missions, Logistique, Carte Maroc, Notifications, Assistant IA, Rapports, Paramètres |
| **Finance** | `atlas_finance` | `AtlasFin@2026!` | Dashboard, Finance, Notifications financières, Rapports, Assistant IA, Paramètres |

## 2. LogiMaroc (`logimaroc`)

| Rôle | Username | Password | Accès autorisés |
|---|---|---|---|
| **Manager** | `logi_manager` | `Logi@2026!` | Toutes les vues + Scénarios Live |
| **Maintenance** | `logi_maintenance` | `LogiMnt@2026!` | Dashboard, Flotte, Carte Maroc/Simulateur, Maintenance, Notifications, Assistant IA, Rapports, Paramètres |
| **Logistique** | `logi_logistique` | `LogiLog@2026!` | Dashboard, Flotte, Chauffeurs, Missions, Logistique, Carte Maroc, Notifications, Assistant IA, Rapports, Paramètres |
| **Finance** | `logi_finance` | `LogiFin@2026!` | Dashboard, Finance, Notifications financières, Rapports, Assistant IA, Paramètres |

## 3. TransNord (`transnord`)

| Rôle | Username | Password | Accès autorisés |
|---|---|---|---|
| **Manager** | `nord_manager` | `Nord@2026!` | Toutes les vues + Scénarios Live |
| **Maintenance** | `nord_maintenance` | `NordMnt@2026!` | Dashboard, Flotte, Carte Maroc/Simulateur, Maintenance, Notifications, Assistant IA, Rapports, Paramètres |
| **Logistique** | `nord_logistique` | `NordLog@2026!` | Dashboard, Flotte, Chauffeurs, Missions, Logistique, Carte Maroc, Notifications, Assistant IA, Rapports, Paramètres |
| **Finance** | `nord_finance` | `NordFin@2026!` | Dashboard, Finance, Notifications financières, Rapports, Assistant IA, Paramètres |
