# Effet de l'ordre : A contre B, dans chaque groupe

*(Source : rejeu de `experience_15.yaml` avec gabarits, mêmes graines ; les chiffres coïncident avec ceux annoncés : 0,947 / 0,937 / 0,967 / 0,959.)*

## Pourquoi pas « G1 contre G3 »

G1 et G3 contiennent des **scénarios différents** (G1 = S10 + S02 + S11 ; G3 = S09 + S15). Comparer G1 à G3 mélangerait l'effet de l'ordre avec l'effet des scénarios. La comparaison valide est **A contre B à l'intérieur de chaque groupe** (mêmes scénarios, ordre inversé). G1 et G3 sont donc présentés côte à côte, mais jamais classés l'un contre l'autre.

### Groupe G1 — S10, S02, S11 (A) contre S11, S02, S10 (B)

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

### Groupe G3 — S09, S15 (A) contre S15, S09 (B)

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

## Décisions modifiées par l'ordre

| Groupe | Alerte concernée | Décision qui diffère | Run A | Run B |
|---|---|---|---|---|
| R-G1 | alerte de récidive moteur (S10 `moteur__capteur_instable`) | EMAIL (clôture, règle D-40) | présent | absent |
| R-G3 | alerte de récidive moteur (S09 `moteur__oscillant`) | EMAIL (clôture, règle D-40) | présent | absent |

C'est la **seule** différence de décision dans les deux groupes (comparaison `comparaison_ordres` : un seul écart par groupe).

## Cette différence vient de l'arrêt de la simulation, pas d'une décision

L'e-mail de clôture (`D-40`) de l'alerte de récidive moteur n'existe pas dans le run B parce que l'alerte s'ouvre près de la fin du trajet et que la simulation s'arrête **avant** sa résolution (dans le run B, l'alerte reste ouverte à la fin : `cloturee = False`). Contrôle effectué en rejouant les mêmes runs avec un trajet plus long (+200 steps, mêmes graines) :

| Run | Alerte de récidive moteur — horizon normal | Même alerte — horizon +200 steps |
|---|---|---|
| G1-A (arrêt à 146 steps → 346) | step 34 EMAIL_THEN_CALL (D-20) ; step 38 NO_ACTION (D-01) ; step 110 EMAIL (D-40) | step 34 EMAIL_THEN_CALL (D-20) ; step 38 NO_ACTION (D-01) ; step 110 EMAIL (D-40) |
| G1-B (arrêt à 178 steps → 378) | step 131 EMAIL_THEN_CALL (D-20) ; step 135 NO_ACTION (D-01) | step 131 EMAIL_THEN_CALL (D-20) ; step 135 NO_ACTION (D-01) ; step 207 EMAIL (D-40) |
| G3-A (arrêt à 133 steps → 333) | step 32 EMAIL_THEN_CALL (D-20) ; step 48 NO_ACTION (D-01) ; step 115 EMAIL (D-40) | step 32 EMAIL_THEN_CALL (D-20) ; step 48 NO_ACTION (D-01) ; step 115 EMAIL (D-40) |
| G3-B (arrêt à 157 steps → 357) | step 98 EMAIL_THEN_CALL (D-20) ; step 114 NO_ACTION (D-01) | step 98 EMAIL_THEN_CALL (D-20) ; step 114 NO_ACTION (D-01) ; step 181 EMAIL (D-40) |

Avec un trajet plus long, B envoie lui aussi l'e-mail de clôture. Les règles ont donc pris **les mêmes décisions** dans les deux ordres ; seul l'horizon de la simulation a coupé l'une des deux séquences.

## Commentaire

**Il n'y a pas d'avantage substantiel d'un ordre sur l'autre.** Les décisions utiles (WAIT, e-mails, appels, annulations, relances) sont identiques dans A et dans B pour G1 comme pour G3 ; les délais avant la première action sont identiques (0,00 / 0,50 / 0,25 min) ; aucun RETRY_CALL n'a eu lieu ; aucune anomalie. Les petits écarts de qualité moyenne (0,947 contre 0,937 ; 0,967 contre 0,959) s'expliquent uniquement par la présence ou l'absence de l'e-mail de clôture : **hors e-mail de clôture, la qualité moyenne est identique à la quatrième décimale dans les deux ordres** (0,9375 pour G1 ; 0,9447 pour G3). Les durées de rejeu différentes (146 contre 178 steps) viennent du placement des scénarios dans le trajet, pas de la décision.

**Limites :** une seule graine par groupe ; seulement 4 à 6 textes par run ; textes issus de gabarits déterministes (la qualité reflète donc le gabarit, pas un LLM) ; deux groupes seulement. Ce résultat montre que, **dans ces cas**, l'ordre ne dégrade pas le comportement ; il ne prouve pas que l'ordre n'a jamais d'effet. Pour tester l'effet de l'ordre avec un LLM, relancer avec `seed_decalage` différent.
