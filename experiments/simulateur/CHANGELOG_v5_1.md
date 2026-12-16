# CHANGELOG v5.1 (depuis la v5 étiquetée `v5-validated`)

v5.1 est une version **correctrice minimale** : 4 corrections, aucun scénario nouveau, aucune règle de décision modifiée.

## Fichiers INCHANGÉS (octet pour octet)
- Protégés par `fichiers_proteges.sha256` (contrôlés par `tests_qualite_v5.py`) : `decision.py`, `tests_decision.py`, `experience_15.yaml`, `rules.yaml`, `rules_engine.py`.
- Aussi inchangés : `qualite_contexte.py`, `decisions.yaml`, `tests_qualite_v5.py`, `rescorer_textes.py`, `rapport_voyage.py`, `catalogue.py`, `impact.py`, `config_metier.py`.
- **`qualite_contexte.py` n'a pas été modifié** : la correction n'en avait pas besoin (voir « Vérifications »). Aucune modification préventive.

## Corrections

### 1. `MODELE_TEST` lu depuis le `.env` (cellule 4bis)
- **Problème (constaté par Aya) :** le nom du modèle était écrit en dur dans la cellule 4bis. La valeur livrée dans la v5 (`qwen/qwen3-32b`) donnait une erreur 404 chez Groq ; Aya l'a remplacée à la main par `qwen/qwen3.8-27b` (qui fonctionne). Dans le zip reçu pour v5.1, la cellule contenait cette valeur corrigée à la main mais un commentaire qui disait le contraire de ce qui est vrai (« n'existe pas »).
- **Correction :** `experience.modele_test()` — ordre de priorité : `MODELE_TEST` (`.env`) → `LLM_MODEL` (`.env`) → `qwen/qwen3.8-27b` (modèle qui a fonctionné lors des essais d'Aya). Une valeur vide est ignorée. La cellule 4bis appelle cette fonction et affiche le modèle retenu. L'ordre est documenté dans `.env.example`.
- **Ne change pas :** `notif_llm.MODELE` (application) garde `GROQ_MODEL` → `LLM_MODEL` → `qwen/qwen3-32b`. Hors du notebook, sans `LLM_MODEL` dans le `.env`, ce défaut-là reste celui qui avait donné un 404 (voir « Limites »).

### 2. `enregistrer_evaluation` retrouvait le mauvais dossier
- **Cause :** `exporter` **archive** un dossier de même nom en le renommant (`…__ancien_AAAAMMJJ-HHMMSS`), alors que `enregistrer_evaluation` recalculait le chemin à partir du nom. Elle regardait donc le dossier actif (une autre expérience), n'y trouvait pas `mlflow_run.json` et répondait « aucun run MLflow enregistré ».
- **Correction :**
  - `exporter` mémorise le dossier réel de chaque expérience (`experience.dossier_reel(experiment_id)`) et met cette mémoire à jour quand il archive. `resultats.json` n'est pas modifié (même schéma, même contenu).
  - `enregistrer_evaluation(..., chemins=None)` : ordre d'usage → `chemins["dossier"]` (retour de `exporter`) → dossier réel mémorisé → chemin dérivé du nom (comportement v5).
  - Si le dossier est introuvable, le message cite `chemins=`.
- **Limite :** la mémoire vit dans le processus Python (le noyau du notebook). Après un redémarrage du noyau, passer `chemins=` si l'expérience a été archivée entre-temps.

### 3. Gabarits : libellés lisibles et seuil chiffré
- **Problème :** les gabarits d'ouverture et de clôture écrivaient la clé technique du capteur (« temperature_moteur : 110.8 °C », « charge_t : 38.5 t ») et le seuil brut de `rules.yaml` (« > limite légale »). Les contrôles de la v5 ne le voyaient pas (`identifiant_non_brut` ne vérifie que l'identifiant du camion).
- **Contrainte :** `rules.yaml` et `rules_engine.py` sont protégés ; la correction est donc dans `notif_llm.py` seulement.
- **Correction :**
  - `LIBELLES_CAPTEURS` / `libelle_capteur()` : un libellé pour chacun des 14 capteurs de `rules.yaml` (ex. « Température moteur », « Charge transportée »). Capteur inconnu : la clé sans « _ », jamais la clé brute.
  - `seuil_lisible()` : « > limite légale » devient « > limite légale de 36 t ». La valeur est lue comme le fait `config_metier` (`LIMITE_LEGALE_T` du `.env`, sinon 36).
  - Appliqués aux gabarits d'ouverture **et** de clôture, **et** au JSON envoyé au LLM (`alerte_pour_llm`) : le LLM reçoit « Charge transportée » et « > limite légale de 36 t » au lieu des clés brutes, ce qui réduit le risque qu'il les recopie. Le nombre 36 est donc dans le JSON et autorisé par le contrôle anti-invention de chiffres.
- **Avant / après (gabarit, S11) :**
  - avant : `- charge_t : 38.5 t (seuil : > limite légale)`
  - après : `- Charge transportée : 38.5 t (seuil : > limite légale de 36 t)`

### 4. Structure réelle de `plan` documentée
`GUIDE_PHASE1_DECISION_FR.md` §4.5 : `runs[].plan` est un **dictionnaire** `{id, mode, total_km, elements[{instance, scenario, start_step, fin_step}]}`, pas une liste. Aucun code modifié pour ce point.

## Nouveau
- `tests_v51.py` : 10 tests (`python tests_v51.py` → `10/10`), documentés dans le guide §7quater.
- `CHANGELOG_v5_1.md` (ce fichier).

## Modifié
`notif_llm.py` · `experience.py` · `experience_decision.ipynb` (cellule 4bis uniquement) · `.env.example` · `GUIDE_PHASE1_DECISION_FR.md` (§2.4, §3, §4.5, §6, §7ter, §7quater, §8).

## Vérifications (faites sur les gabarits, sans Groq, sans réseau)
- `python tests_decision.py` : **19/19**. `python tests_qualite_v5.py --long` : **16/16** (distribution des actions identique à la v4). `python tests_v51.py` : **10/10**. Les fichiers protégés sont toujours identiques (test par hash).
- **Les nouveaux tests détectent bien les défauts :** en remettant temporairement le comportement v5 (chemin dérivé du nom ; clé et seuil bruts), 6 tests sur 10 échouent (2 du bloc BP2, 4 du bloc BP3). Les autres ne portent pas sur ce comportement.
- **Comparaison v5 / v5.1 sur l'expérience complète** (20 runs, 184 décisions, 86 textes de gabarit) : actions, règles gagnantes et notes de qualité des textes **identiques**. Sur S01 / S05 / S11 : 13 décisions, 7 textes, identiques aussi. Seul le **contenu** des textes change (libellés, seuil), pas leur note. C'est pourquoi `qualite_contexte.py` n'a pas eu besoin d'être modifié.

## À refaire par Aya (non vérifié ici)
- **S01 / S05 / S11 avec Groq.** Je n'ai pas lancé Groq : ce que le LLM écrit avec le nouveau JSON (libellés et seuil chiffré) n'est pas vérifié. Attendu : PASS conservé. Les textes LLM peuvent différer de ceux de la v5 puisque l'entrée change.
- Regarder en particulier si un texte LLM cite encore une clé brute (`charge_t`, `temperature_moteur`) : aucun contrôle ne le détecte.

## Limites connues (à écrire dans le rapport)
1. **Point 5 non traité (décision d'Aya) :** `_nombres` (`decision.py`) ignore le signe « − » ; une valeur négative (ex. −1.83) coûte un point de *clarté*. À reconsidérer en Phase 4.
2. **Les contrôles de qualité ne détectent toujours pas** les clés techniques brutes ni les seuils ambigus dans les textes écrits par le LLM. Les libellés donnés au LLM atténuent le risque sans le supprimer.
3. **Seuils restés en toutes lettres** : « > capacité déclarée du camion » (R-SURC-01) et « > température maximale de la cargaison » (R-FROID-01 / 02). L'alerte ne contient pas ces valeurs ; les chiffrer demanderait de modifier `rules_engine.py` (protégé).
4. **La limite de 36 t vient de `LIMITE_LEGALE_T`** (`config_metier`), pas de la mission portée par l'alerte. Si une mission imposait une autre limite, le texte afficherait celle du `.env`.
5. **Défaut de `notif_llm.MODELE`** : `qwen/qwen3-32b` si ni `GROQ_MODEL` ni `LLM_MODEL` ne sont définis (c'est le modèle qui avait donné un 404). À régler en renseignant `LLM_MODEL` dans le `.env`.
6. **Observation hors périmètre :** certains textes WARNING affichent « Retard estimé : 0 min » et « Pénalité estimée : 0 MAD » (venant de `impact.py`) ; les montants de `impact.py` restent des hypothèses à valider.
