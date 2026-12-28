# Tableau des tests et validation (Projet n° 9)

> ⚠️ **« simulation pédagogique, sans usage diagnostique »**
> Ce document présente les **8 cas de test documentés** (3 cas normaux, 3 cas limites, 2 erreurs), le scénario de validation propre au sujet n° 9 et la **vérification manuelle de calculs**, conformément aux exigences du module.

---

## 1. Tableau des 8 cas de test documentés

| N° | Catégorie | Dossier / Entrée | Résultat attendu (`Statut attendu`) | Résultat obtenu (`Statut obtenu`) | Verdict |
|---|---|---|---|---|---|
| **T1** | Cas normal 1 | `CASE_001` (`bilan_general`, unités standards : `37.1 C`, `72.5 kg`, `176 cm`, `74 bpm` + champs Oui/Non) | `COHERENT_SELON_REGLES` (0 problème, 0 règle déclenchée) | `COHERENT_SELON_REGLES` (0 problème) | **PASS** |
| **T2** | Cas normal 2 | `CASE_002` (`bilan_general`, conversions physiques : `98.6 F`, `68500 g`, `1.72 m`, `Pouls : 70 bpm`) | `COHERENT_SELON_REGLES` (`37.0 C`, `68.5 kg`, `172.0 cm`, valeurs d'origine conservées) | `COHERENT_SELON_REGLES` (`37.0 C`, `68.5 kg`, `172.0 cm`) | **PASS** |
| **T3** | Cas normal 3 | `CASE_012` (`bilan_sanguin`, conversions `105 mg/dL`, `135 g/L`, `190 mg/dL` + `À jeun : Oui`) | `COHERENT_SELON_REGLES` (`1.05 g/L`, `1.90 g/L`, champ `Oui` en `not_requested`) | `COHERENT_SELON_REGLES` (`1.05 g/L`, `1.90 g/L`) | **PASS** |
| **T4** | Cas limite 1 | `CASE_009` (`bilan_general`, **image absente**, transcription de secours `.txt` valide) | Repli automatique sur `CASE_009.txt` → `COHERENT_SELON_REGLES` | `COHERENT_SELON_REGLES` (`source = transcription_file`) | **PASS** |
| **T5** | Cas limite 2 | `CASE_004` (`bilan_general`, **dossier incomplet** : champ obligatoire `Poids` absent) | Règle `RULE_MISSING_REQUIRED_FIELD` déclenchée → `A_VERIFIER` | `A_VERIFIER` (`MISSING_REQUIRED_FIELD` sur `weight`) | **PASS** |
| **T6** | Cas limite 3 | `CASE_018` (`bilan_sanguin`, **contradiction Oui/Non** : `À jeun : Oui` et `À jeun : Non`) | Règle `RULE_CONTRADICTORY_VALUES` déclenchée, deux valeurs conservées → `A_VERIFIER` | `A_VERIFIER` (`CONTRADICTORY_VALUES`, `Oui vs Non`) | **PASS** |
| **T7** | Erreur 1 | `CASE_005` (`bilan_general`, **unité inconnue** : `Poids : 70 xyz`) | Calcul du poids bloqué (`status = "blocked"`, `normalized_value = None`), `RULE_UNKNOWN_UNIT` → `A_VERIFIER` | `A_VERIFIER` (`UNKNOWN_UNIT`, calcul bloqué, valeur `70 xyz` conservée) | **PASS** |
| **T8** | Erreur 2 | `CASE_036` (`fiche_traumatisme`, **image corrompue** + transcription absente) | Dossier isolé en `REJETE` sans interrompre les 39 autres dossiers | `REJETE` (lot complet de 40 dossiers terminé sans plantage) | **PASS** |

---

## 2. Vérification du scénario obligatoire du sujet n° 9

Le sujet n° 9 impose trois vérifications explicites :
1. **« Une unité inconnue bloque le calcul concerné »** : vérifié par `CASE_005` (`70 xyz`), `CASE_015` (`1.15 blabla`), `CASE_016` (`Glycémie : 1.20 kg` — dimension incompatible), `CASE_025`, `CASE_033`, `CASE_038` → `normalized_value = None`, `status = "blocked"`, et règle `RULE_UNKNOWN_UNIT` déclenchée.
2. **« Un dossier incomplet reste à vérifier »** : vérifié par `CASE_004`, `CASE_014`, `CASE_024`, `CASE_032` → règle `RULE_MISSING_REQUIRED_FIELD` déclenchée et statut final `A_VERIFIER`.
3. **« Aucune conclusion médicale n'est produite »** : vérifié sur tous les rapports (`outputs/rapport_global.txt`, `outputs/rapports/CASE_*.txt`, `outputs/brouillon_email.txt`), qui affichent uniquement des statuts techniques (`COHERENT_SELON_REGLES`, `A_VERIFIER`, `NON_EVALUABLE`, `REJETE`) et portent la mention obligatoire **« simulation pédagogique, sans usage diagnostique »**.

---

## 3. Vérification de calculs à la main (`Calcul à la main`)

### Calcul 1 — Conversion de température (`CASE_002` : `98.6 F` → `C`)
* **Formule physique configurée (`config_proposed.json`) :**
  $$T_{°C} = T_{°F} \times \frac{5}{9} - \frac{32 \times 5}{9} = \frac{T_{°F} - 32}{1.8}$$
* **Calcul manuel :**
  $$T_{°C} = \frac{98.6 - 32}{1.8} = \frac{66.6}{1.8} = 37.0\text{ C}$$
* **Résultat obtenu par `normalization.convert_value(98.6, "F", "C", conversions)` :** `37.0` (`status = "converted"`). **Conforme.**

### Calcul 2 — Conversion de concentration (`CASE_012` : `105 mg/dL` → `g/L`)
* **Formule physique configurée :**
  $$1\text{ mg/dL} = \frac{10^{-3}\text{ g}}{10^{-1}\text{ L}} = 0.01\text{ g/L}$$
* **Calcul manuel :**
  $$105 \times 0.01 = 1.05\text{ g/L}$$
* **Résultat obtenu par `normalization.convert_value(105.0, "mg/dL", "g/L", conversions)` :** `1.05` (`status = "converted"`). **Conforme.**

---

## 4. Résultats des tests automatisés (`pytest`)

Commande exécutée :
```bash
pytest -v
```
* **Tests Développeur B (`tests/test_normalization_validation.py`) :** 12/12 réussis (`PASSED`).
* **Tests Développeur A (`tests/test_common_documents_extraction.py` + `tests/test_reporting_pipeline_main.py`) :** 29/30 réussis (`PASSED`) ; le seul échec concerne `test_run_pipeline_with_unimplemented_b_still_completes`, conçu avant l'implémentation du Développeur B pour vérifier la tolérance à `NotImplementedError`.
* **Exécution complète sur les 40 dossiers (`python3 main.py --config config_proposed.json`) :** 40/40 statuts conformes à `data/expected_status.csv`.
