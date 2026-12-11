# CHANGELOG v5 (depuis truckmind_v4_decision.zip)

## Fichiers INCHANGÉS (octet pour octet, vérifié par `tests_qualite_v5.py` + `fichiers_proteges.sha256`)
`decision.py`, `tests_decision.py`, `experience_15.yaml`, `rules.yaml` (donc `R-SEC-02` = appel après 5 min), `rules_engine.py`.

## Nouveau
- `qualite_contexte.py` : 5e dimension **Adéquation au contexte** + **plafond de défauts**, branchée sur `decision.evaluer_qualite` sans modifier `decision.py` (voir « Décision à valider » plus bas).
- `rescorer_textes.py` : recalcule la qualité de textes déjà générés et refait la comparaison §7ter (écarts arrondis, lectures stricte `> 0,2` ET inclusive `≥ 0,2`, textes LLM seulement). Sans LLM.
- `tests_qualite_v5.py` : 15 tests (+1 avec `--long`). `fichiers_proteges.sha256`.

## Modifié
- `decisions.yaml` : `qualite.poids_v5` (urgence 0,15 · clarté 0,20 · pertinence 0,20 · fiabilité 0,20 · adéquation 0,25) et `qualite.adequation {actif: true, plafond_defaut: 0.65}`. Les `poids` v4 sont conservés (utilisés si `actif: false`).
- `notif_llm.py` :
  - **Gabarit de clôture (DEC-0011)** : plus d'identifiant brut (`Volvo FH 001`), plus de « 0.0 alertes » (« 0 alerte »), plus de section « Action recommandée » (« Aucune action requise »), « (resolu) » supprimé, objet `[INFO] … alerte levée`. Le gabarit d'appel n'écrit plus « 2.0 alertes ».
  - **LLM robuste** : délai dur 30 s, `max_retries=0` (plus de retry caché du SDK), un seul 429 attendu et seulement si `retry-after ≤ 20 s`, sinon repli immédiat avec raison tracée (`rate_limit` / `timeout` / `erreur_api`), coupe-circuit après 2 échecs pendant 180 s, pause minimale optionnelle. Réglable par `.env` (voir `.env.example`).
  - Chaque texte LLM porte maintenant `modele_reponse` (modèle réellement renvoyé par l'API), `duree_s`, `tentatives`.
- `experience.py` : `executer_experience` branche la qualité v5 le temps du rejeu et ajoute `evenements_textes` au JSON ; nouvelles métriques `qualite_adequation_moy`, `nb_textes_avec_defaut`.
- `GUIDE_PHASE1_DECISION_FR.md` : §6 et §7ter (qwen/qwen3.8-27b a fonctionné ; deux lectures du critère), limites.

## Pourquoi un 5e axe plutôt que des poids
Un texte à 1,0 sur les 4 dimensions garde 1,0 avec n'importe quels poids. Il fallait une dimension qui voit autre chose, et un plafond pour qu'un défaut ne soit pas noyé dans la moyenne.
Contrôles **bloquants** (plafonnent la note à 0,65) : ton proportionné à la gravité (pas d'ordre « immobilisez immédiatement » dans une clôture/INFO/WARNING si la règle ne le dit pas ; pas de formule rassurante sur une CRITIQUE ouverte) · état cohérent (une alerte ouverte n'annonce pas sa résolution ; une clôture ne garde pas d'« action recommandée ») · consigne d'urgence non recopiée dans une clôture · valeurs lisibles (« 2.0 alertes »).
Contrôles **souples** (comptent dans l'adéquation) : faits obligatoires (capteur, valeur, seuil), action conforme à celle de la règle, identifiant de camion non brut.
Le plafond 0,65 est volontairement entre `seuil_qualite_envoi` (0,60) et `seuil_regeneration` (0,70) : un texte LLM défectueux est régénéré puis remplacé par le gabarit, sans bloquer un WARNING. **Correction par rapport à ma proposition précédente (0,7) :** à 0,70 pile, `qualité < 0,70` est faux et la régénération ne se déclenchait pas.

## Vérifications (gabarits, sans Groq)
- `tests_decision.py` : 19/19. `tests_qualite_v5.py --long` : 16/16.
- Expérience complète : 20 runs, 184 décisions, 0 anomalie, **distribution des actions identique à v4** (EMAIL 41, EMAIL_THEN_CALL 22, CALL 12, CALL_THEN_EMAIL 3, RETRY_CALL 5, WAIT 32, NO_ACTION 69).
- Gabarits : 0 texte avec défaut sur 86 ; l'ancien texte de clôture de la v4 est maintenant plafonné à ≤ 0,65 et déclenche régénération puis repli.
- Sur les 15 textes des 3 scénarios, les scores v4 et v5 des gabarits sont identiques (la v5 ne pénalise pas un bon texte).

## NON fait / non vérifiable ici
- **Cellule 4bis non relancée** : pas de clé ni d'accès à Groq dans cet environnement. Je n'ai donc aucun nouveau score LLM.
- Je n'ai **pas vu tes 15 textes Qwen** : je ne sais pas combien de tes 5 écarts la v5 corrige. Lance `rescorer_textes.py` sur `EXP-GROQ-TEST` avec ton `evaluation_claude.json`.
- Le correctif a été écrit après avoir vu ces textes : le recalcul dessus n'est pas une validation. Valider = S01/S05/S11 (ou autres) avec la v5 + nouveau jugement.
- Limite connue : le code ne juge pas le sens métier d'un chiffre d'impact (ex. « Pénalité estimée : 46 MAD » sur une alerte CRITIQUE vient de `impact.py`, pas du texte).
- Bogue existant dans `decision.py` (non touché) : `notif_llm._nombres` ignore le signe « − », donc la dimension *clarté* pénalise à tort les valeurs négatives (ex. marge −1,83 min). La v5 le contourne pour sa propre dimension seulement.

## Décision à valider
`decision.py` appelle `evaluer_qualite` par son nom : la v5 la remplace au moment du rejeu (`qualite_contexte.active()`), car la 5e dimension ne peut pas entrer autrement sans modifier `decision.py`. Quand `Decideur` sera branché sur `main.py`, il faudra appeler `qualite_contexte.activer()` au démarrage, ou, si tu l'autorises, intégrer ces ~30 lignes dans `decision.py`.
