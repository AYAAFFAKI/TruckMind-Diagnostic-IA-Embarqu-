---

## Test v5.1 — Expérience complète (15 scénarios + 3 groupes)

**Expérience :** EXP-20261212-130111-2be427
**Modèle :** qwen/qwen3.8-27b
**Runs :** 20 (15 seuls + 5 ordres de groupes)
**Textes :** 86 (65 LLM + 21 gabarit)
**Erreurs :** 0 | **Anomalies :** 0

### Résultat Claude

| Indicateur | Score |
|---|---|
| **score_global** | **7.3/10** |
| quality | 7.5 |
| timing | 8.0 |
| sequencing | 7.0 |
| memory_usage | 7.0 |

**Note :** le prompt complet ne demande pas de jugements par texte. Pas de tableau per-text pour ce test.

### Ce que Claude a vu et que la métrique ne voit pas

Claude a explicitement signalé que **le score de qualité est aveugle à certains défauts réels** :

| Exemple | code_score | Jugement Claude |
|---|---|---|
| R-S09/DEC-0010 (appel) | 0.839 | Texte corrompu : « par e il y a dix minutes » (mot tronqué, accents absents). Non régénéré. |
| R-S03/DEC-0003 (email) | 1.0 / 1.0 / 1.0 | « en retard estimé de 0 min » — incohérent pour un critique |
| R-S11/DEC-0001 (email) | — | Coût 12 817 MAD **supérieur** à l'exposition 5 600 MAD — incohérence chiffrée |
| R-S06/DEC-0001, R-S08/DEC-0004, R-S15/DEC-0003 | 1.0 clarté | E-mails aplatis sans retours à la ligne |
| R-S09/DEC-0006 | — | « Aucun retard ni coût estimé fourni » écrit dans l'e-mail |

### Verdict

**PASS global** (0 anomalie, 18 conflits tranchés correctement, 6/6 annulations sur réponse, 0 erreur).
**Mais** : le score de qualité (0.94) **surestime** la qualité réelle des textes. Claude voit des défauts que le code ne voit pas.

### Différence avec le test réduit v5

- v5 (S01/S05/S11) : 0/5 ≥ 0.2 → PASS (mais 5 textes seulement)
- v5.1 (15 scénarios) : pas de comparaison per-text (pas demandée), mais Claude confirme **qualitativement** que l'indicateur est trop généreux

### Recommandation

Le score de qualité **reste utilisable comme signal** (0.94 vs 7.5/10 Claude — l'écart est réel mais plus petit qu'en v4). **Ne pas l'utiliser seul** : toujours accompagner d'une revue Claude pour les textes critiques (appels d'urgence, clôtures).