# medical_diagnostic_demo

**Outil pédagogique de vérification et d'analyse des données extraites de
documents médicaux fictifs.**

> ⚠️ **« simulation pédagogique, sans usage diagnostique »**
> Ce programme ne produit **aucun diagnostic médical**. Il vérifie uniquement la
> cohérence de données **fictives** selon des règles explicitement configurées.

---

## 1. Présentation 

Ce projet est **implémenté et intégré** par deux développeurs (Développeur A :
documents, extraction, restitution et intégration ; Développeur B : catalogue,
normalisation, validation et règles). Le détail des tests de validation et des
8 cas de référence se trouve dans **`VALIDATION_TESTS.md`**.

Le projet est **volontairement simple** : **programmation procédurale**
(fonctions + dictionnaires), **aucune classe**, aucun héritage, aucune
abstraction inutile. Objectif : être facile à comprendre, expliquer, développer
et maintenir.

## 2. But pédagogique et limites

- Vérifier la **cohérence** de valeurs fictives (champs manquants, unités
  inconnues, valeurs contradictoires).
- **Ne jamais** produire de diagnostic, de conclusion clinique ni de
  recommandation de traitement.
- **Ne jamais** inventer de seuil médical ni de facteur de conversion.
- Toute information inconnue (champ, unité) est **conservée** et signalée,
  jamais supprimée ni interprétée de force.

## 3. Fonctionnement prévu

1. Import d'images de documents fictifs (JPG, JPEG, PNG).
2. OCR pour extraire le texte (Tesseract).
3. **Transcription de secours** si l'OCR échoue ou est indisponible.
4. Extraction de champs (libellé, valeur, unité).
5. Identification des champs via un **catalogue configurable**.
6. Normalisation des unités **uniquement** si une conversion est configurée.
7. Validation (champs manquants, unités, contradictions).
8. Moteur de règles explicite attribuant un **statut de vérification**.
9. Comparaison avec des statuts attendus.
10. Rapports, graphiques, exports CSV/JSON et brouillon d'e-mail.

## 4. Structure des dossiers

```text
medical_diagnostic_demo/
├── common.py           # fonctions et constantes partagées
├── documents.py        # images, OCR, transcription de secours     (Dév A)
├── extraction.py       # parsing du texte + appariement des champs (Dév A)
├── reporting.py        # rapports, exports, graphiques, e-mail     (Dév A)
├── normalization.py    # catalogue + normalisation des unités      (Dév B)
├── validation.py       # validation + règles + statuts attendus    (Dév B)
├── pipeline.py         # orchestration                             (partagé)
├── main.py             # ligne de commande (CLI)                   (partagé)
├── config.json         # configuration unique (champs, unités, conversions, profils, règles)
├── requirements.txt
├── README.md
├── WORK_SPLIT.md
├── VALIDATION_TESTS.md         # 8 cas de test documentés et vérifications manuelles
├── scripts/
│   └── generate_fictitious_cases.py  # régénère les 40 dossiers fictifs (.txt + .jpg)
├── tests/                      # tests unitaires (A, B) et tests d'intégration bout en bout
├── data/
│   ├── manifest.csv            # 40 dossiers fictifs (CASE_001 → CASE_040)
│   ├── expected_status.csv     # statuts attendus
│   ├── images/inbox/           # images fictives (.jpg)
│   └── transcriptions/         # transcriptions de secours (.txt)
└── outputs/                    # résultats générés (rapports, CSV, JSON, PNG, e-mail)
```

## 5. Responsabilité de chaque fichier

| Fichier | Responsabilité |
|---|---|
| `common.py` | Lecture de `config.json`, lecture CSV, résolution des chemins, constantes (avertissement, statuts). |
| `documents.py` | Lister/vérifier les images, détecter les doublons, lancer l'OCR, charger la transcription de secours. |
| `extraction.py` | Découper le texte en champs candidats, séparer valeur/unité, apparier les libellés au catalogue. |
| `normalization.py` | Charger le catalogue, indexer les libellés, vérifier/converter les unités **configurées uniquement**. |
| `validation.py` | Détecter les problèmes (champ manquant, unité inconnue, contradiction), exécuter les règles, comparer les statuts attendus. |
| `reporting.py` | Générer les rapports, exporter CSV/JSON, créer les graphiques, préparer un brouillon d'e-mail. |
| `pipeline.py` | Enchaîner toutes les étapes pour un dossier puis pour tous les dossiers. |
| `main.py` | Point d'entrée en ligne de commande. |

## 6. Répartition entre les deux développeurs

Voir **`WORK_SPLIT.md`** pour le détail complet.

- **Développeur A — Documents et restitution :** `documents.py`,
  `extraction.py`, `reporting.py`.
- **Développeur B — Données et règles :** `normalization.py`,
  `validation.py`.
- **Fichiers partagés** (une seule personne les modifie, le **Responsable de
  l'intégration** = Développeur A) : `common.py`, `pipeline.py`, `main.py`,
  `config.json`, `README.md`, `WORK_SPLIT.md`.

## 7. Environnement Python

- Python **3.11 ou plus récent**.
- Créer un environnement virtuel :

```bash
python -m venv .venv
source .venv/bin/activate      # Linux / macOS
# .venv\Scripts\activate       # Windows
```

## 8. Installation des dépendances

```bash
pip install -r requirements.txt
```

Dépendances : `Pillow` (images), `pytesseract` (OCR), `matplotlib`
(graphiques), `pytest` (tests).

## 9. Prérequis pour l'OCR (Tesseract)

Tesseract est un **logiciel externe**, à installer séparément :

- **Linux :** `sudo apt install tesseract-ocr tesseract-ocr-fra`
- **macOS :** `brew install tesseract tesseract-lang`
- **Windows :** installer Tesseract puis ajouter son dossier au `PATH`.

Si Tesseract n'est pas installé, l'application doit **continuer** en utilisant
la transcription de secours (l'OCR renvoie alors `success = False`).

## 10. Organisation des transcriptions de secours

- Un fichier `.txt` par dossier, nommé comme le dossier
  (exemple : `CASE_001.txt`) dans `data/transcriptions/`.
- Utilisé automatiquement quand l'OCR échoue ou est indisponible.
- Une transcription vide est signalée comme non exploitable.

## 11. Ajouter des dossiers fictifs

1. Ajouter une ligne dans `data/manifest.csv` (`case_id`, chemins, profil, notes).
2. Déposer l'image dans `data/images/inbox/`.
3. (Optionnel) Déposer la transcription dans `data/transcriptions/`.
4. Renseigner le statut attendu dans `data/expected_status.csv`.

Les 40 dossiers fictifs de référence (`CASE_001` → `CASE_040`) sont fournis dans
le dépôt et peuvent être régénérés à tout moment par :

```bash
python scripts/generate_fictitious_cases.py
```

**Ne jamais** utiliser de vraies données patients.

## 12. Configurer les champs, alias et unités

Tout se fait dans **`config.json`**, sans modifier le code Python :

- `fields` : identifiants de champs, libellés reconnus, synonymes, dimension,
  unités acceptées, unité cible (`target_unit`) et bornes fictives de plausibilité
  (`min_possible`, `max_possible`).
- `units` : unités connues et leur dimension.
- `conversions` : conversions **explicites** (`from`, `to`, `factor`, `offset`).
  On **n'invente jamais** de facteur et on ne convertit jamais entre dimensions
  différentes.
- `rules` : règles activables (`enabled`) des catégories `missing_field`,
  `unknown_unit`, `contradictory_values` et `impossible_value`.

## 13. Ajouter un profil de document (optionnel)

La clé `profiles` de `config.json` permet de définir, pour un type de document,
les champs obligatoires/optionnels et les règles applicables. Un profil **n'est
pas obligatoire** : un document inconnu n'est jamais rejeté automatiquement.

## 14. Lancer les tests

Les tests unitaires (A et B) et les tests d'intégration de bout en bout sont
dans `tests/` :

```bash
pip install pytest
pytest -v
```

## 15. Lancer l'application

Depuis le dossier du projet :

```bash
python main.py                              # traiter tous les dossiers (config.json)
python main.py --help                       # afficher l'aide
python main.py --config autre_config.json   # utiliser une autre configuration
```

On peut aussi lancer `python medical_diagnostic_demo/main.py` depuis le dossier
parent.

Les résultats sont écrits dans `outputs/` :

- `rapport_global.txt` et `rapports/CASE_xxx.txt` (rapports texte) ;
- `resultats.csv` et `resultats.json` (exports) ;
- `statuts.png` et `problemes.png` (graphiques) ;
- `brouillon_email.txt` (brouillon d'e-mail, jamais envoyé automatiquement).

Tous les rapports affichent **« simulation pédagogique, sans usage diagnostique »**.

## 16. Limites connues

- Aucune conclusion médicale : les statuts (`COHERENT_SELON_REGLES`,
  `A_VERIFIER`, `NON_EVALUABLE`, `REJETE`) sont uniquement des statuts
  techniques de vérification selon les règles configurées.
- Les bornes `min_possible` / `max_possible` de `config.json` servent uniquement
  à tester la règle fictive `impossible_value` : ce ne sont **pas** des normes
  médicales ni des seuils diagnostiques.
- Sans Tesseract installé, l'OCR renvoie `success = False` et le programme
  utilise automatiquement les transcriptions `.txt` de secours. Une image
  corrompue sans transcription est isolée en `REJETE` sans arrêter le lot.
- Les conversions d'unités ne sont faites que si elles sont déclarées
  explicitement dans la configuration ; toute unité inconnue bloque le calcul
  du champ concerné tout en conservant la valeur et l'unité d'origine.
