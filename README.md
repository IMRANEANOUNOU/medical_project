# medical_diagnostic_demo

**Outil pédagogique de vérification et d'analyse des données extraites de
documents médicaux fictifs.**

> ⚠️ **« simulation pédagogique, sans usage diagnostique »**
> Ce programme ne produit **aucun diagnostic médical**. Il vérifie uniquement la
> cohérence de données **fictives** selon des règles explicitement configurées.

---

## 1. Présentation 

Ce projet est un **squelette** prêt à être complété par **deux étudiants
débutants**. Toutes les fonctions sont déjà déclarées (nom, paramètres, types,
docstring) mais **non implémentées** : chaque corps contient seulement

```python
raise NotImplementedError("TODO: implement this function")
```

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
├── config.json         # configuration unique
├── requirements.txt
├── README.md
├── WORK_SPLIT.md
├── data/
│   ├── manifest.csv            # 40 dossiers fictifs (CASE_001 → CASE_040)
│   ├── expected_status.csv     # statuts attendus à remplir
│   ├── images/inbox/           # images fictives (.jpg/.jpeg/.png)
│   └── transcriptions/         # transcriptions de secours (.txt)
└── outputs/                    # résultats générés (rapports, CSV, PNG)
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

**Ne jamais** utiliser de vraies données patients.

## 12. Configurer les champs, alias et unités

Tout se fait dans **`config.json`**, sans modifier le code Python :

- `fields` : identifiants de champs, libellés reconnus, synonymes, dimension,
  unités acceptées.
- `units` : unités connues et leur dimension.
- `conversions` : conversions **explicites** (facteur ou formule). On
  **n'invente jamais** de facteur et on ne convertit jamais entre dimensions
  différentes.

## 13. Ajouter un profil de document (optionnel)

La clé `profiles` de `config.json` permet de définir, pour un type de document,
les champs obligatoires/optionnels et les règles applicables. Un profil **n'est
pas obligatoire** : un document inconnu n'est jamais rejeté automatiquement.

## 14. Lancer les tests

Le squelette ne contient pas encore de tests (par choix de simplicité). Ils
pourront être ajoutés plus tard avec `pytest` :

```bash
pip install pytest
pytest
```

## 15. Lancer l'application (une fois implémentée)

```bash
python medical_diagnostic_demo/main.py          # traiter tous les dossiers
python medical_diagnostic_demo/main.py --help   # afficher l'aide
```

Les résultats seront écrits dans `outputs/` (rapports, CSV, JSON, graphiques,
brouillon d'e-mail).

## 16. Limites connues

- Projet **à l'état de squelette** : aucune fonction n'est implémentée.
- Aucune conclusion médicale, aucun seuil médical, aucune donnée réelle.
- L'OCR nécessite l'installation externe de Tesseract.
- Les conversions d'unités doivent être déclarées explicitement dans la
  configuration.
