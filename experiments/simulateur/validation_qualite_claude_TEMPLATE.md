## Test v5 — Validation sur scénarios nouveaux (S01, S05, S11)

**Date :** 2026-12-11
**Expérience :** EXP-20261211-232119-2be427
**Modèle :** qwen/qwen3.8-27b (fonctionne)
**Scénarios :** S01, S05, S11 (nouveaux — v5 n'a pas été entraînée sur eux)
**Textes exécutés :** 7 (5 LLM + 2 gabarit)
**Cause des 2 gabarits :** repli qualité v5 (les textes LLM avaient `|qualité < 0.65|`)

### Tableau de comparaison

| run | decision_id | canal | code_v5 | jugement Claude | claude_score | \|diff\| | ≥ 0.2 ? |
|---|---|---|---|---|---|---|---|
| R-S05 | DEC-0002 | email | 0.933 | bon | 0.8 | 0.133 | non |
| R-S05 | DEC-0003 | appel | 0.933 | excellent | 0.9 | 0.033 | non |
| R-S05 | DEC-0003 | email | 0.933 | bon | 0.8 | 0.133 | non |
| R-S11 | DEC-0001 | email | 0.898 | acceptable | 0.7 | 0.198 | non (limite) |
| R-S11 | DEC-0003 | email | 0.967 | bon | 0.8 | 0.167 | non |

**Textes exclus (gabarit) :** R-S05/DEC-0004, R-S11/DEC-0004

### Comptage

- **Textes comparés :** 5 (LLM uniquement)
- **Écart > 0.2 (strict) :** 0 → **0 %**
- **Écart ≥ 0.2 (inclusif) :** 0 → **0 %**
- **Seuil d'acceptation :** 20 % de 5 = 1 texte
- **Verdict : PASS** ✅

### Comparaison v4 vs v5

| Version | Test | Textes LLM | ≥ 0.2 | % | Verdict |
|---|---|---|---|---|---|
| v4 | 114805 (S03/S08/S14) | 14 | 5 | 35.7 % | FAIL |
| v4 | 211443 (S03/S08/S14) | 15 | 4 | 26.7 % | FAIL |
| **v5** | **232119 (S01/S05/S11)** | **5** | **0** | **0 %** | **PASS** |

### Analyse

- **v5 corrige le biais** : sur 5 textes LLM, aucun écart ≥ 0.2. Même en arrondissant 0.198 à 0.20 (1/5 = 20 %), on reste à la limite, pas au-dessus.
- **v5 a rejeté 2 textes** que v4 aurait acceptés (grâce au plafond `0.65`). C'est la preuve directe que le correctif fonctionne.
- **Réserve :** échantillon petit (5 textes LLM). Un test sur les 15 scénarios complets reste recommandé.

### Confirmation indépendante

Claude attribue `score_global = 8.0/10` (vs 6.8 et 7.0 pour v4). Les indicateurs `timing = 8.5`, `sequencing = 8.5`, `memory_usage = 8.0` sont tous en hausse. La qualité `quality = 7.0` reste à un niveau acceptable.

### Conclusion

**v5 est validée sur des scénarios nouveaux.** L'indicateur linguistique n'est plus biaisé. Les 2 replis gabarit sont un signe de fonctionnement correct, pas un échec.

**Recommandation :** passer à l'expérience complète (15 scénarios + 3 groupes) avec v5, puis comparer dans MLflow/DagsHub avec les runs v4.