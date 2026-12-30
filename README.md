# Analyse OCR d'images de documents — vérification pédagogique

> **« simulation pédagogique, sans usage diagnostique »**
> Ce projet **ne produit aucun diagnostic médical**. Il extrait du texte d'images uploadées par **OCR** (reconnaissance optique de caractères), lit des champs chiffrés (`Libellé : valeur unité` ou colonnes de tableau) et vérifie uniquement des **règles techniques configurées** : champs obligatoires manquants, unités inconnues ou incompatibles, valeurs contradictoires, valeurs physiquement impossibles.

L'objectif principal est simple : **uploadez vos propres images (photos ou scans de documents) et analysez-les par OCR**, en choisissant un moteur **local hors ligne** (rien ne quitte votre machine) ou une **API cloud**.

Tous les anciens tests virtuels (`CASE_001`…`CASE_040`, images et transcriptions synthétiques, `manifest.csv`, `expected_status.csv`, générateur fictif, comparaison aux « statuts attendus » et tests `pytest`) ont été **supprimés**. Il n'y a **aucune transcription `.txt` de secours** : seule l'image fournie est lue par l'OCR.

---

## 1. Démarrage rapide

### Installation des dépendances Python

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

> Si vous ne voulez **que** Tesseract (ou uniquement des API cloud) et souhaitez économiser ~200 Mo de dépendances neuronales, vous pouvez retirer `rapidocr` et `onnxruntime` de `requirements.txt` avant `pip install`.

### Lancer l'interface web d'upload (recommandé)

```bash
python main.py
# ou directement :
.venv/bin/uvicorn app:app --host 127.0.0.1 --port 8000
```

Ouvrez ensuite **http://127.0.0.1:8000** dans votre navigateur :

1. Glissez-déposez une ou plusieurs images (JPG, PNG, WEBP, BMP, TIFF).
2. Choisissez le moteur OCR (`tesseract`, `rapidocr`, `ocr_space`, `mistral`, `google_vision`).
3. Choisissez éventuellement un profil de vérification (`bilan_sanguin`, `bilan_general`, `bilan_cardio`, `fiche_traumatisme`) ou laissez l'auto-détection d'une ligne `Profil : ...` dans l'image.
4. Consultez le texte OCR brut, le tableau des champs (libellé, valeur et unité **d'origine** conservés à côté de la valeur normalisée), les problèmes détectés et le statut technique.
5. Le **rapport PDF LaTeX** (`doc.tex`, une seule page A4) est **généré automatiquement** à partir des résultats OCR et **téléchargé automatiquement** dans votre navigateur. Le bouton bleu **« ⬇ Rapport PDF (LaTeX) »** permet de le retélécharger à tout moment ; les exports **TXT**, **CSV** et **JSON** restent aussi disponibles. Tous contiennent l'avertissement « simulation pédagogique, sans usage diagnostique ».

La documentation interactive de l'API REST est disponible sur **http://127.0.0.1:8000/docs**.

> **Confidentialité côté serveur** : les images uploadées sur le serveur web et les fichiers temporaires de compilation LaTeX sont placés dans des dossiers temporaires **supprimés automatiquement à la fin de chaque requête** (le PDF est renvoyé directement dans la réponse, rien n'est conservé sur le disque du serveur web). Seuls les exports générés en ligne de commande (`--image` / `--dir`) sont conservés dans `outputs/`.

### Lancer l'interface Streamlit (alternative)

Le projet propose aussi une interface **Streamlit** (`streamlit_app.py`) : scanner animé, upload d'images, 5 moteurs OCR, onglets Vérification / Vérifiés / Lot / E-mail HTML, sauvegardes classées en `verifies` et `a_verifier`.

> **Erreur `No module named streamlit` ?** Cela arrive quand on lance `/usr/bin/python3` (le Python système) au lieu du virtualenv du projet **`.venv`**. Il faut activer `.venv` (ou appeler directement `.venv/bin/python`), et y installer les dépendances :

```bash
# 1. Installer les dépendances dans .venv (streamlit, pandas, altair sont dans requirements.txt)
.venv/bin/python -m pip install -r requirements.txt

# 2. Lancer Streamlit avec le Python de .venv
source .venv/bin/activate
python -m streamlit run streamlit_app.py

# ou en une seule commande, sans activation :
.venv/bin/python -m streamlit run streamlit_app.py
```

Ouvrez ensuite **http://localhost:8501** :

- **Scanner** : importez une image (JPG, PNG, WEBP), choisissez le moteur OCR puis cliquez sur **Scanner**. Le **rapport PDF LaTeX** (`doc.tex`, une page A4) est compilé automatiquement à partir des résultats OCR et le bouton **« Rapport PDF (LaTeX) »** permet de le télécharger immédiatement (aucun fichier temporaire conservé sur le disque).
- **Sauvegarder** : chaque dossier sauvegardé dans `outputs/sauvegardes/verifies/` ou `a_verifier/` contient aussi `rapport.pdf`, automatiquement inclus dans l'**Archive .zip** (et mis à jour après vérification/correction). Un bouton de téléchargement direct du PDF est aussi présent dans l'onglet **Vérifiés**.
- **Lot complet** : déposez des images dans `data/images/inbox/`, puis cliquez sur **« Analyser le lot local »**. Les exports `resultats.csv`, `resultats.json`, `rapport_global.txt` et **« rapport.pdf (LaTeX, 1 page) »** sont téléchargeables directement.

L'interface Streamlit travaille **uniquement sur de vraies images via OCR** : il n'y a ni générateur de cas fictifs, ni transcription `.txt` de secours.

Si LaTeX n'est pas installé, les résultats OCR s'affichent normalement et un message indique comment l'installer (`bash scripts/install_latex_local.sh` pour Tectonic sans sudo, ou TeX Live).

### Utilisation en ligne de commande (CLI)

```bash
# Analyser des images précises avec Tesseract (par défaut)
python main.py --image photo_bilan.jpg --image scan_resultat.png

# Choisir RapidOCR (local neuronal) et forcer un profil
python main.py --image photo.jpg --ocr rapidocr --profile bilan_sanguin

# Analyser toutes les images d'un dossier avec une API cloud
export MISTRAL_API_KEY="votre_cle"
python main.py --dir /chemin/vers/mes_images --ocr mistral

# Sans le rapport PDF (exports TXT/CSV/JSON/PNG uniquement)
python main.py --image photo.jpg --no-pdf
```

Les fichiers produits en CLI dans `outputs/` :

- **`rapport.pdf`** : rapport PDF LaTeX d'une page généré automatiquement depuis `doc.tex` (sauf `--no-pdf` ou `pdf.enabled = false`) ;
- `rapport_global.txt` et `rapports/<nom_image>.txt` ;
- `resultats.csv` et `resultats.json` ;
- `statuts.png` et `problemes.png` ;
- `brouillon_email.txt`.

Si LaTeX n'est pas installé ou échoue, un message d'avertissement en français s'affiche et **tous les autres fichiers (TXT, CSV, JSON, PNG) sont quand même écrits**.

### Appeler l'API REST par `curl` ou Python

```bash
curl -X POST http://127.0.0.1:8000/api/analyze \
  -F "files=@photo_bilan.jpg" \
  -F "files=@scan_2.png" \
  -F "ocr_provider=tesseract" \
  -F "profile_id=bilan_sanguin"
```

Pour un moteur cloud sans exporter la variable côté serveur, vous pouvez passer la clé pour cet appel uniquement (jamais écrite sur disque ni renvoyée) :

```bash
curl -X POST http://127.0.0.1:8000/api/analyze \
  -F "files=@photo_bilan.jpg" \
  -F "ocr_provider=mistral" \
  -F "api_key=VOTRE_CLE_MISTRAL"
```

La réponse JSON de `POST /api/analyze` contient aussi :
- `pdf_base64` : le rapport PDF encodé en base64 (`null` si la génération a échoué) — à décoder en binaire pour obtenir le `.pdf` ;
- `pdf_info` : `{generated, filename, pages, engine, warnings, errors}` ;
- option de formulaire `include_pdf=false` pour demander uniquement le JSON sans compiler de PDF.

### Où mettre ma clé OCR.Space (ou Mistral / Google) ?

Quatre emplacements sont possibles, du plus simple au plus permanent (ordre de priorité : **1 > 2 > 3 > 4**) :

1. **Dans la page web (aucun fichier à modifier)** : sélectionnez `OCR.Space`, puis collez votre clé dans le champ **« Clé API pour cette analyse »** qui apparaît sous le sélecteur de moteur.
2. **Dans le fichier `.env` à la racine du projet (recommandé — jamais envoyé sur git)** :
   ```bash
   cp .env.example .env
   # puis éditez .env et écrivez : OCRSPACE_API_KEY=votre_cle
   ```
   Le fichier `.env` est relu automatiquement **à chaque requête** : même le serveur déjà lancé prend la clé en compte immédiatement, sans redémarrage.
3. **Variable d'environnement du terminal** (avant de lancer `python main.py`) : `export OCRSPACE_API_KEY="votre_cle"` (ou en CLI ponctuelle : `python main.py --image photo.jpg --ocr ocr_space --api-key "votre_cle"`).
4. **Directement dans `config.json`** : renseignez la clé `"ocr_space_api_key"` dans la section `"ocr"` :
   ```json
   "ocr": {
     "enabled": true,
     "provider": "ocr_space",
     "ocr_space_api_key": "VOTRE_CLÉ_ICI",
     ...
   }
   ```
   ⚠️ `config.json` est suivi par **git** : si vous mettez une vraie clé ici, **ne la publiez pas sur GitHub** (`git push`) — videz le champ avant de committer. Préférez `.env` pour du durable.

Variables d'environnement lues automatiquement (ou placées dans `.env`) :

```dotenv
OCRSPACE_API_KEY=votre_cle_ocr_space
MISTRAL_API_KEY=votre_cle_mistral
GOOGLE_VISION_API_KEY=votre_cle_google
# ou jeton OAuth2 :
# GOOGLE_VISION_ACCESS_TOKEN=ya29...
# Modèle Mistral alternatif (ex. OCR 3 moins cher) :
# MISTRAL_OCR_MODEL=mistral-ocr-2512
```

---

## 2. Quel OCR télécharger ? (gratuit, local, hors ligne)

Deux moteurs locaux sont **intégrés et prêts à l'emploi** dans le projet. Avec eux, **aucune image n'est envoyée sur Internet**.

### A. Tesseract OCR — le standard libre, rapide et léger (recommandé pour débuter)

- Site / documentation d'installation officielle : **https://tesseract-ocr.github.io/tessdoc/Installation**
- Code source : **https://github.com/tesseract-ocr/tesseract**
- Prix : **gratuit** (licence Apache 2.0), open source, fonctionne 100 % hors ligne.
- Langue française : installez le pack `fra` (`tesseract-ocr-fra`) en plus de l'anglais (`eng`). Configuration actuelle : `fra+eng`.

| Système | Commande ou lien de téléchargement |
|---|---|
| **Debian / Ubuntu** | `sudo apt update && sudo apt install tesseract-ocr tesseract-ocr-fra` |
| **Debian / Ubuntu SANS `sudo`** (script fourni ici) | `bash scripts/install_tesseract_local.sh` — télécharge les `.deb` avec `apt-get download`, les extrait dans `.local/tesseract/` et crée un lanceur `.local/tesseract/bin/tesseract` détecté automatiquement par le projet. |
| **macOS** (Homebrew) | `brew install tesseract tesseract-lang` |
| **Windows** | Installeur UB Mannheim : **https://github.com/UB-Mannheim/tesseract/wiki** (cocher *Additional language data → French*), ou en terminal : `winget install --id tesseract-ocr.tesseract -e` |
| **Conda / Miniconda** | `conda install -c conda-forge tesseract` |

Si Tesseract est installé dans un chemin non standard (ex. `C:\Program Files\Tesseract-OCR\tesseract.exe`), définissez la variable d'environnement `TESSERACT_CMD` :

```bash
export TESSERACT_CMD="/chemin/vers/tesseract"
```

Téléchargement direct du seul fichier de langue française (`fra.traineddata`, à copier dans le dossier `tessdata`) : **https://github.com/tesseract-ocr/tessdata_fast/raw/main/fra.traineddata**

### B. RapidOCR — OCR neuronal moderne en Python, hors ligne

- Dépôt officiel : **https://github.com/RapidAI/RapidOCR**
- Prix : **gratuit**, open source (Apache 2.0).
- Fonctionnement : réseaux de neurones (PaddleOCR convertis en ONNX, exécutés par `onnxruntime` sur CPU, sans GPU obligatoire). Le modèle de reconnaissance multilingue (latin / français) et les modèles de détection sont **inclus dans le paquet `rapidocr` ou téléchargés automatiquement au premier usage** — rien d'autre à installer côté système.

```bash
.venv/bin/pip install rapidocr onnxruntime
```

Puis choisissez `rapidocr` dans l'interface web ou avec `--ocr rapidocr`.

**Tesseract ou RapidOCR ?**
- **Tesseract** est plus rapide à l'initialisation (~0,4 s/image), très fiable sur texte imprimé net avec accents français et symboles d'unités (`g/L`, `g/dL`, `°C`).
- **RapidOCR** est plus robuste sur les photos prises à la main (angles, éclairage inégal), au prix d'un premier chargement plus long et d'occasions de confusion sur de petits symboles d'unités (`bpm` parfois mal lu).

### C. Autres OCR téléchargeables (non branchés par défaut, si vous voulez les essayer)

Ceux-ci sont gratuits et hors ligne, mais **plus lourds** ; ils ne sont pas câblés dans `documents.py` (il faudrait ajouter une fonction de dispatch) :

- **PaddleOCR** (très performant sur tableaux et documents complexes) : `pip install paddleocr paddlepaddle` — **https://github.com/PaddlePaddle/PaddleOCR** (compter ~500 Mo à 1 Go de dépendances).
- **EasyOCR** (simple d'emploi, supporte `['fr', 'en']`) : `pip install easyocr` — **https://github.com/JaidedAI/EasyOCR** (nécessite PyTorch, ~2 Go de téléchargement, modèles téléchargés au premier lancement).

---

## 3. Quelles API OCR utiliser ? (cloud, via Internet)

Trois API cloud sont **intégrées directement** dans le projet (sélectionnables dans l'interface web ou via `--ocr`). Une quatrième (**Azure AI Vision Read**) est très populaire et documentée ci-dessous si vous souhaitez l'utiliser.

> ⚠️ **Point de vigilance confidentialité** : avec une API cloud, **votre image part sur les serveurs du fournisseur via HTTPS**. N'envoyez pas de documents médicaux réels nominatifs sans base légale, consentement et cadre adapté (RGPD / hébergement de données de santé). Pour des données sensibles, préférez **Tesseract** ou **RapidOCR** en local.

### Comparatif des API OCR

| API | Identifiant dans le projet | Clé / variable d'environnement | Tarif (vérifié déc. 2026) | Limites offre gratuite / plafonds | Où obtenir la clé et doc officielle |
|---|---|---|---|---|---|
| **OCR.Space** | `ocr_space` | `OCRSPACE_API_KEY` | **Gratuit** sans carte bancaire. PRO à partir de **30 $/mois** (300 000 req/mois, fichiers 5 Mo) | Offre gratuite : **25 000 req/mois** (moteur 2) + **1 000 req/mois** (moteur 3), **500 req/jour par IP**, **fichier max 1 Mo** (le projet compresse automatiquement une copie JPEG en mémoire si > 1 Mo), PDF limité à 3 pages | Clé gratuite (reçue par e-mail) : **https://ocr.space/ocrapi/freekey** — Doc : **https://ocr.space/ocrapi** |
| **Mistral OCR** (Mistral AI, France) | `mistral` | `MISTRAL_API_KEY` (modèle modifiable via `MISTRAL_OCR_MODEL`) | `mistral-ocr-latest` (**OCR 4.1**) : **4 $ / 1 000 pages** (5 $/1 000 avec annotations structurées). Version précédente **OCR 3** (`MISTRAL_OCR_MODEL=mistral-ocr-2512`) : **2 $ / 1 000 pages** (batch divisé par 2) | Facturation à l'usage sans abonnement, mais **pas de tier gratuit permanent** garanti sur l'API payante (consulter la console pour les crédits d'essai éventuels) | Console clés : **https://console.mistral.ai/api-keys** — Doc OCR : **https://docs.mistral.ai/studio/document-processing/basic_ocr** — Tarif OCR 4.1 : **https://docs.mistral.ai/models/ocr-4-1** |
| **Google Cloud Vision** | `google_vision` | `GOOGLE_VISION_API_KEY` (ou `GOOGLE_VISION_ACCESS_TOKEN`) | **1 000 unités gratuites par mois**, puis **1,50 $ / 1 000 pages** jusqu'à 5 M/mois (`DOCUMENT_TEXT_DETECTION`) | 1 000 pages/mois gratuites (compte Google Cloud + facturation à activer sur le projet) | Console : **https://console.cloud.google.com/apis/library/vision.googleapis.com** — Doc OCR : **https://docs.cloud.google.com/vision/docs/ocr** — Prix : **https://cloud.google.com/vision/pricing** |
| **Azure AI Vision (Image Analysis 4.0 — `read`)** — *non intégré dans le code* | — (API externe REST) | Clé de ressource Azure + endpoint `Ocp-Apim-Subscription-Key` | Tier **F0 gratuit : 5 000 transactions/mois** ; au-delà, paliers payants au volume | **5 000 transactions/mois** en F0, **20 requêtes/minute** max | Doc appel REST : **https://learn.microsoft.com/en-us/azure/ai-services/computer-vision/how-to/call-analyze-image-40** — Prix : **https://azure.microsoft.com/en-us/pricing/details/computer-vision** |

Autres API cloud OCR connues (non intégrées ici) :

- **Amazon Textract** (AWS, excellent sur formulaires et tableaux, facturation par page) : **https://aws.amazon.com/textract/**
- **Mindee** (API spécialisée extraction structurée de documents) : **https://www.mindee.com/**

### Comment configurer rapidement chaque moteur intégré

1. **Tesseract (local, gratuit, sans clé)** — déjà prêt sur cette machine (installé dans `.local/tesseract` par `scripts/install_tesseract_local.sh`, détecté automatiquement). Sur une nouvelle machine :
   ```bash
   sudo apt install tesseract-ocr tesseract-ocr-fra   # ou sans sudo : bash scripts/install_tesseract_local.sh
   ```
2. **RapidOCR (local, gratuit, sans clé)** :
   ```bash
   pip install rapidocr onnxruntime
   ```
   Puis choisissez `RapidOCR` dans la liste déroulante des moteurs de l'interface.
3. **OCR.Space** :
   - Demandez une clé gratuite sur https://ocr.space/ocrapi/freekey (elle arrive par e-mail en quelques minutes).
   - Lancez le serveur en l'exportant (ou collez-la dans le champ « Clé API » de l'interface web) :
     ```bash
     export OCRSPACE_API_KEY="votre_cle"
     python main.py
     ```
4. **Mistral OCR** :
   - Créez une clé sur https://console.mistral.ai/api-keys (espace *Document AI* / facturation activée).
   - Pour utiliser OCR 3 à 2 $/1 000 pages au lieu de `mistral-ocr-latest` (OCR 4.1 à 4 $/1 000 pages) :
     ```bash
     export MISTRAL_API_KEY="votre_cle"
     export MISTRAL_OCR_MODEL="mistral-ocr-2512"   # facultatif
     python main.py
     ```
5. **Google Cloud Vision** :
   - Créez un projet sur Google Cloud Console, activez **Cloud Vision API**, créez une clé API restreinte à Vision (ou utilisez un jeton OAuth2 `gcloud auth print-access-token`).
   - Puis :
     ```bash
     export GOOGLE_VISION_API_KEY="votre_cle"
     python main.py
     ```

---

## 4. Comment fonctionne la chaîne d'analyse ?

1. **`documents.py`** : vérifie d'abord que le fichier est une image valide (ouverture et décodage Pillow ; si corrompu/vide → `rejected=True`), puis appelle le moteur OCR choisi (`run_ocr` / `extract_text_from_image`). Aucune transcription `.txt` n'est lue. Les erreurs réseau, clés absentes ou pannes OCR sont capturées dans `errors` sans interrompre le lot.
2. **`extraction.py`** : parse le texte OCR (lignes `Libellé : valeur unité`, tableaux Markdown `| ... |`, colonnes séparées par tabulations ou espaces multiples, lignes sans deux-points). Les intervalles de référence après l'unité (`0,95 g/L (0,70 - 1,10)`) sont écartés de `unit` tout en gardant la ligne source complète. Les libellés, valeurs et unités d'origine sont toujours conservés.
3. **`normalization.py`** : apparie les libellés au catalogue de 42 champs (`config.json`), convertit les unités autorisées (ex. `g/dL` → `g/L`, `°F` → `°C`) et **bloque toute unité inconnue** sans la supprimer.
4. **`validation.py`** : applique les 4 règles de `config.json` (champs obligatoires selon le profil, unités inconnues/incompatibles, valeurs contradictoires, valeurs physiquement impossibles) et produit le statut technique :
   - `COHERENT_SELON_REGLES` : aucune règle déclenchée et au moins une mesure lue ;
   - `A_VERIFIER` : au moins un problème de règle détecté (ex. OCR a mal lu `bpm` en `udq` ou lu une unité non listée comme `mmol/L`) ;
   - `NON_EVALUABLE` : OCR vide/échoué (clé API manquante, aucun texte lu) ou texte sans aucune mesure ;
   - `REJETE` : image corrompue, illisible ou exception grave isolée à cette image.
5. **`reporting.py`** et **`pdf_report.py`** : génèrent les rapports texte, CSV, JSON, graphiques PNG, brouillon d'e-mail et le rapport PDF LaTeX. Ils **ne recalculent jamais `status`** et insèrent systématiquement l'avertissement pédagogique.

### Conseils pratiques pour de vraies images

- Photographiez **bien à plat, de face, sans ombre portée ni flou**, avec une résolution suffisante (les petits caractères des unités comme `g/dL` ou `mg/L` sont les plus sensibles aux erreurs d'OCR).
- Vérifiez toujours le **texte OCR brut** affiché à côté du tableau des champs : si une valeur a été mal lue (ex. `0,95` lu `8,95`), l'outil le signale seulement si cela viole une règle technique — ce n'est **pas** une validation médicale.
- Formats acceptés : `.jpg`, `.jpeg`, `.png`, `.webp`, `.bmp`, `.tif`, `.tiff` (jusqu'à 50 images de 25 Mo max par requête HTTP).

---

## 5. Rapport PDF automatique en LaTeX (`doc.tex`)

Le projet génère un rapport **PDF LaTeX d'une seule page A4** en utilisant directement **`doc.tex` comme gabarit** (même mise en page, mêmes marges, polices, couleurs et sections). Il est produit :

- **automatiquement dans l'interface web** après chaque analyse OCR (téléchargement automatique + bouton **« ⬇ Rapport PDF (LaTeX) »**) ;
- **automatiquement en CLI** dans `outputs/rapport.pdf` lors de `save_results` (sauf `--no-pdf`) ;
- **dans l'API REST** (`POST /api/analyze`) dans le champ `pdf_base64`.

### Contenu du PDF

Le rapport reprend le design de `doc.tex` et y insère les **vrais résultats OCR du lot** :

- **En-tête** : identifiant du rapport, date du jour, moteur(s) OCR réellement utilisé(s), nombre de fichiers ;
- **1. Résumé du traitement** : nombre de documents, cohérents selon les règles, à vérifier, non évaluables / rejetés (statuts lus tels quels dans `results`, jamais recalculés) ;
- **2. Détail des documents** : nom du fichier, champs extraits (`libellé : valeur unité`), problèmes détectés par les règles (ou résultat du contrôle technique), et **statut technique exact** (`COHERENT_SELON_REGLES`, `A_VERIFIER`, `NON_EVALUABLE`, `REJETE`) ;
- **3. Extrait du texte OCR** : extrait réel du texte lu par l'OCR (échappé LaTeX de façon sûre) ;
- **4. Conclusion technique** : synthèse technique des statuts et catégories d'anomalies (sans aucune interprétation médicale) ;
- **Avertissement** : la mention **« Simulation pédagogique, sans usage diagnostique »** (avec un filet de sécurité qui la réinsère avant `\end{document}` si le bloc a été supprimé de `doc.tex`).

### Comment tenir sur une page quelle que soit la taille du lot ?

`doc.tex` n'est **jamais déformé** (marges, police, espacement et sections restent identiques). `pdf_report.py` teste plusieurs niveaux de densité de contenu (nombre de champs/problèmes détaillés par cellule) et ajuste par dichotomie le nombre de lignes de documents individuelles affichées, **vérifié par une vraie compilation LaTeX** (nombre de pages mesuré, dépassements horizontaux contrôlés) :

- si tout tient sur une page au niveau le plus riche, rien n'est tronqué ;
- pour les gros lots (ex. 25 ou 50 images), une **ligne de synthèse** indique le nombre de documents restants et renvoie aux exports CSV/JSON qui contiennent l'intégralité des champs, statuts et problèmes, tandis que le résumé (section 1) et la conclusion (section 4) comptent **tous** les documents ;
- les valeurs numériques et unités ne sont jamais coupées en deux (seuls les libellés trop longs sont abrégés), et tous les caractères OCR spéciaux (`& % $ # _ { } ~ ^ \`, accents, `œ`, `€`, `µmol/L`, `≥`…) sont convertis en commandes LaTeX sûres (aucune injection LaTeX possible).

### Jetons (`{{...}}`) disponibles dans `doc.tex`

Vous pouvez modifier les textes ou couleurs de `doc.tex` (sans toucher aux sections principales si vous voulez garder le design) ; les jetons suivants sont remplacés en une seule passe :

| Jeton | Contenu |
|---|---|
| `{{REPORT_ID}}` | Identifiant du rapport (ex. `OCR-20261230-124500`) |
| `{{DATE}}` | Date de génération (`JJ/MM/AAAA`) |
| `{{MOTEUR_OCR}}` | Libellé du ou des moteurs OCR utilisés |
| `{{NB_DOCUMENTS_TXT}}` | Nombre de fichiers avec accord pluriel (`1 fichier` / `3 fichiers`) |
| `{{NB_DOCUMENTS}}` | Nombre total de documents |
| `{{NB_COHERENTS}}` | Nombre de `COHERENT_SELON_REGLES` |
| `{{NB_A_VERIFIER}}` | Nombre de `A_VERIFIER` |
| `{{NB_NON_EVALUABLES}}` | Nombre de `NON_EVALUABLE` + `REJETE` |
| `{{ROWS_DOCUMENTS}}` | Lignes LaTeX du tableau de la section 2 (avec `\midrule` entre chaque ligne) |
| `{{OCR_EXCERPT}}` | Extrait du texte OCR pour la section 3 (lignes séparées par `\\`) |
| `{{CONCLUSIONS}}` | Paragraphe de conclusion technique de la section 4 |

Si `doc.tex` est introuvable, un gabarit de secours équivalent (intégré dans `pdf_report.py`) est utilisé automatiquement avec un avertissement.

### Installer un moteur LaTeX

Deux options au choix. L'ordre de détection automatique est :
**`LATEX_ENGINE` (variable d'environnement) ou `config["pdf"]["latex_engine"]` → `pdflatex` dans le `PATH` → `.local/tectonic/tectonic` → `tectonic` / `xelatex` / `lualatex` dans le `PATH`**.

#### Option A — TeX Live classique (`pdflatex`, avec `sudo`)

```bash
sudo apt update
sudo apt install texlive-latex-base texlive-latex-recommended texlive-latex-extra texlive-lang-french texlive-fonts-recommended
```

Dès que `pdflatex` est présent dans le `PATH`, il est utilisé automatiquement (2 passes de compilation pour les tableaux `tabularx`).

#### Option B — Tectonic sans `sudo` (installé localement dans le projet)

C'est l'option **déjà installée et fonctionnelle sur cette machine** :

```bash
bash scripts/install_latex_local.sh
```

Le script télécharge le binaire statique officiel de **Tectonic** dans `.local/tectonic/tectonic` (ignoré par git via `.local/`), sans aucun droit root. Tectonic télécharge ses paquets LaTeX à la demande dans `~/.cache/tectonic` au premier lancement (ensuite, une compilation prend moins d'une seconde).

### Réglages `config.json` (bloc `"pdf"`)

```json
"pdf": {
  "enabled": true,
  "template": "doc.tex",
  "latex_engine": "",
  "timeout_seconds": 180
}
```

- `enabled` : `false` désactive complètement la génération PDF ;
- `template` : chemin du gabarit LaTeX (`doc.tex` par défaut) ;
- `latex_engine` : chemin ou nom d'un exécutable LaTeX précis (vide = détection automatique ; la variable d'environnement `LATEX_ENGINE` a priorité) ;
- `timeout_seconds` : délai maximal accordé à une compilation LaTeX.

---

## 6. Structure des fichiers du projet

Le code est **100 % procédural** (fonctions et dictionnaires, **aucune classe**) et fonctionne **uniquement sur de vraies images via OCR** (aucun test fictif, aucune transcription `.txt` de secours, aucun script `pytest`). Les modules Python restent à la racine pour que `python main.py` et `python -m streamlit run streamlit_app.py` fonctionnent directement sans manipulation de `PYTHONPATH`.

```text
# Points d'entrée (interfaces et CLI)
main.py              # Lanceur principal : serveur web FastAPI par défaut, ou CLI --image / --dir (--no-pdf, --no-save)
app.py               # Interface web FastAPI + API REST : POST /api/analyze (PDF auto en base64), GET /api/providers
streamlit_app.py     # Interface Streamlit alternative : Scanner, Vérification, Vérifiés, Lot complet, E-mail HTML, Config

# Chaîne d'analyse OCR (pipeline unifié partagé par les deux interfaces et la CLI)
documents.py         # 5 moteurs OCR : tesseract, rapidocr, ocr_space, mistral, google_vision (sans fallback .txt)
extraction.py        # Parsing du texte OCR (lignes, tableaux, unités) et appariement au catalogue
normalization.py     # Catalogue de champs, vérification et conversion des unités
validation.py        # 4 règles techniques configurées et calcul du statut technique
pipeline.py          # Orchestration image par image (erreurs isolées) + sauvegarde des sorties (dont rapport.pdf)

# Restitution et sauvegarde
pdf_report.py        # Génération du rapport PDF LaTeX (remplissage doc.tex, compilation, 1 page garantie)
doc.tex              # Gabarit LaTeX une page A4 (mise en page du rapport) avec jetons {{...}}
reporting.py         # Rapports TXT, CSV, JSON, graphiques PNG, brouillon d'e-mail (DISCLAIMER systématique)
storage.py           # Archives locales classees verifies/ et a_verifier/ (ZIP, champs, rapport.pdf, historique JSON/CSV)

# Configuration, dépendances et documentation
common.py            # Constantes (dont DISCLAIMER), chargement config.json et .env, chemins
config.json          # Profils, 42 champs, 59 unités, conversions, règles, réglages OCR et bloc "pdf"
requirements.txt     # Dépendances Python (FastAPI/uvicorn, Streamlit/pandas/altair, OCR, Pillow, matplotlib)
.env.example         # Modèle du fichier .env (clés API OCR cloud ; le vrai .env n'est jamais commité)
.gitignore           # Exclusions git (.venv, .local, .env, outputs générés, images de lot, caches)
README.md            # Documentation complète (installation, lancement, OCR, LaTeX, architecture)

# Outils et données locales
scripts/install_tesseract_local.sh  # Installateur Tesseract + fra sans sudo dans .local/tesseract/
scripts/install_latex_local.sh      # Installateur Tectonic (LaTeX) sans sudo dans .local/tectonic/
data/images/inbox/   # Dossier où déposer des images pour le traitement par lot (contenu ignoré par git)
outputs/             # Sorties générées (CLI / lot) : rapport.pdf, TXT, CSV, JSON, PNG et sauvegardes/ (ignoré par git sauf .gitkeep)
```

> Les dossiers `.venv/` (environnement Python), `.local/` (binaires Tesseract et Tectonic) et le fichier `.env` (votre clé API) sont **locaux à votre machine** : ils ne sont pas versionnés mais sont **indispensables au fonctionnement** — ne les supprimez pas.
