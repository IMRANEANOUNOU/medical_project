# Répartition du travail entre les deux développeurs

> **Note d'évolution (pivot « vraies images + OCR »)** :
> Le projet est désormais centré sur **l'upload d'images réelles analysées par OCR** (`app.py`, `main.py`, `pipeline.py`, `documents.py`).
> Les éléments liés aux tests virtuels ont été supprimés : jeu de 40 dossiers fictifs (`data/`, `CASE_*`), `manifest.csv`, `expected_status.csv`, transcriptions `.txt` de secours, `scripts/generate_fictitious_cases.py`, `tests/` (`pytest`) et `VALIDATION_TESTS.md`.
> Le tableau des rôles ci-dessous est conservé à titre indicatif pour l'organisation historique du code, mais plusieurs lignes reflètent l'ancienne architecture (notamment « transcription de secours » et « comparaison des statuts attendus », qui n'existent plus). Se référer au **`README.md`** à jour pour l'usage actuel.

Ce document évite que les deux étudiants modifient les mêmes fichiers.

> ⚠️ Rappel : « simulation pédagogique, sans usage diagnostique ».
> Aucun diagnostic médical n'est produit par ce projet.

---
 
## 1. Rôles

### Développeur A — Documents et restitution

Fichiers possédés :

```text
documents.py      # images, OCR, transcription de secours
extraction.py     # parsing du texte, appariement des champs
reporting.py      # rapports, exports CSV/JSON, graphiques, brouillon d'e-mail
```

Responsabilités : entrée des documents, OCR, transcription de secours, parsing
du texte, extraction et appariement des champs, génération des rapports, des
exports, des graphiques et du brouillon d'e-mail.

### Développeur B — Données et règles

Fichiers possédés :

```text
normalization.py  # catalogue des champs + normalisation des unités
validation.py     # validation, moteur de règles, comparaison des statuts
```

Responsabilités : catalogue des champs, compatibilité et conversion des unités,
validation des données, détection des contradictions, moteur de règles
explicite, comparaison avec les statuts attendus.

---

## 2. Fichiers partagés

Un seul développeur modifie directement ces fichiers : le **Responsable de
l'intégration**. Pour ce projet, le **Responsable de l'intégration est le
Développeur A**.

```text
common.py         # fonctions et constantes partagées
pipeline.py       # orchestration
main.py           # ligne de commande (CLI)
config.json       # configuration unique
README.md
WORK_SPLIT.md
```

Toute modification d'interface nécessaire doit être **discutée puis validée**
par le Responsable de l'intégration avant d'être appliquée. Les deux
développeurs ne modifient **jamais** un contrat partagé en même temps.

---

## 3. Tableau de répartition

| Fichier | Propriétaire | Responsabilité | Dépend de | Notes d'intégration |
|---|---|---|---|---|
| `common.py` | Responsable intégration (A) | Config, CSV, chemins, constantes | — | Modèle des constantes (avertissement, statuts). |
| `documents.py` | Développeur A | Images, OCR, transcription | `common.py` | Produit le dictionnaire « résultat de texte ». |
| `extraction.py` | Développeur A | Parsing + appariement | `common.py` | Produit les « champs extraits ». |
| `reporting.py` | Développeur A | Rapports, exports, graphiques, e-mail | `common.py` | Ne calcule **jamais** le statut ; contient l'avertissement. |
| `normalization.py` | Développeur B | Catalogue + unités | `common.py` | Produit les « champs normalisés ». |
| `validation.py` | Développeur B | Validation, règles, statuts attendus | `common.py` | Produit les « problèmes » et le statut. |
| `pipeline.py` | Responsable intégration (A) | Orchestration | tous les modules | Assemble les étapes sans dupliquer la logique. |
| `main.py` | Responsable intégration (A) | CLI | `pipeline.py` | Point d'entrée. |
| `config.json` | Responsable intégration (A) | Configuration | — | Champs, unités, conversions, règles, profils. |
| `data/manifest.csv` | Responsable intégration (A) | 40 dossiers fictifs | — | `CASE_001` → `CASE_040`. |
| `data/expected_status.csv` | Responsable intégration (A) | Statuts attendus | — | À remplir. |
| `README.md` / `WORK_SPLIT.md` | Responsable intégration (A) | Documentation | — | Français. |

Aucun fichier n'a deux propriétaires.

---

## 4. Contrats d'interface (à respecter absolument)

1. **Extraction → validation** : l'extraction renvoie des dictionnaires « champ
   extrait » standardisés ; la validation n'a pas besoin de relire l'OCR brut.
2. **Normalisation** : le normaliseur reçoit des champs extraits et la
   configuration des unités, et renvoie des « champs normalisés ».
3. **Validation → règles** : la validation produit des problèmes structurés ; le
   moteur de règles les consomme sans relire le texte brut.
4. **Règles → rapports** : le moteur de règles produit le statut ; `reporting.py`
   ne le **recalcule jamais**.
5. **Données d'origine** : libellé, valeur et unité d'origine restent toujours
   accessibles.
6. **Inconnu** : un champ ou une unité inconnu n'est **jamais** supprimé ni
   interprété de force.
7. **Erreurs** : l'échec d'un dossier **n'interrompt pas** le traitement des
   autres dossiers.
8. **Aucun résultat** : chaque fonction documente son comportement sur les
   entrées et résultats vides.

---

## 5. Flux Git recommandé

1. Se mettre d'abord d'accord sur les structures de données partagées
   (dictionnaires décrits dans les docstrings).
2. Chaque développeur travaille sur sa propre branche.
3. Chaque développeur n'implémente que ses fichiers assignés.
4. Chaque développeur relie et vérifie ses propres fonctions.
5. Le Responsable de l'intégration vérifie les interfaces.
6. On fusionne les modules indépendants.
7. On vérifie que l'ensemble fonctionne (test d'intégration).
8. On corrige les problèmes d'interface **sans** modifier au hasard le code de
   l'autre développeur.

---

## 6. Listes de vérification

### Développeur A

- [ ] Implémenter `documents.py` (`list_image_files`, `run_ocr`, ...).
- [ ] Implémenter `extraction.py` (`parse_text`, `match_label`, ...).
- [ ] Implémenter `reporting.py` (rapports, exports, graphiques, e-mail).
- [ ] Vérifier que chaque rapport contient l'avertissement obligatoire.
- [ ] Ne jamais calculer de statut dans `reporting.py`.
- [ ] Relire `pipeline.py` et `main.py` (fichiers partagés dont il est
      responsable).

### Développeur B

- [ ] Implémenter `normalization.py` (catalogue, unités, conversions).
- [ ] Implémenter `validation.py` (problèmes, règles, statuts attendus).
- [ ] Vérifier qu'une unité inconnue **bloque** le calcul concerné.
- [ ] Vérifier qu'aucune conversion n'est inventée.
- [ ] Conserver toujours les valeurs et unités d'origine.
- [ ] Prévenir le Responsable de l'intégration avant toute modification
      d'interface.

---

## 7. Le point clé

Le critère de réussite **n'est pas** une application médicale fonctionnelle.
Le critère de réussite est un **squelette complet, cohérent, documenté et sans
conflit**, que deux débutants peuvent implémenter indépendamment.
