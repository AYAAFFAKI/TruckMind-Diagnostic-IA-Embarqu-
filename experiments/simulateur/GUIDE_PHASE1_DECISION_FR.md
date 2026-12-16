# TruckMind — Guide de la Phase 1 : décision, qualité, évaluation Claude, MLflow (version v4)

**Auteure du projet :** Aya Affaki — DUT Intelligence Artificielle, ESTT Tétouan
**Contenu de ce guide :** comment le système fonctionne, les phases de développement réalisées, et une explication du code fichier par fichier.
**Dossier :** `experiments\simulateur` (branche `notification-branch`)

---

## 1. À quoi sert cette phase ?

Avant cette phase, TruckMind savait **détecter** un incident (moteur de règles sur les capteurs) et **rédiger** une notification (LLM). Il ne savait pas **décider intelligemment quoi faire** : l'action (e-mail ? appel ? les deux ? attendre ?) était portée directement par la règle de détection (`canaux`, `appel_apres_min`).

Cette phase ajoute une **couche de décision** séparée, configurable en YAML, qui choisit l'action à partir de :

- la **qualité du texte** généré (4 dimensions mesurées par le code) ;
- le **temps** (délai depuis le dernier e-mail / appel, durée d'attente) ;
- la **mémoire** de chaque alerte (actions déjà faites, réponses reçues, statut) ;
- l'**état des réponses** du destinataire ;
- les **évènements simultanés** et les **contraintes** entre actions.

Elle ajoute aussi tout ce qu'il faut pour **mesurer** : 15 scénarios sélectionnés, un JSON structuré, un prompt Markdown à envoyer à Claude, **une seule évaluation** pour toute l'expérience, et la journalisation dans **MLflow / DagsHub**.

> **Principe de base, inchangé :** le moteur de règles *décide*, le LLM *écrit seulement*. Aucune règle ne lit le nom d'un scénario.

---

## 2. Vue d'ensemble

### 2.1 Les deux couches de règles

| Couche | Fichier | Question posée | Entrées |
|---|---|---|---|
| Détection | `rules.yaml` (+ `rules_engine.py`) | « Y a-t-il un incident ? » | capteurs, mission |
| **Décision** | `decisions.yaml` (+ `decision.py`) | « Que fait-on ? » | évènement, qualité du texte, temps, mémoire, réponses |

### 2.2 Le flux de données (de bout en bout)

```
truck_sim.py (camion simulé, 1 step = 30 s simulées)
      │  télémétrie
      ▼
rules_engine.py  + rules.yaml ──► évènements : OUVERTURE / ESCALADE / APPEL_ESCALADE / RESOLU
      │
      ▼
decision.py  + decisions.yaml
      │   1. texte candidat (LLM ou gabarit) + qualité (4 dimensions)
      │   2. features (temps, mémoire, réponse, simultanéité)
      │   3. règles applicables → priorités → gagnante → action
      │   4. contraintes (un seul appel par step, intervalle minimal)
      │   5. exécution simulée + mise à jour de la mémoire + journal de la décision
      ▼
banc_essai.executer_plan()  ◄── destinataire simulé (reactif / lent / decroche_apres_appel / absent)
      │
      ▼
experience.py ──► resultats.json  +  prompt_claude.md  ──► Claude ──► évaluation (JSON collé dans le notebook)
                                   │                                         │
                                   └──────────────► MLflow / DagsHub ◄───────┘   (même run)
```

### 2.3 Les 7 actions possibles

| Code | Libellé | Quand |
|---|---|---|
| `EMAIL` | Email only | avertissement confirmé ; critique sans appel utile |
| `CALL` | Call only | appel différé arrivé à échéance (l'e-mail est resté sans réponse) |
| `EMAIL_THEN_CALL` | Email then Call | critique : e-mail maintenant, appel planifié si personne ne répond |
| `CALL_THEN_EMAIL` | Call then Email | urgence vitale : appel immédiat, e-mail comme trace écrite |
| `RETRY_CALL` | Retry Call | un appel est resté sans réponse : relance vers le contact suivant |
| `WAIT` | Wait | source pas encore confirmée : on attend et on réévalue |
| `NO_ACTION` | No Action | rien à faire (réponse reçue, doublon, alerte disparue, tableau de bord seul…) |

### 2.4 Fichiers : nouveaux, modifiés, inchangés

| Fichier | Statut | Rôle |
|---|---|---|
| `decisions.yaml` | **nouveau** | règles de décision, priorités 1–5, seuils, contraintes |
| `decision.py` | **nouveau** | qualité du texte, choix de la règle, mémoire, contraintes, exécution |
| `experience_15.yaml` | **nouveau** | les 15 scénarios et les groupes d'ordres |
| `experience.py` | **nouveau** (complété en v4) | exécution, JSON, prompt Markdown, validation, MLflow ; v4 : options `sous_ensemble` / `nom_dossier`, prompt « test réduit » ; **v5.1** : `modele_test()`, `dossier_reel()`, `enregistrer_evaluation(chemins=)` |
| `tests_decision.py` | **nouveau** | 19 vérifications |
| `tests_v51.py` | **nouveau (v5.1)** | 10 vérifications des 4 corrections v5.1 (§7quater) |
| `experience_decision.ipynb` | **nouveau** (complété en v4) | notebook : exécuter, exporter, évaluer ; v4 : cellule **4bis** (test Groq sur 3 scénarios) |
| `comparaison_G1_G3.md` | **nouveau (v4)** | comparaison A contre B de G1 et G3 (§7bis) |
| `validation_qualite_claude_TEMPLATE.md` | **nouveau (v4)** | gabarit à remplir : `code_score` contre `claude_score` (§7ter) |
| `requirements.txt`, `.env.example`, `.gitignore.suggere` | nouveaux / mis à jour | dépendances, variables MLflow |
| `banc_essai.py` | modifié (petit) | `executer_plan` accepte `decideur=` et `debut=` |
| `truck_sim.py` | modifié (petit) | phase « capteur instable » (`instable`) |
| `catalogue.py` | modifié | `instable` dans `P()`, 2 scénarios ajoutés, 2 « attendus » ajustés |
| `planificateur.py` | modifié (petit) | 2 contraintes de compatibilité (voir §4.9) |
| `rules.yaml` | modifié (1 ligne) | `R-SEC-02` : appel différé après 5 min |
| `notif_llm.py` | modifié (petit) | le gabarit d'appel respecte la règle de relance ; **v5.1** : libellés lisibles des capteurs et seuil chiffré (`libelle_capteur`, `seuil_lisible`) |
| `rules_engine.py`, `impact.py`, `config_metier.py`, `geo.py`, `main.py`, `scenarios.py` | inchangés | |

---

## 3. Les phases de développement réalisées

| Phase | Contenu | Vérification |
|---|---|---|
| A | `decisions.yaml` + `decision.py` : qualité, choix de règle, priorités, départage | tests 1–4 |
| B | Mémoire, temps, réponse, WAIT, contraintes d'actions, évènements simultanés | tests 5–8 |
| C | `experience_15.yaml` : 15 scénarios + 3 groupes (plusieurs ordres) | tests 9–10 |
| D | JSON structuré + prompt Markdown pour Claude | tests 11–12 |
| E | Notebook + cellule unique d'évaluation | test 13 |
| F | MLflow / DagsHub (expérience et évaluation dans le même run) | test 14 |
| — | Non-régression du banc d'essai existant | test 16 |
| v5.1 | 4 corrections : `MODELE_TEST` lu du `.env`, dossier de l'évaluation (archivage), libellés lisibles + seuil chiffré dans les gabarits, structure de `plan` documentée ; `tests_v51.py` | voir `CHANGELOG_v5_1.md` et §7quater |
| v5 | Qualité à 5 dimensions + plafond de défauts (`qualite_contexte.py`), gabarits de clôture corrigés, LLM robuste (429, délai, coupe-circuit), `rescorer_textes.py`, `tests_qualite_v5.py` | voir `CHANGELOG_v5.md` |
| v4 | Comparaison A contre B (§7bis) ; préparation du test Groq et de la validation de la qualité (§7ter) ; ordre de la Phase 4 figé (§9) | rejeu des chiffres, 19/19 |

---

## 4. Explication du code

### 4.1 `decisions.yaml` — les règles sont des données

Sections principales :

- `priorites` : le sens des 5 niveaux (1 = la plus haute). Documentées dans le fichier lui-même.
- `departage` : l'ordre de départage quand plusieurs règles s'appliquent.
- `sans_regle` : l'action par défaut si aucune règle ne s'applique (`NO_ACTION`, raison `aucune_regle`).
- `qualite` : poids des 4 dimensions, nombre de lectures qui confirment une source, seuil de régénération du texte.
- `seuils` : `seuil_fiabilite` (0,90), `seuil_qualite_envoi` (0,60), `anti_repetition_min` (10).
- `temps` : attente maximale (4 steps = 2 min simulées).
- `contraintes` : un seul appel par step et par camion ; 2 min minimum entre deux appels au même contact.
- `regles` : 16 règles `D-01` … `D-50`.

Une règle ressemble à ceci :

```yaml
- id: D-20
  nom: E-mail puis appel différé
  priorite: 3
  action: EMAIL_THEN_CALL
  quand: "evenement in ('OUVERTURE', 'ESCALADE') and niveau == 'CRITIQUE' and appel_differe and not appel_immediat"
  raison: "Alerte critique : e-mail tout de suite, appel automatique si personne ne prend en charge dans le délai."
```

`quand` est une expression Python évaluée sur les **features** (liste en tête du fichier). Pour ajouter ou modifier une règle, on édite ce fichier : **aucun code à toucher**.

**Les 5 priorités :**

| Priorité | Sens | Règles |
|---|---|---|
| 1 | Arrêt du suivi : réponse reçue, alerte disparue, remplacée par une escalade, appel déjà passé | D-01, D-02, D-03, D-04 |
| 2 | Urgence vitale : appel immédiat, appel différé échu, relance | D-10, D-11, D-12 |
| 3 | Critique non vital ; anti-doublon d'e-mail | D-20, D-21, D-22 |
| 4 | Avertissement : e-mail si fiable, sinon attente | D-30, D-31, D-32 |
| 5 | Informatif : résolution, tableau de bord seul | D-40, D-41, D-50 |

**Départage (déterministe, documenté) :**
1. la priorité la plus haute (le plus petit nombre) gagne ;
2. à priorité égale, la règle la plus **spécifique** gagne (plus de conditions reliées par `and`) ;
3. à égalité, l'**identifiant** le plus petit dans l'ordre alphabétique gagne.

L'ordre des règles dans le fichier **n'a aucun effet**.

### 4.2 `decision.py` — le cœur

**`charger_config()` / `controle_config()`** — lisent le YAML, compilent chaque condition, calculent la spécificité (`quand.count(" and ") + 1`), puis vérifient : identifiants uniques, priorités entre 1 et 5, actions connues, une règle `WAIT` doit déclarer ce qu'elle attend.

**`evaluer_qualite(texte, evt, canal, confirmation_n, cfg)`** — mesure un texte, **par le code**, sur 4 dimensions entre 0 et 1 :

| Dimension | Définition pratique | Mesure |
|---|---|---|
| **Urgency** | le texte exprime-t-il le niveau, l'action, l'annonce d'appel, la résolution, l'aggravation ? | fraction de marqueurs requis présents (ex. e-mail critique : niveau dans l'objet, section « Action recommandée », mention de l'appel s'il est prévu) |
| **Clarity** | format respecté et informations essentielles présentes | fraction de contrôles réussis (pas de Markdown, longueur, sections « Données clés » / « Action recommandée », signature, objet ≤ 90 caractères, valeur mesurée, impact) ; pour un appel : ≤ ~60 mots, aucun symbole illisible à voix haute, « Appuyez sur 1… » |
| **Relevance** | texte lié au camion, à la règle et à l'angle du destinataire | camion cité, règle/capteur cité, angle (maintenance : seuil/pression/… ; logistique : client/retard/… ; finance : MAD/coût/…) |
| **Source Reliability** | la source est-elle fiable ? | 50 % **ancrage** (aucun chiffre absent du JSON : −0,25 par chiffre inventé) + 50 % **confirmation** du capteur (`min(1, lectures consécutives / 3)`) |

Qualité globale = `0,30·Urgency + 0,25·Clarity + 0,20·Relevance + 0,25·Reliability` (valeurs initiales **réglables** dans `decisions.yaml`). Les détails des contrôles ratés sont gardés dans le JSON.

**`choisir(features, cfg)`** — évalue **toutes** les règles, trie les applicables par `(priorité, −spécificité, identifiant)`, et renvoie : règles appliquées avec leurs priorités, gagnante, action, raison, **règles perdantes avec la raison de leur défaite**, mode de résolution (`regle_unique`, `priorite`, `departage_specificite`, `departage_identifiant`, `aucune_regle`). Une règle qui plante n'arrête pas les autres (l'erreur est enregistrée).

**`class Decideur`** — un par rejeu ; garde la **mémoire** et les décisions en attente.

| Méthode | Rôle |
|---|---|
| `etape(evts, ts, step)` | appelée à chaque step après le moteur : réévalue les `WAIT`, décide les nouveaux évènements, applique les contraintes, exécute |
| `_nouveau` | pour un évènement : texte candidat + features + `choisir` ; si c'est une `ESCALADE`, **invalide l'ancienne réponse** (comme le moteur : une aggravation exige une nouvelle prise en charge) |
| `_reevaluer` | réévalue un `WAIT` avec la confirmation *actuelle* de la source, l'alerte a-t-elle disparu ? a-t-elle été remplacée par une escalade ? |
| `_contraintes` | un seul appel par step et par camion ; 2 min minimum entre deux appels au même contact ; une action différée est exécutée quand même après 4 steps (un critique n'est jamais bloqué indéfiniment) |
| `_executer` | génère les textes (avec régénération puis repli sur gabarit), met à jour la mémoire, écrit l'enregistrement JSON de la décision |
| `reponse(alerte_id, canal, ts, step)` | le destinataire a répondu : mémoire mise à jour, `appel_planifie` annulé, décision `NO_ACTION` (règle D-01) enregistrée |
| `finaliser()` | statuts finaux de la mémoire |

**La mémoire (une fiche par alerte)** : `nb_emails`, `nb_appels`, `dernier_email`, `dernier_appel`, `niveau_dernier_email`, `reponse` (horodatage, canal, délai), `statut` (`aucune_action`, `waiting`, `success`, `no_response`, `resolue_sans_reponse`, `non_notifiee`), `appel_planifie`, `historique` complet. Chaque décision garde un instantané **avant** et **après**.

**Boucle qualité du texte** (`_generer`) : le LLM écrit → le code mesure → si la qualité est < 0,70, on **régénère** une fois → sinon on **retombe sur le gabarit** déterministe. Toutes les tentatives (source, qualité, latence, erreur) sont tracées. Une panne de l'API ne casse rien : repli sur le gabarit, erreur enregistrée. La qualité d'un texte ne change **jamais** le niveau de gravité : un critique n'est pas ignoré parce que son texte est faible.

**Le WAIT, concrètement** : un avertissement (WARNING) n'est envoyé que si `fiabilite ≥ 0,90` — c'est-à-dire après 3 lectures consécutives qui confirment l'alerte. Avant cela, règle `D-31` : `WAIT` (avec ce qu'on attend et la prochaine réévaluation). Ensuite :
- source confirmée → l'e-mail part ;
- l'alerte disparaît → `D-02` (aucune notification) ;
- une escalade remplace l'avertissement → `D-04` (un seul message, le plus récent) ;
- délai de 4 steps dépassé → `D-32` (source jugée non confirmée).

**Les critiques ne passent jamais par `WAIT`** (sauf report de quelques steps par la contrainte d'appel exclusif).

### 4.3 `experience_15.yaml` — l'expérience

Chaque scénario porte : `id`, `scenario` (nom du catalogue), `profil` du destinataire, `seed`, `objectif`, `couverture` (étiquettes), `comportement_attendu` (**description qualitative** donnée à Claude, pas une assertion automatique). Les `groupes` combinent plusieurs scénarios avec **plusieurs ordres** pour mesurer l'effet de l'ordre. **Ajouter un scénario = ajouter un bloc** (il doit exister dans le catalogue).

**Les 15 scénarios**

| ID | Scénario du catalogue | Profil du destinataire | Couverture |
|---|---|---|---|
| S01 | `surcharge__moderee` | reactif | aucune_action, urgence_basse |
| S02 | `carburant__moderee` | reactif | email_seul, attente, urgence_basse |
| S03 | `retard__critique_standard` | reactif | email_seul, contexte_client, sensibilite_temps |
| S04 | `retard__critique_strategique` | absent | email_puis_appel, non_reponse, relance, contexte_client, sensibilite_temps, urgence_haute |
| S05 | `moteur__extreme_rapide` | reactif | appel_immediat, urgence_haute |
| S06 | `securite__detournement_valeur_haute` | decroche_apres_appel | appel_immediat, reponse_tardive, contexte_client, urgence_haute |
| S07 | `securite__arret_non_prevu` | reactif | email_puis_appel, memoire, sensibilite_temps |
| S08 | `moteur__critique_prolonge` | lent | email_puis_appel, reponse_tardive, non_reponse, urgence_haute |
| S09 | `moteur__oscillant` | absent | memoire, relance, non_reponse, urgence_haute |
| S10 | `moteur__capteur_instable` | reactif | attente, aucune_action, fiabilite_faible, memoire |
| S11 | `surcharge__legale` | reactif | email_seul, urgence_haute, contexte_client |
| S12 | `froid__derive_legere` | reactif | email_seul, attente, sensibilite_temps, urgence_basse |
| S13 | `froid__panne_groupe_froid` | absent | simultane, contrainte, non_reponse, relance, sensibilite_temps, urgence_haute |
| S14 | `pneus__eclatement` | absent | simultane, appel_immediat, memoire, urgence_haute |
| S15 | `carburant__forte` | lent | email_puis_appel, reponse_tardive, memoire, sensibilite_temps |

**Les groupes (plusieurs scénarios sur un seul trajet)**

| Groupe | Mode | Ordre(s) | Profil | Objectif |
|---|---|---|---|---|
| G1 | sequence | S10 → S02 → S11 ; S11 → S02 → S10 | reactif | Effet de l'ordre : un capteur instable avant ou après des alertes fiables change-t-il le traitement ? |
| G2 | chevauchement | S08 → S15 | absent | Deux alertes critiques en même temps : priorités, appel exclusif par step, corrélation, relances. |
| G3 | sequence | S09 → S15 ; S15 → S09 | lent | Récidive moteur avant ou après une perte de carburant : la mémoire d'une alerte influence-t-elle l'autre ? |

Couverture des 16 dimensions (e-mail seul, appel immédiat, e-mail puis appel, non-réponse, relance, attente, aucune action, réponse tardive, simultané, contrainte, mémoire, sensibilité au temps, fiabilité faible, urgence haute/basse, contexte client) : `controle_experience()` **refuse** la configuration si une dimension n'est couverte par aucun scénario.

### 4.4 `experience.py`

| Fonction | Rôle |
|---|---|
| `charger_experience`, `controle_experience` | lecture et cohérence (15 scénarios, noms connus, profils connus, couverture complète) |
| `executer_experience(utiliser_llm, groupes, prompt_id, …)` | rejoue les 15 scénarios **seuls**, puis les groupes ; assemble le JSON |
| `_chronologie` | ordre **réel** des évènements du moteur, décisions et réponses |
| `_anomalies` | détecte : action après réponse, action dupliquée, critique sans action, attente non conclue, règle en erreur, aucune règle |
| `comparer_ordres` | pour chaque groupe à deux ordres : mêmes décisions ou non (et lesquelles diffèrent) |
| `metriques` | indicateurs chiffrés extraits des données réelles (aucune valeur inventée) |
| `valider_json` | contrôle de structure du JSON (clés, actions, priorités 1–5, qualités 0–1, WAIT décrit, NO_ACTION motivé) |
| `donnees_compactes` | version réduite du JSON pour le prompt (≈ 110 Ko au lieu de ≈ 630 Ko) |
| `construire_prompt_md` | écrit le prompt Markdown pour Claude |
| `exporter` | écrit `resultats.json`, `prompt_claude.md`, copie les 3 YAML dans `configs/` |
| `valider_evaluation` / `enregistrer_evaluation` | valide **l'unique** évaluation de Claude et la sauvegarde |
| `mlflow_enregistrer` / `mlflow_enregistrer_evaluation` | journalisation MLflow, évaluation dans **le même run** |

**Options ajoutées en v4 : test réduit (`sous_ensemble`, `nom_dossier`)**

```python
ex.executer_experience(utiliser_llm=True, modele="qwen/qwen3-32b", groupes=False,
                       sous_ensemble=["S03", "S08", "S14"], nom_dossier="EXP-GROQ-TEST")
```

| Option | Effet | Valeur par défaut (comportement inchangé) |
|---|---|---|
| `sous_ensemble` | liste d'identifiants de `experience_15.yaml` : seuls ces scénarios sont rejoués, **dans cet ordre**, sans groupes. `controle_experience(cfg, sous_ensemble)` vérifie alors seulement que les identifiants existent (pas d'identifiant inconnu, vide ou en double) ; les contrôles « 15 scénarios » et « couverture complète » ne s'appliquent pas | `None` → expérience complète des 15 |
| `nom_dossier` | nom imposé du dossier de sortie (ex. `EXP-GROQ-TEST`). Si ce dossier existe déjà il est **renommé** en `<nom>__ancien_<horodatage>` : rien n'est écrasé. Le même nom sert à `enregistrer_evaluation` | `None` → dossier nommé d'après l'identifiant d'expérience |

Le comportement par défaut est inchangé : `tests_decision.py` reste à **19/19** (non modifié). Le champ `configuration.sous_ensemble` du JSON dit si l'expérience est complète (`null`) ou réduite.

**Le prompt du test réduit n'est pas celui des 15 scénarios :**

| | Prompt de l'expérience complète (15) | Prompt du test réduit (3) |
|---|---|---|
| Portée annoncée à Claude | 15 scénarios seuls + 3 groupes | N scénarios seuls, sans groupes |
| Scores de qualité du code (`q`, `qualite_*`) | visibles | **masqués** (évaluation à l'aveugle) |
| Textes inclus | appels, premier e-mail de chaque run, textes de qualité < 0,90 | **tous** les textes exécutés |
| Section « Effet de l'ordre » | présente | absente (axes sur l'ordre « sans objet ») |
| Jugement par texte | non demandé | **obligatoire** : `jugements_textes` (`run`, `decision_id`, `canal`, `jugement`, `raison`) |
| Niveaux de jugement | — | `excellent` 0,9 · `bon` 0,8 · `acceptable` 0,7 · `faible` 0,5 |

Le `decision_id` n'est unique qu'**à l'intérieur d'un run** (`DEC-0002` existe dans plusieurs runs) : toute référence à une décision doit donc citer `run` + `decision_id`.

### 4.5 Le JSON (`resultats.json`, schéma 1.0)

```
experiment_id, schema_version, cree_le, fuseau
configuration   : versions (hash des YAML), llm {actif, modele, prompt_id, hash des prompts},
                  priorites, departage, qualite, seuils, temps, contraintes, politique_escalade, regles_decision
scenarios[]     : id, scenario, profil, seed, objectif, couverture, comportement_attendu
groupes[]
runs[]          : run_id, type (separe|groupe), profil, seed, ordre, plan, debut_simule, steps,
                  chronologie[], decisions[], reponses[], memoire_finale{}, anomalies[], stats{}
comparaison_ordres[]
resume{}        : métriques
erreurs[]
```

**Structure de `runs[].plan`** (v5.1 : documentation corrigée — c'est un **dictionnaire**, pas une liste) :

```
plan : { id, mode, total_km, elements[ { instance, scenario, start_step, fin_step } ] }
```

`id` : identifiant du plan ; `mode` : `sequence` ou un mode de combinaison de `planificateur.py` ; `total_km` : longueur du trajet simulé ; `elements` : un élément par scénario placé dans le trajet (`instance` : numéro de l'occurrence, `scenario` : nom du catalogue, `start_step` / `fin_step` : fenêtre en steps de 30 s). Pour lister les scénarios d'un run : `[e["scenario"] for e in run["plan"]["elements"]]`.

Une **décision** contient : `decision_id`, `step`, `timestamp` (ISO-8601 UTC, ex. `2026-01-15T08:07:00Z`), `alerte_id`, `evenement`, `niveau`, `regle_detection`, `qualite` (4 dimensions + globale + détails), `features`, `regles` (`appliquees` avec priorité, `gagnante`, `priorite`, `resolution.mode`, `resolution.perdantes` avec raison, `raison`), `action`, `contrainte` (si une action a été différée), `actions_executees` (canal, horodatage, texte, qualité du texte, tentatives, latence, modèle, `prompt_id`), `attente` (ce qu'on attend, prochaine réévaluation), `appel_planifie`, `reevaluations`, `evenements_simultanes`, `memoire` (`avant` / `apres`), `erreurs`.

**Fuseau** : le temps est simulé ; il est traité comme **UTC** et le départ est imposé (`debut_simule`), ce qui rend deux expériences comparables.

### 4.6 Le prompt Markdown (`prompt_claude.md`)

Il contient : le rôle de Claude (se baser uniquement sur les données, citer les preuves, distinguer confirmé / hypothèse), le fonctionnement du système (couches, 7 actions, priorités, qualité, seuils), les 15 scénarios avec comportement attendu, un résumé chiffré, l'ordre des actions par run, l'effet de l'ordre, les **15 axes d'analyse** demandés, le format de réponse (analyse puis **un bloc JSON**), le barème 0–10, et les données JSON compactes.

### 4.7 L'évaluation de Claude — une seule pour toute l'expérience

Format collé dans **la cellule unique** du notebook :

```python
EVALUATION_CLAUDE = {
    "experiment_id": "…",                 # doit correspondre à l'expérience
    "score_global": 7.5,                  # 0–10 : jugement d'ensemble
    "indicateurs": {"quality": 8, "timing": 7, "sequencing": 7.5, "memory_usage": 7},
    "resume": "…", "points_forts": [], "faiblesses": [], "ameliorations_prioritaires": []
}
```

| Indicateur | Définition |
|---|---|
| `quality` | qualité des textes (4 dimensions) |
| `timing` | justesse des délais, attentes et relances |
| `sequencing` | traitement des séquences, simultanéités et de l'ordre |
| `memory_usage` | bon usage de l'état (doublons évités, suivi arrêté, récidive) |

**Pourquoi les deux ?** Le score global est pratique pour comparer deux expériences ; les 4 indicateurs montrent **où** ça progresse ou régresse dans MLflow. Le **score pondéré** (35 / 25 / 20 / 20 %) est calculé automatiquement ; un avertissement est affiché si `score_global` s'en écarte de plus de 2 points.

Dans le test réduit, le bloc JSON de Claude contient en plus `jugements_textes` (liste ; `run` et `decision_id` obligatoires, `canal` = `email` ou `appel`, `jugement` parmi les 4 niveaux). Ces jugements servent à remplir `validation_qualite_claude_TEMPLATE.md` (§7ter) ; la conversion jugement → nombre est `CONVERSION_JUGEMENT` dans `experience.py`.

**Validations** : nombres entre 0 et 10 ; 4 indicateurs présents ; `experiment_id` identique à celui de l'expérience ; **refus d'une seconde évaluation** pour la même expérience (supprimer `evaluation_claude.json` pour la remplacer).

### 4.8 MLflow / DagsHub

Un **run unique** par expérience :

| Élément | Contenu |
|---|---|
| Parameters | scénarios, groupes et ordres, profils, priorités, départage, poids de qualité, seuils, temps, contraintes, politique d'escalade, modèle et hash des prompts |
| Metrics | toutes les métriques du résumé (qualité, délais, WAIT, conflits, contraintes, anomalies…) puis `eval_score_global`, `eval_score_pondere`, `eval_quality`, `eval_timing`, `eval_sequencing`, `eval_memory_usage` |
| Tags | `experiment_id`, versions (hash) de `decisions.yaml`, `rules.yaml`, `experience_15.yaml`, modèle LLM, `evaluation_claude` (`en_attente` → `faite`) |
| Artifacts | `resultats.json`, `prompt_claude.md`, `configs/*.yaml`, `evaluation_claude.json` |

**Lien évaluation ↔ expérience :** `mlflow_run.json` (dans le dossier de l'expérience) garde le `run_id`. L'évaluation est ajoutée à **ce** run (`start_run(run_id=…)`) après vérification que le tag `experiment_id` du run correspond. Sinon : refus.

### 4.9 Modifications des fichiers existants (et pourquoi)

- **`banc_essai.executer_plan`** : paramètre `decideur` (les accusés de réception du destinataire simulé sont alors programmés d'après les actions **réellement exécutées**, pas d'après les canaux du moteur) et `debut` (départ imposé, temps reproductible). Sans ces paramètres, le comportement est celui d'avant.
- **`truck_sim.py`** : une phase peut déclarer `instable: {capteur, valeur, periode, rafale}` : `rafale` lectures aberrantes toutes les `periode` lectures (capteur peu fiable).
- **`catalogue.py`** : `P(..., instable=…)` ; deux scénarios `moteur__capteur_instable` et `pneus__capteur_instable` (vérité terrain : avertissement puis **récidive** critique avec appel différé) ; `securite__arret_non_prevu` et `securite__detournement_valeur_basse` : appel différé attendu (conséquence de `R-SEC-02`).
- **`planificateur.py`** : (1) un capteur « instable » compte comme ressource partagée de ce capteur ; (2) un scénario avec arrêt prolongé est **interdit** avec un scénario qui attend un niveau de retard de livraison précis (l'arrêt ferait perdre du temps et fausserait ce niveau). Ces deux manques ont été révélés par le banc d'essai existant (voir §7).
- **`rules.yaml`** : `R-SEC-02` (arrêt prolongé hors zone de repos) reçoit `appel_apres_min: 5`. **Changement de comportement à valider.**
- **`notif_llm._gabarit_appel`** : le gabarit d'un appel de relance dit maintenant que l'e-mail n'est pas pris en charge depuis N minutes (et mentionne le contact suivant à partir du 2ᵉ appel), comme l'exige le prompt.

---

## 5. Un step, du début à la fin

À chaque step de 30 s simulées, `executer_plan` fait :

1. les accusés de réception **programmés** arrivés à échéance sont appliqués → `moteur.acquitter` + `decideur.reponse` (mémoire, appel annulé) ;
2. `moteur.evaluer(télémétrie)` → évènements ;
3. `decideur.etape(évènements)` :
   a. réévaluation des `WAIT` en cours ;
   b. pour chaque nouvel évènement : texte candidat → qualité → features → `choisir` ;
   c. contraintes entre actions ;
   d. exécution (simulée) + mémoire + enregistrement JSON ;
4. pour chaque e-mail / appel exécuté, le destinataire simulé programme son accusé selon son profil (`reactif` : 2 min après l'e-mail ; `lent` : 8 min ; `decroche_apres_appel` : ignore l'e-mail, répond 1 min après l'appel ; `absent` : ne répond jamais).

---

## 6. Installation et utilisation (Windows, `cmd`)

```bat
cd /d D:\1er_projet_de_maitenance_predicitive\experiments\simulateur
pip install -r requirements.txt
python tests_decision.py
jupyter notebook experience_decision.ipynb
```

1. **Dézipper** dans `experiments\` (le dossier `simulateur` est remplacé/complété ; sauvegardez avant). Vérifiez que votre `.env` n'est pas écrasé (il n'est pas dans le zip).
2. **`python tests_decision.py`** : doit afficher `19/19 tests réussis` (≈ 10 s, sans réseau ni LLM). Puis `python tests_qualite_v5.py --long` (`16/16`) et `python tests_v51.py` (`10/10`).
3. **Notebook** : cellules 1 → 6. **Avant un essai Groq**, vérifiez `LLM_MODEL` dans le `.env`. **Correction v5 :** `qwen/qwen3.8-27b` **a fonctionné** lors du test d'Aya (le guide v4 le disait inexistant à tort). Le modèle réellement servi est maintenant enregistré dans chaque texte (`modele_reponse`) : fiez-vous à ce champ, pas au nom demandé. **v5.1 :** la cellule **4bis** lit le modèle par `ex.modele_test()` — ordre : `MODELE_TEST` (`.env`) → `LLM_MODEL` (`.env`) → `qwen/qwen3.8-27b` (voir `.env.example`) ; plus de nom de modèle écrit en dur dans le notebook. Entrée à la question de la clé Groq = gabarits (gratuit, reproductible). Avec une clé : mettre `GROUPES = False` pour un premier essai (15 runs).
3bis. **Test Groq (cellule 4bis)** : 3 scénarios (`SCENARIOS_TEST`, modifiable), dossier `resultats_experiences\EXP-GROQ-TEST\`. Si la clé est absente, rien n'est lancé. Si le LLM échoue, la cellule **affiche** le nombre de textes retombés sur le gabarit, la **cause** de chaque erreur et des pistes, et prévient qu'il ne s'agit pas d'un test Groq valide. Elle affiche aussi le tableau des `code_score` par texte (à recopier dans le gabarit de validation ; Claude ne les voit pas). Envoyez ensuite le `prompt_claude.md` de **ce** dossier (prompt du test réduit, voir §4.4).
4. **Envoyez `prompt_claude.md`** (dossier `resultats_experiences\EXP-…\`) **en entier** à Claude.
5. **Collez** le bloc JSON de la réponse dans la **cellule unique** d'évaluation, exécutez.
6. **MLflow / DagsHub** : mettez dans le `.env` (voir `.env.example`) `MLFLOW_TRACKING_URI`, `MLFLOW_TRACKING_USERNAME`, `MLFLOW_TRACKING_PASSWORD` (un **nouveau** jeton), puis `LOGGER_MLFLOW = True` (cellule 6) et `JOURNALISER_DANS_MLFLOW = True` (cellule d'évaluation). Sans URI, la journalisation se fait **localement** dans `mlruns\`.

⚠ **Jeton DagsHub** : l'ancien jeton apparu dans une conversation doit être **révoqué**. Le nouveau va **uniquement** dans `.env` (jamais dans une conversation). Avant tout `git push` : `git ls-files .env` ne doit rien afficher ; ajoutez `.gitignore.suggere` à votre `.gitignore`.

Pour ajouter un scénario : bloc dans `experience_15.yaml` (scénario déjà présent dans le catalogue). Pour une règle : bloc dans `decisions.yaml`. Pour comparer deux prompts : changer `SYSTEME_EMAIL` / `SYSTEME_APPEL` et `PROMPT_ID` → les hash des prompts sont dans les tags MLflow.

---

## 7. Ce qui a été vérifié (dans mon environnement, sans Groq)

| Vérification | Résultat |
|---|---|
| `tests_decision.py` | **19/19** |
| Non-régression du banc d'essai existant (54 scénarios seuls + 80 plans combinés × 4 profils × 2 graines + 40 trajets normaux) | **100 %** détection, niveau et appel ; **0** fausse alerte (64 contrôles sur les scénarios seuls, 1 808 sur les plans combinés) |
| Expérience complète (gabarits) | 20 runs (15 seuls + 5 ordres de groupes), **184 décisions**, 60 alertes, **0 anomalie** |
| Répartition des actions | EMAIL 41 · EMAIL_THEN_CALL 22 · CALL 12 · CALL_THEN_EMAIL 3 · RETRY_CALL 5 · WAIT 32 · NO_ACTION 69 |
| Qualité moyenne des textes (gabarits) | 0,95 (fiabilité 0,86 : la confirmation d'un capteur est parfois partielle) |
| Délai moyen avant la première action | 0,32 min (max 1,5 min) |
| Conflits entre règles résolus | 18 décisions où des règles proposant des actions différentes s'appliquaient |
| Contraintes d'appel appliquées | 4 |
| Appels annulés par une réponse | 6 |
| Effet de l'ordre | pas d'avantage d'un ordre sur l'autre : le seul écart (l'e-mail de clôture `D-40`) vient de l'arrêt de la simulation, pas d'une décision — voir **§7bis** |
| MLflow | expérience + évaluation dans le même run, refus d'un run qui ne correspond pas (stockage local) |

**Problèmes réels trouvés puis corrigés pendant le développement :**
1. un `WAIT` libéré au même step qu'une escalade produisait **deux e-mails** → règle `D-04` ;
2. une escalade ne réinitialisait pas la réponse, donc une aggravation était ignorée → réponse invalidée sur `ESCALADE` (comme le moteur) ;
3. le banc d'essai révélait deux trous du planificateur (capteur instable non vu comme ressource partagée ; arrêt prolongé + retard attendu incompatibles) → corrigés ;
4. le mode de stockage fichier de MLflow est désormais refusé par défaut dans les versions récentes → activé explicitement pour l'essai local uniquement.

**Non vérifié :** Groq réel (la qualité des textes de Qwen est inconnue ; le chemin LLM est testé avec un LLM **simulé** : mauvais textes, régénération, panne API, repli) ; DagsHub réel (seulement le stockage local) ; exécution dans Jupyter sous Windows (les cellules ont été exécutées par un script) ; branchement sur `main.py`.

---

## 7bis — Effet de l'ordre : G1 et G3 (A contre B)

*(Version complète exportée : `comparaison_G1_G3.md`.)*

*(Source : rejeu de `experience_15.yaml` avec gabarits, mêmes graines ; les chiffres coïncident avec ceux annoncés : 0,947 / 0,937 / 0,967 / 0,959.)*

#### Pourquoi pas « G1 contre G3 »

G1 et G3 contiennent des **scénarios différents** (G1 = S10 + S02 + S11 ; G3 = S09 + S15). Comparer G1 à G3 mélangerait l'effet de l'ordre avec l'effet des scénarios. La comparaison valide est **A contre B à l'intérieur de chaque groupe** (mêmes scénarios, ordre inversé). G1 et G3 sont donc présentés côte à côte, mais jamais classés l'un contre l'autre.

#### Groupe G1 — S10, S02, S11 (A) contre S11, S02, S10 (B)

| Indicateur | R-G1-A | R-G1-B |
|---|---|---|
| Ordre des scénarios | S10 → S02 → S11 | S11 → S02 → S10 |
| Décisions / alertes | 19 / 7 | 18 / 7 |
| EMAIL | 5 | 4 |
| EMAIL_THEN_CALL | 1 | 1 |
| CALL | 0 | 0 |
| CALL_THEN_EMAIL | 0 | 0 |
| RETRY_CALL | 0 | 0 |
| WAIT | 5 | 5 |
| NO_ACTION | 8 | 8 |
| E-mails / appels exécutés | 6 / 0 | 5 / 0 |
| Délai avant la 1ʳᵉ action par alerte (min / max / moyenne, en min) | 0.00 / 0.50 / 0.25 | 0.00 / 0.50 / 0.25 |
| Nombre de RETRY_CALL | 0 | 0 |
| Qualité moyenne des textes (n) | 0.947 (6) | 0.937 (5) |
| Qualité moyenne **hors e-mail de clôture D-40** (n) | 0.9375 (4) | 0.9375 (4) |
| Durée du rejeu (steps de 30 s) | 146 | 178 |
| Anomalies automatiques | 0 | 0 |

#### Groupe G3 — S09, S15 (A) contre S15, S09 (B)

| Indicateur | R-G3-A | R-G3-B |
|---|---|---|
| Ordre des scénarios | S09 → S15 | S15 → S09 |
| Décisions / alertes | 16 / 6 | 15 / 6 |
| EMAIL | 2 | 1 |
| EMAIL_THEN_CALL | 2 | 2 |
| CALL | 1 | 1 |
| CALL_THEN_EMAIL | 0 | 0 |
| RETRY_CALL | 0 | 0 |
| WAIT | 1 | 1 |
| NO_ACTION | 10 | 10 |
| E-mails / appels exécutés | 4 / 1 | 3 / 1 |
| Délai avant la 1ʳᵉ action par alerte (min / max / moyenne, en min) | 0.00 / 0.50 / 0.25 | 0.00 / 0.50 / 0.25 |
| Nombre de RETRY_CALL | 0 | 0 |
| Qualité moyenne des textes (n) | 0.967 (5) | 0.959 (4) |
| Qualité moyenne **hors e-mail de clôture D-40** (n) | 0.9447 (3) | 0.9447 (3) |
| Durée du rejeu (steps de 30 s) | 133 | 157 |
| Anomalies automatiques | 0 | 0 |

#### Décisions modifiées par l'ordre

| Groupe | Alerte concernée | Décision qui diffère | Run A | Run B |
|---|---|---|---|---|
| R-G1 | alerte de récidive moteur (S10 `moteur__capteur_instable`) | EMAIL (clôture, règle D-40) | présent | absent |
| R-G3 | alerte de récidive moteur (S09 `moteur__oscillant`) | EMAIL (clôture, règle D-40) | présent | absent |

C'est la **seule** différence de décision dans les deux groupes (comparaison `comparaison_ordres` : un seul écart par groupe).

#### Cette différence vient de l'arrêt de la simulation, pas d'une décision

L'e-mail de clôture (`D-40`) de l'alerte de récidive moteur n'existe pas dans le run B parce que l'alerte s'ouvre près de la fin du trajet et que la simulation s'arrête **avant** sa résolution (dans le run B, l'alerte reste ouverte à la fin : `cloturee = False`). Contrôle effectué en rejouant les mêmes runs avec un trajet plus long (+200 steps, mêmes graines) :

| Run | Alerte de récidive moteur — horizon normal | Même alerte — horizon +200 steps |
|---|---|---|
| G1-A (arrêt à 146 steps → 346) | step 34 EMAIL_THEN_CALL (D-20) ; step 38 NO_ACTION (D-01) ; step 110 EMAIL (D-40) | step 34 EMAIL_THEN_CALL (D-20) ; step 38 NO_ACTION (D-01) ; step 110 EMAIL (D-40) |
| G1-B (arrêt à 178 steps → 378) | step 131 EMAIL_THEN_CALL (D-20) ; step 135 NO_ACTION (D-01) | step 131 EMAIL_THEN_CALL (D-20) ; step 135 NO_ACTION (D-01) ; step 207 EMAIL (D-40) |
| G3-A (arrêt à 133 steps → 333) | step 32 EMAIL_THEN_CALL (D-20) ; step 48 NO_ACTION (D-01) ; step 115 EMAIL (D-40) | step 32 EMAIL_THEN_CALL (D-20) ; step 48 NO_ACTION (D-01) ; step 115 EMAIL (D-40) |
| G3-B (arrêt à 157 steps → 357) | step 98 EMAIL_THEN_CALL (D-20) ; step 114 NO_ACTION (D-01) | step 98 EMAIL_THEN_CALL (D-20) ; step 114 NO_ACTION (D-01) ; step 181 EMAIL (D-40) |

Avec un trajet plus long, B envoie lui aussi l'e-mail de clôture. Les règles ont donc pris **les mêmes décisions** dans les deux ordres ; seul l'horizon de la simulation a coupé l'une des deux séquences.

#### Commentaire

**Il n'y a pas d'avantage substantiel d'un ordre sur l'autre.** Les décisions utiles (WAIT, e-mails, appels, annulations, relances) sont identiques dans A et dans B pour G1 comme pour G3 ; les délais avant la première action sont identiques (0,00 / 0,50 / 0,25 min) ; aucun RETRY_CALL n'a eu lieu ; aucune anomalie. Les petits écarts de qualité moyenne (0,947 contre 0,937 ; 0,967 contre 0,959) s'expliquent uniquement par la présence ou l'absence de l'e-mail de clôture : **hors e-mail de clôture, la qualité moyenne est identique à la quatrième décimale dans les deux ordres** (0,9375 pour G1 ; 0,9447 pour G3). Les durées de rejeu différentes (146 contre 178 steps) viennent du placement des scénarios dans le trajet, pas de la décision.

**Limites :** une seule graine par groupe ; seulement 4 à 6 textes par run ; textes issus de gabarits déterministes (la qualité reflète donc le gabarit, pas un LLM) ; deux groupes seulement. Ce résultat montre que, **dans ces cas**, l'ordre ne dégrade pas le comportement ; il ne prouve pas que l'ordre n'a jamais d'effet. Pour tester l'effet de l'ordre avec un LLM, relancer avec `seed_decalage` différent.


## 7ter — Validation du score de qualité contre Claude (à remplir par Aya)

**Statut v5 : premier test réalisé par Aya, l'indicateur v4 jugé insuffisant ; correctif v5 écrit, PAS ENCORE VALIDÉ.**

Résultat du premier test (S03, S08, S14 ; 15 textes, dont 14 écrits par le LLM `qwen/qwen3.8-27b` et 1 gabarit de repli après un 429) : écart `|code − Claude|` > 0,2 pour 2/14 = 14,3 % (lecture stricte du critère fixé d'avance : PASS) et ≥ 0,2 pour 5/14 = 35,7 % (lecture inclusive : FAIL). **Rapporter les deux lectures.** Aya a retenu la lecture inclusive après avoir vu les chiffres, ce qui est un choix a posteriori à signaler dans le rapport. Les cinq écarts vont tous dans le même sens (le code est plus généreux que Claude), ce qui justifie le correctif plus que le seuil lui-même. Échantillon : 14 textes, un seul évaluateur : **indicatif**.

Pourquoi redistribuer les poids ne suffit pas : un texte à 1,0 sur les 4 dimensions garde 1,0 quels que soient les poids. Le correctif v5 ajoute une 5e dimension **Adéquation au contexte** et un **plafond** (`plafond_defaut` = 0,65) quand un défaut explicite est détecté (voir `CHANGELOG_v5.md`). Les règles v5 ont été écrites après avoir vu ces textes : les recalculer sur eux est un test de non-régression (`rescorer_textes.py`), **pas une validation**. Validation = nouveaux scénarios (par ex. `S01`, `S05`, `S11`) + nouveau jugement de Claude, avec la v5 active.

**Vérification du chemin Groq sans vraie clé (une ligne) :** avec une clé factice, `utiliser_llm=True` s'active, l'exception est interceptée, 15 textes sur 15 retombent sur le gabarit et l'erreur est enregistrée (`essais[].erreur`) puis **affichée** par la cellule 4bis avec sa cause ; dans l'environnement de vérification la bibliothèque `groq` était absente, l'erreur observée était donc `ModuleNotFoundError` et non un refus d'authentification (même chemin de repli ; le chemin « mauvais texte → régénération → gabarit » et la panne d'API sont couverts par `test_llm_simule_regeneration_et_repli`).

**Protocole**
1. Cellule **4bis** (3 scénarios ; modèle donné par `ex.modele_test()`, v5.1) → `resultats_experiences\EXP-GROQ-TEST\`. Vérifier qu'au moins un texte vient du LLM (`source = llm`).
2. Envoyer le `prompt_claude.md` de ce dossier à Claude (à l'aveugle, jugement par texte).
3. Recopier dans `validation_qualite_claude_TEMPLATE.md` le `code_score` (tableau de la cellule 4bis) et le jugement de Claude converti.

**Conversion du jugement de Claude en nombre (4 niveaux)**

| Jugement | `claude_score` |
|---|---|
| excellent | 0,9 |
| bon | 0,8 |
| acceptable | 0,7 |
| faible | 0,5 |

**Unité de comparaison :** le texte exécuté (e-mail ou appel). Les décisions sans texte (`NO_ACTION`, `WAIT`) n'ont pas de `code_score` et sont exclues. Avec `S03`, `S08`, `S14` le rejeu à gabarits produit 15 textes.

**Critère d'acceptation (fixé avant le test)** : si l'écart `|code_score − claude_score|` dépasse **0,2** pour **plus de 20 %** des textes, l'indicateur linguistique est **insuffisant** et il faut ajuster les poids dans `decisions.yaml` (**sans toucher à `decision.py`**). Sinon, il est jugé acceptable pour la suite.

> **Mise en garde :** *indicateur indicatif, non décisif.* Avec une quinzaine de textes, 20 % représentent 3 textes ; un seul scénario peut faire basculer le verdict. Une conclusion ne doit pas reposer sur un seul essai : refaire avec d'autres scénarios (`SCENARIOS_TEST`) et reporter les résultats.

### Le tableau

*(à remplir par Aya : voir `validation_qualite_claude_TEMPLATE.md`)*

### Paragraphe d'analyse

*(à remplir par Aya après le test)*

## 7quater — Tests v5.1

`tests_v51.py` : 10 vérifications, sans réseau, sans clé Groq, sans MLflow réel (le journal MLflow est remplacé par un espion qui contrôle le dossier reçu).

```bat
python tests_v51.py        :: attendu : 10/10 tests réussis
```

| # | Test | Ce qu'il garantit |
|---|---|---|
| 1 | `test_bp1_modele_test_priorite` | `MODELE_TEST` > `LLM_MODEL` ; une valeur vide ne masque pas la suivante |
| 2 | `test_bp1_modele_test_defaut_et_documentation` | défaut `qwen/qwen3.8-27b` ; `.env.example` documente l'ordre ; le notebook n'a plus de nom en dur |
| 3 | `test_bp2_evaluation_dossier_archive` | exporter A puis B sous le même nom : l'évaluation de A est écrite dans le dossier **archivé** de A, où se trouve son `mlflow_run.json` (reproduit le bug v5) |
| 4 | `test_bp2_evaluation_chemins_explicite` | `chemins["dossier"]` a priorité, même sans mémoire du processus |
| 5 | `test_bp2_evaluation_dossier_introuvable` | erreur explicite (qui cite `chemins=`), rien d'écrit |
| 6 | `test_bp3_aucune_cle_technique_dans_les_gabarits` | les 28 règles de `rules.yaml` × ouverture / clôture : aucune clé capteur brute, libellé présent |
| 7 | `test_bp3_seuil_numerique_limite_legale` | « > limite légale de 36 t » à l'ouverture et à la clôture, idempotent, autorisé par le contrôle anti-invention |
| 8 | `test_bp3_seuil_suit_le_env` | `LIMITE_LEGALE_T=30` → « 30 t » |
| 9 | `test_bp3_autres_seuils_inchanges` | les autres seuils restent identiques à `rules.yaml` |
| 10 | `test_bp4_structure_plan_documentee` | `plan` est un dict `{id, mode, total_km, elements[…]}` et §4.5 le documente |

Les tests du bloc BP3 sont **pilotés par les données** (`rules.yaml`), sans aucun nom de scénario : une règle ou un capteur ajouté plus tard sans libellé fait échouer le test 6.

**Hors de portée de ces tests :** (1) les textes écrits par le LLM — on lui donne les libellés lisibles, mais rien ne garantit qu'il n'écrira jamais une clé brute ; (2) la limite de 36 t vient de `LIMITE_LEGALE_T` (`config_metier`), pas de la mission de l'alerte ; (3) les seuils « capacité déclarée du camion » (R-SURC-01) et « température maximale de la cargaison » (R-FROID-01 / 02) n'ont pas de valeur dans l'alerte et restent en toutes lettres.

---

## 8. Limites et hypothèses à écrire honnêtement dans le rapport

1. **Données et vérité terrain synthétiques**, définies par nous : un bon résultat prouve la cohérence du système, pas sa performance sur de vrais camions.
2. **Seuils, poids, délais et coûts = hypothèses** réglables (v5 : `poids_v5`, `plafond_defaut` 0,65, délai LLM 30 s, `retry-after` max 20 s, coupe-circuit 2 échecs / 180 s) : `seuil_fiabilite` 0,90, `seuil_qualite_envoi` 0,60, poids de qualité, attente max 4 steps, délais d'appel différé (5 / 10 min), anti-répétition 10 min, 2 min entre appels. **Précision v5.1 :** pour les essais Groq réels, `LLM_INTERVALLE_MIN_S=10` est la valeur recommandée (0 erreur 429 lors de la validation de S01 / S05 / S11) ; le défaut du code reste 0, et ralentir les appels allonge d'autant une expérience complète : c'est une hypothèse réglable, pas une propriété du système.
3. **La qualité du texte est mesurée par des marqueurs lexicaux et des contrôles de format**, pas par compréhension : un texte LLM très bien écrit mais formulé autrement peut être sous-noté. C'est pourquoi l'évaluation de Claude existe à côté ; confrontez les deux après le premier essai avec Groq.
4. **Un `WARNING` est notifié après 3 lectures confirmées** (environ 30 s à 1 min de retard par rapport à avant). C'est un choix de conception pour filtrer les capteurs instables ; à valider métier. Les critiques ne sont jamais retardés par ce mécanisme.
5. **Une seule graine par scénario** : pas de mesure de variance. `executer_experience(seed_decalage=…)` permet de relancer avec d'autres graines.
6. **Une seule évaluation (Claude)** : un jugement, non reproductible à l'identique d'une relance à l'autre.
7. **La couche de décision tourne dans le banc d'essai**, pas encore dans `main.py` (serveur) : l'intégrer au flux temps réel et à Gmail / Twilio fait partie de la Phase 4.
8. **Les conditions de `decisions.yaml` sont évaluées avec `eval`** : acceptable pour un fichier local de confiance ; ne jamais charger ce fichier depuis une source externe.
9. **4 profils de destinataire simulé** : une simplification du comportement humain.
10. **Changements de comportement hors couche de décision** (à valider) : `R-SEC-02` avec appel différé ; 2 scénarios ajoutés au catalogue (59 au total) ; 2 contraintes dans le planificateur.
11. **La validation de la qualité** (§7ter) repose sur un petit échantillon (≈ 15 textes) et sur le jugement d'un seul évaluateur (Claude) : indicatif, non décisif.
12. Les valeurs métier du projet (85 000 MAD, 800 MAD/tonne, seuils de freins, limite 36 t) restent les hypothèses déjà signalées.

---

## 9. Suite possible

> **Ordre de la Phase 4 figé : (1) Groq réel, (2) brancher `Decideur` sur `main.py`, (3) Gmail / Twilio. On ne branche pas `main.py` avant d'avoir exécuté Groq pour de vrai, car des erreurs d'intégration peuvent masquer des erreurs de logique.**
> *(Version arabe : «ترتيب المرحلة 4 مثبّت: (1) Groq الحقيقي، (2) وصل `Decideur` بـ`main.py`، (3) Gmail/Twilio. لا يُوصَل `main.py` قبل تشغيل Groq الحقيقي، لأن أخطاء التكامل قد تخفي أخطاء المنطق.»)*

1. Premier essai avec **Groq** (`GROUPES = False`), comparaison qualité code ↔ évaluation de Claude, ajustement de `SYSTEME_EMAIL` / `SYSTEME_APPEL`, puis comparaison de deux prompts avec `PROMPT_ID`.
2. Brancher `Decideur` dans `main.py` (alertes en temps réel) puis `send_email_tool` / `make_call_tool` (Gmail API, Twilio) — Phase 4 ; l'annulation d'un appel s'appuie déjà sur `reponse()`.
3. Phase 3 restante : WebSocket, table `notification_history`, page `/notifications`.
4. Test propre sur 40–50 nouvelles questions pour la partie RAG (la partie évaluation précédente reste à rapporter avec ses limites).
