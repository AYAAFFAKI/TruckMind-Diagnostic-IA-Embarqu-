---

## Résultats du test — Rempli par Aya le 10/12/2026 (test 2, exp=211443)

**Expérience :** EXP-20261210-211443-cfbb70
**Modèle :** qwen/qwen3.8-27b
**Textes exécutés :** 15 (100 % LLM, 0 gabarit)
**Textes comparés :** 15

### Tableau de comparaison

| run | decision_id | canal | code_score | jugement Claude | claude_score | \|diff\| | ≥ 0.2 ? |
|---|---|---|---|---|---|---|---|
| R-S03 | DEC-0002 | email | 0.958 | bon | 0.8 | 0.158 | non |
| R-S03 | DEC-0003 | email | 0.917 | bon | 0.8 | 0.117 | non |
| R-S08 | DEC-0002 | email | 0.958 | excellent | 0.9 | 0.058 | non |
| R-S08 | DEC-0004 | email | 0.842 | bon | 0.8 | 0.042 | non |
| R-S08 | DEC-0005 | appel | 1.000 | bon | 0.8 | 0.200 | oui |
| R-S08 | DEC-0006 | email | 1.000 | excellent | 0.9 | 0.100 | non |
| R-S14 | DEC-0002 | email | 0.958 | excellent | 0.9 | 0.058 | non |
| R-S14 | DEC-0004 | appel | 0.917 | excellent | 0.9 | 0.017 | non |
| R-S14 | DEC-0004 | email | 0.817 | excellent | 0.9 | 0.083 | non |
| R-S14 | DEC-0007 | email | 0.885 | acceptable | 0.7 | 0.185 | non |
| R-S14 | DEC-0008 | email | 0.969 | bon | 0.8 | 0.169 | non |
| R-S14 | DEC-0009 | email | 0.958 | acceptable | 0.7 | 0.258 | oui |
| R-S14 | DEC-0010 | email | 1.000 | acceptable | 0.7 | 0.300 | oui |
| R-S14 | DEC-0011 | email | 0.964 | bon | 0.8 | 0.164 | non |
| R-S14 | DEC-0012 | email | 1.000 | bon | 0.8 | 0.200 | oui |

### Comptage

- Textes comparés : **15**
- Écart **> 0.2 (strict)** : 2 (DEC-0009, DEC-0010) → **13.3 %**
- Écart **≥ 0.2 (inclusif)** : 4 (+ DEC-0005, DEC-0012) → **26.7 %**
- Seuil d'acceptation : 20 % de 15 = **3 textes**

### Verdict

**FAIL.** Interprétation inclusive (≥ 0.2) : 4 textes > 3.

**Confirmation indépendante :** Claude `quality = 7.2/10` (→ 0.72) vs code ≈ 0.94. Écart de 0.22. Cohérent avec les 4 textes au-dessus du seuil.

**Résultat récurrent :** test 1 (exp=114805, 14 textes) → 35.7 % FAIL ; test 2 (exp=211443, 15 textes) → 26.7 % FAIL. **Le biais est stable, pas un accident.**

### Recommandation

Modifier les poids de `quality` dans `decisions.yaml` :
- Réduire Urgency (0.30 → 0.20) et Clarity (0.25 → 0.20).
- Augmenter Relevance (0.20 → 0.30) et Reliability (0.25 → 0.30).
- **Ou** ajouter une 5e dimension « Suitability to decision context » (le texte convient-il à l'action et à la gravité ?).

Justification : les 4 textes au-dessus du seuil sont des cas où le code dit 1.000 (parfait) mais Claude voit un défaut **de fond** (ton inadapté, action absurde pour l'état, information manquante) — pas de forme.