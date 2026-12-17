# CHANGELOG v5.1.1 — rapport de voyage PDF (depuis v5.1)

Version **purement visuelle et informative** : aucun scénario, aucune règle, aucun fichier de configuration.

## Fichiers
| Fichier | Statut |
|---|---|
| `rapport_voyage.py` | **réécrit** (signatures publiques inchangées : `generer_pdf_voyage(resultat, run_id, chemin_pdf, evaluation=None)` et `generer_rapports(resultat, dossier_sortie, evaluation=None)`) |
| `tests_v51.py` | **+1 test** (`test_bp5_rapport_pdf_voyage_paysage`) → `11/11` |
| `CHANGELOG_v5_1_1.md` | nouveau (ce fichier) |
| tout le reste (`decision.py`, `experience.py`, `notif_llm.py`, `rules.yaml`, guide, `.env.example`…) | **inchangé** (comparé octet par octet au zip v5.1) |

Dépendance : `reportlab` (déjà utilisé par l'ancienne version) n'est **pas** dans `requirements.txt` — non modifié, car hors périmètre : `pip install reportlab`.

## Ce qui change
**Orientation :** A4 paysage pour tout le document. Polices Vera (livrée avec reportlab, aucun fichier à ajouter) : accents, « ≥ », « ° » s'impriment correctement ; repli Helvetica si Vera est absente.

**En-tête** (sauf couverture) : « TruckMind — Rapport de Voyage » à gauche, « R-S05 — 15/01/2026 » (date simulée) à droite, filet bleu. **Pied de page** : « Généré le … à HH:MM » · « Confidentiel — Usage interne » · « Page X / Y ». Le total Y est connu grâce à un canvas qui mémorise les pages (aucune dépendance, pas de variable globale).

| Page | Contenu |
|---|---|
| 1 | Couverture : titre, mission_id, bloc identité (run, date, scénario, véhicule, chauffeur, client expéditeur, destinataire, trajet, distance) |
| 2 | Synthèse : verdict VERT / JAUNE / ROUGE, score Claude, 4 chiffres clés, 3 points forts, 3 points à améliorer |
| 3 | Informations : identification (gauche), cargaison + contacts (droite), tableau « Conditions » |
| 4 | Chronologie : frise horizontale (`reportlab.graphics`) + tableau 7 colonnes (Heure, Alerte, Événement, Niveau, Action, Règle gagnante, Priorité), par blocs de 25 lignes au plus |
| 5 | Alertes détaillées (une fiche par alerte ; 1 à 3 pages selon le nombre d'alertes) — absorbe l'ancienne page 9 (capteur / valeur / seuil) |
| 6 | Bilan financier : A. coûts par alerte, groupés par famille avec sous-totaux ; B. nominal contre réel |
| 7 | Indicateurs (Objectif + Statut), graphique en barres horizontales, barre de qualité moyenne des textes |
| 8 | Évaluation Claude (page toujours présente ; indique « non fournie » sinon) |

Résultat sur les 20 runs d'une expérience régénérée : **8 à 12 pages**, **≤ 91 Ko** par PDF.

## Données : d'où elles viennent, et « — » quand elles n'existent pas
- **resultats.json :** début, steps, `plan`, décisions, mémoire par alerte (`statut`, nb d'e-mails / appels), réponses, textes envoyés, stats.
- **`evenements_textes` (alertes avec texte seulement) :** capteur, valeur, seuil, chauffeur / client / charge / valeur marchandise, impact chiffré. Une alerte sans texte (NO_ACTION / WAIT) affiche « — » pour capteur, valeur, seuil et dernier texte ; sa chaîne de décisions et ses compteurs restent affichés. La valeur et le seuil sont ceux de la **1re notification d'incident** (jamais ceux d'un texte de clôture). Un JSON de style v4 (sans `evenements_textes`) est supporté.
- **config_metier :** contacts (`CONTACTS`, lus du `.env`), limite légale, vitesse nominale, villes (Tanger → Tétouan), `PARAMS_IMPACT`.
- **catalogue :** libellé et description du scénario, `temp_cargaison_max_c` (affichée seulement si la cargaison est réfrigérée).
- **Distance :** `plan["total_km"]` ; repli sur 60 km (config) si absent.
- **Retirés** (n'existent nulle part) : météo, tendance des capteurs, page 9. **Affichés « — »** : client expéditeur, contact du chauffeur.

## Décisions de conception à connaître
1. **Durée simulée ≠ durée nominale, et ce n'est pas une avance.** Le banc d'essai arrête la simulation peu après le dernier scénario du plan : R-S01 s'arrête à 85 steps (42,5 min) alors que 240 km à 60 km/h font 240 min. L'écart est affiché tel quel avec une note explicite ; l'hypothèse « steps × 0,5 = 240 / 60 » n'est donc vérifiée pour aucun des runs inspectés.
2. **Bilan financier :** le coût d'un incident est celui calculé par `impact.py` (dernier texte de l'alerte). Une alerte sans notification n'a **pas** de coût dans le JSON : « — », non comptée. L'ancienne version les estimait avec des constantes codées en dur (30 min de retard, 50 L perdus, 10 % du coût moteur…) : les totaux peuvent donc différer d'avant. Le tableau « Nominal contre réel » classe chaque coût par **famille d'alerte** (Maintenance, Pénalités retard, Amendes, Perte froid) ; les pénalités de retard comprises dans un coût moteur/freins restent dans « Maintenance » (impact.py ne les sépare pas). Carburant nominal = distance × 30 L/100 km × prix : **hypothèse du rapport**, non mesurée. « Coût estimé » (page 2) = total « Réel ».
3. **Icônes :** les symboles ✉ ☎ ⏸ ✕ ✓ ⚠ et la flèche → n'existent pas dans la police : lettres **E / C / W / N / R** (+ pour les enchaînements) et « › ». Statuts KPI en texte (**OK / À SURVEILLER / HORS OBJECTIF**), colorés.
4. **Verdict de la page 2 :** ROUGE si anomalies > 0 (`anomalies` + `erreurs_moteur`) ou score < 6 ; JAUNE si 6 ≤ score < 8 ; VERT si score ≥ 8. **Sans évaluation fournie** : gris « NON ÉVALUÉ » (la règle demandée ne permet pas de choisir entre vert et jaune).
5. **L'évaluation Claude est unique pour toute l'expérience** : le même score, les mêmes points forts / faiblesses apparaissent dans les 20 PDF (précisé en bas de la page 8).
6. **Statut KPI du délai de 1re action** : « < 0,5 min = OK, < 1 min = À SURVEILLER ». Comme un pas de simulation dure 30 s, un délai de 0,5 min est classé « À SURVEILLER ».
7. **« Taux e-mail vs appel selon scénario »** : valeurs affichées, sans statut (aucun objectif n'est défini). **Replis sur gabarit** : compté seulement si le LLM est actif (`configuration.llm.actif`), sinon « n/a (mode gabarit) ».
8. **Pas plus de 25 lignes par tableau :** le tableau de chronologie est découpé en blocs de 25 lignes (l'en-tête est répété si un bloc passe sur une autre page).

## Vérifications (faites ici)
- `tests_decision.py` **19/19** · `tests_qualite_v5.py --long` **16/16** · `tests_v51.py` **11/11**.
- Le nouveau test échoue si on remet l'ancien `rapport_voyage.py` (il produit un PDF portrait de 7,9 Ko) ou si on repasse en portrait.
- 20 PDF (expérience complète régénérée avec les gabarits) + 3 PDF sur le vrai JSON Groq de `EXP-GROQ-TEST` ; cas limites : sans évaluation, JSON sans `evenements_textes`, run vide, run inconnu (`ValueError`), anomalie.
- Contrôle visuel (rendu en images) de R-S05, R-G1-A et R-S11.
- **Non vérifié :** ton fichier `EXP-20261212-130111-2be427` (non reçu) ; le rendu dans Acrobat / Windows (contrôlé ici avec poppler).
- `R-S05.pdf` (joint) vient du **vrai JSON Groq** de `EXP-GROQ-TEST` avec son `evaluation_claude.json` (score 8/10), pas de ton expérience de 20 runs.

## À faire de ton côté
- Guide §7quater annonce encore « 10 tests » (`10/10`) : à passer à 11 (guide non modifié ici, hors périmètre).
- Lancer sur ton `resultats.json` de 20 runs et vérifier les pages à nombreuses alertes (G1 / G2 / G3 : 10 à 12 pages).
