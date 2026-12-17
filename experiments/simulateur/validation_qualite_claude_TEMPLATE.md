---

## Test v5.1 — Expérience complète (15 scénarios + 3 groupes)

**Expérience :** EXP-20261212-130111-2be427
**Modèle :** qwen/qwen3.8-27b
**Runs :** 20 (15 seuls + 5 ordres)
**Textes :** 86 (65 LLM + 21 gabarit)
**Erreurs :** 0 | **Anomalies :** 0

### Évaluation Claude

| Indicateur | Score |
|---|---|
| **score_global** | **7.3/10** |
| quality | 7.5 |
| timing | 8.0 |
| sequencing | 7.0 |
| memory_usage | 7.0 |

### Défauts réels que la métrique ne voit pas (signalés par Claude)

| Exemple | code_score | Défaut réel |
|---|---|---|
| R-S09/DEC-0010 (appel) | 0.839 | Texte corrompu « par e il y a dix minutes » |
| R-S03/DEC-0003 (email) | 1.0/1.0/1.0 | « En retard estimé de 0 min » |
| R-S11/DEC-0001 | — | Coût 12 817 MAD > exposition 5 600 MAD |
| R-S06/DEC-0001, R-S08/DEC-0004 | 1.0 clarté | E-mails aplatis sans retours à la ligne |

### Bugs comportementaux détectés (Claude, 15 scénarios)

- **R-S06** : relance + nouvel appel après une réponse (mémoire)
- **R-S10** : récidive critique depuis lectures non confirmées
- **R-S14/R-S13** : notifications redondantes (conséquences, clôtures multiples)
- **D-32** jamais exercé, spécificité jamais exercée

### Comparaison

| Version | Scénarios | Textes | Claude | Note |
|---|---|---|---|---|
| v4 | 3 | 14 | 7.0 | FAIL 35.7% |
| v5 | 3 | 5 | 8.0 | PASS 0% |
| **v5.1** | **15** | **65** | **7.3** | **PASS mais métrique aveugle** |

**Interprétation :** la baisse 8.0 → 7.3 est une **victoire de réalisme**, pas une régression. 15 scénarios révèlent des défauts que 3 cachaient.