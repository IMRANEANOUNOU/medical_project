"""Lecture OCR des images uploadées (locales ou via API cloud).

Aucune classe n'est utilisée : uniquement des fonctions et des dictionnaires.

Cinq moteurs OCR sont proposés (sélection via ``config["ocr"]["provider"]`` ou
l'argument ``provider``) :

- ``tesseract``     : local, hors ligne, gratuit (binaire Tesseract + pytesseract) ;
- ``rapidocr``      : local, hors ligne, gratuit (RapidOCR + ONNX Runtime, modèle FR) ;
- ``ocr_space``     : API cloud OCR.Space (clé ``OCRSPACE_API_KEY``) ;
- ``mistral``       : API cloud Mistral OCR (clé ``MISTRAL_API_KEY``) ;
- ``google_vision`` : API cloud Google Cloud Vision (``GOOGLE_VISION_API_KEY`` ou
  ``GOOGLE_VISION_ACCESS_TOKEN``).

Il n'y a AUCUNE transcription ``.txt`` de secours : l'analyse repose uniquement
sur l'OCR de l'image fournie. Aucune clé API n'est écrite en dur ni sauvegardée.

Forme du dictionnaire « résultat de texte » ::

    {
        "text": str,          # texte obtenu (ou "")
        "success": bool,      # True si du texte exploitable a été obtenu
        "source": str,        # "image_ocr" ou "unknown"
        "provider": str,      # moteur OCR utilisé
        "warnings": list,     # avertissements (chaînes en français)
        "errors": list,       # erreurs (chaînes en français)
        "rejected": bool,     # optionnel : True si l'image est corrompue
    }

« simulation pédagogique, sans usage diagnostique ».
"""

from __future__ import annotations

import base64
import hashlib
import importlib.util
import io
import logging
import os
import re
import shutil
import statistics
from typing import Any

from common import PROJECT_DIR, load_dotenv_if_present

EXTENSIONS_IMAGES_DEFAUT = [".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tif", ".tiff"]

# Métadonnées publiques des moteurs (jamais de secret ici).
OCR_PROVIDERS: dict[str, dict[str, Any]] = {
    "tesseract": {
        "label": "Tesseract (local, hors ligne)",
        "kind": "local",
        "key_env": None,
        "description": "OCR classique de Tesseract sur votre machine. Gratuit, rapide et privé : aucune image ne quitte l'ordinateur.",
        "privacy_note": "100 % local : les images restent sur votre machine.",
        "setup_hint": "sudo apt install tesseract-ocr tesseract-ocr-fra (ou bash scripts/install_tesseract_local.sh sans sudo).",
        "docs_url": "https://tesseract-ocr.github.io/tessdoc/Installation",
    },
    "rapidocr": {
        "label": "RapidOCR neuronal (local, hors ligne)",
        "kind": "local",
        "key_env": None,
        "description": "OCR neuronal léger (RapidOCR + ONNX Runtime, modèle multilingue PP-OCRv6 adapté au français). Gratuit et hors ligne.",
        "privacy_note": "100 % local : les images restent sur votre machine.",
        "setup_hint": ".venv/bin/pip install rapidocr onnxruntime (modèles téléchargés automatiquement au 1er usage).",
        "docs_url": "https://github.com/RapidAI/RapidOCR",
    },
    "ocr_space": {
        "label": "OCR.Space (API cloud, offre gratuite)",
        "kind": "cloud",
        "key_env": "OCRSPACE_API_KEY",
        "description": "API REST OCR.Space (moteur 2 par défaut). Offre gratuite généreuse sans carte bancaire, clé obtenue par e-mail.",
        "privacy_note": "Cloud : l'image (ou une copie compressée < 1 Mo) est envoyée par HTTPS à OCR.Space.",
        "setup_hint": "Clé gratuite sur https://ocr.space/ocrapi/freekey puis : export OCRSPACE_API_KEY=votre_cle",
        "docs_url": "https://ocr.space/ocrapi",
    },
    "mistral": {
        "label": "Mistral OCR (API cloud)",
        "kind": "cloud",
        "key_env": "MISTRAL_API_KEY",
        "description": "API Mistral OCR (mistral-ocr-latest, OCR 4.1). Très performant sur les tableaux et documents complexes.",
        "privacy_note": "Cloud : l'image est envoyée par HTTPS à Mistral AI (api.mistral.ai).",
        "setup_hint": "Clé sur https://console.mistral.ai/api-keys puis : export MISTRAL_API_KEY=votre_cle",
        "docs_url": "https://docs.mistral.ai/studio/document-processing/basic_ocr",
    },
    "google_vision": {
        "label": "Google Cloud Vision (API cloud)",
        "kind": "cloud",
        "key_env": "GOOGLE_VISION_API_KEY",
        "description": "API Google Cloud Vision DOCUMENT_TEXT_DETECTION. 1 000 pages gratuites par mois (hors promo, compte Google Cloud requis).",
        "privacy_note": "Cloud : l'image est envoyée par HTTPS à Google Cloud (vision.googleapis.com).",
        "setup_hint": "export GOOGLE_VISION_API_KEY=votre_cle (ou GOOGLE_VISION_ACCESS_TOKEN pour OAuth2).",
        "docs_url": "https://docs.cloud.google.com/vision/docs/ocr",
    },
}

# Cache du moteur RapidOCR (initialisation coûteuse faite une seule fois).
_MOTEURS_RAPIDOCR: dict[str, Any] = {}


def _normaliser_extensions(extensions: list[str] | None) -> set[str]:
    """Normalise une liste d'extensions en minuscules avec point initial."""
    resultat = set()
    for ext in extensions or EXTENSIONS_IMAGES_DEFAUT:
        ext = str(ext or "").strip().lower()
        if ext and not ext.startswith("."):
            ext = "." + ext
        if ext:
            resultat.add(ext)
    return resultat


def get_supported_extensions(config: dict | None = None) -> list[str]:
    """Renvoie les extensions d'images autorisées par la configuration."""
    config = config or {}
    exts = (config.get("images") or {}).get("extensions") or EXTENSIONS_IMAGES_DEFAUT
    return sorted(_normaliser_extensions(exts))


def resoudre_chemin_local(path: str | None) -> str | None:
    """Résout un chemin éventuellement relatif au dossier du projet."""
    if not path:
        return None
    if os.path.exists(path) or os.path.isabs(path):
        return path
    candidat = os.path.join(PROJECT_DIR, path)
    if os.path.exists(candidat):
        return candidat
    return path


def list_image_files(images_dir: str, extensions: list[str] | None = None) -> list[str]:
    """Liste les fichiers images présents dans un dossier, triés par nom.

    Raises:
        FileNotFoundError: Si le dossier n'existe pas.
    """
    if not os.path.isdir(images_dir):
        raise FileNotFoundError(f"Le dossier d'images n'existe pas : {images_dir}")

    exts = _normaliser_extensions(extensions)
    trouvees = []
    for nom in os.listdir(images_dir):
        chemin = os.path.join(images_dir, nom)
        if os.path.isfile(chemin) and os.path.splitext(nom)[1].lower() in exts:
            trouvees.append(chemin)
    return sorted(trouvees, key=lambda p: os.path.basename(p))


def is_supported_image(path: str, extensions: list[str] | None = None) -> bool:
    """Vérifie qu'un fichier existe et que son extension est acceptée."""
    if not path or not os.path.isfile(path):
        return False
    return os.path.splitext(path)[1].lower() in _normaliser_extensions(extensions)


def compute_file_hash(path: str, algorithm: str = "sha256") -> str:
    """Calcule l'empreinte SHA-256 d'un fichier pour détecter les doublons."""
    hachage = hashlib.new(algorithm)
    try:
        with open(path, "rb") as fichier:
            while True:
                morceau = fichier.read(65536)
                if not morceau:
                    break
                hachage.update(morceau)
    except FileNotFoundError:
        raise
    except OSError as exc:
        raise OSError(f"Impossible de lire le fichier '{path}' : {exc}") from exc
    return hachage.hexdigest()


def find_duplicate_images(paths: list[str]) -> dict[str, list[str]]:
    """Regroupe les images identiques (même empreinte présente > 1 fois)."""
    groupes: dict[str, list[str]] = {}
    for chemin in paths or []:
        try:
            empreinte = compute_file_hash(chemin)
        except OSError:
            continue
        groupes.setdefault(empreinte, []).append(chemin)
    return {empreinte: chemins for empreinte, chemins in groupes.items() if len(chemins) > 1}


def resoudre_commande_tesseract(config: dict | None = None) -> str | None:
    """Trouve l'exécutable Tesseract (config, env, PATH, puis ``.local/tesseract``)."""
    ocr_cfg = (config or {}).get("ocr") or {}
    candidats = [
        os.environ.get("TESSERACT_CMD"),
        ocr_cfg.get("tesseract_cmd"),
        shutil.which("tesseract"),
        os.path.join(PROJECT_DIR, ".local", "tesseract", "bin", "tesseract"),
    ]
    for cand in candidats:
        if cand and isinstance(cand, str):
            chemin = cand.strip()
            if os.path.isfile(chemin) and os.access(chemin, os.X_OK):
                return os.path.abspath(chemin)
            trouve = shutil.which(chemin)
            if trouve:
                return trouve
    return None


def get_providers_status(config: dict | None = None) -> list[dict]:
    """Décrit les moteurs OCR pour l'interface (disponibilité, sans secret)."""
    config = config or {}
    load_dotenv_if_present()
    ocr_cfg = config.get("ocr") or {}
    cles_config = {
        "ocr_space": "ocr_space_api_key",
        "mistral": "mistral_api_key",
        "google_vision": "google_vision_api_key",
    }
    infos = []
    for pid, meta in OCR_PROVIDERS.items():
        entree = dict(meta)
        entree["id"] = pid
        key_env = meta.get("key_env")
        entree["key_configured"] = bool(key_env and os.environ.get(key_env, "").strip())
        cle_cfg_nom = cles_config.get(pid)
        if not entree["key_configured"] and cle_cfg_nom:
            entree["key_configured"] = bool(str(ocr_cfg.get(cle_cfg_nom) or "").strip())
        if pid == "google_vision" and not entree["key_configured"]:
            entree["key_configured"] = bool(os.environ.get("GOOGLE_VISION_ACCESS_TOKEN", "").strip())

        if pid == "tesseract":
            entree["available"] = resoudre_commande_tesseract(config) is not None
        elif pid == "rapidocr":
            entree["available"] = (
                importlib.util.find_spec("rapidocr") is not None
                and importlib.util.find_spec("onnxruntime") is not None
            )
        else:
            entree["available"] = True
        infos.append(entree)
    return infos


def _verifier_image_decodable(image_path: str) -> dict:
    """Vérifie que l'image existe et se décode réellement avec Pillow.

    Renvoie ``{"ok": True}`` ou ``{"ok": False, "rejected": True, "error": ...}``.
    """
    if not image_path or not os.path.isfile(image_path):
        return {
            "ok": False,
            "rejected": False,
            "error": f"Image introuvable ou inexistante : {image_path}",
        }
    if os.path.getsize(image_path) == 0:
        return {
            "ok": False,
            "rejected": True,
            "error": f"Image corrompue ou illisible : le fichier '{image_path}' est vide (0 octet).",
        }
    try:
        from PIL import Image

        with Image.open(image_path) as image:
            image.load()
    except Exception as exc:
        return {
            "ok": False,
            "rejected": True,
            "error": f"Image corrompue ou illisible : '{image_path}' ({type(exc).__name__}: {exc})",
        }
    return {"ok": True}


def _ocr_tesseract(image_path: str, language: str, config: dict) -> dict:
    """Exécute Tesseract en local sur l'image."""
    ocr_cfg = config.get("ocr") or {}
    sortie = {"text": "", "warnings": [], "errors": []}

    cmd = resoudre_commande_tesseract(config)
    if not cmd:
        sortie["errors"].append(
            "Tesseract n'est pas installé ou est introuvable. "
            "Installez-le avec : sudo apt install tesseract-ocr tesseract-ocr-fra "
            "ou sans sudo : bash scripts/install_tesseract_local.sh "
            "(ou choisissez le moteur 'rapidocr' / une API cloud)."
        )
        return sortie

    try:
        import pytesseract
    except ImportError as exc:
        sortie["errors"].append(f"Bibliothèque pytesseract non disponible : {exc}")
        return sortie

    pytesseract.pytesseract.tesseract_cmd = cmd

    langues_demandees = [l.strip() for l in (language or "fra+eng").split("+") if l.strip()]
    langue_effective = "+".join(langues_demandees) or "eng"
    try:
        langues_installees = set(pytesseract.get_languages(config=""))
        retenues = [l for l in langues_demandees if l in langues_installees]
        manquantes = [l for l in langues_demandees if l not in langues_installees]
        if manquantes:
            sortie["warnings"].append(
                "Langue(s) Tesseract non installée(s) ignorée(s) : "
                + ", ".join(manquantes)
                + ". Installez le paquet correspondant (ex. tesseract-ocr-fra)."
            )
        if retenues:
            langue_effective = "+".join(retenues)
        elif "eng" in langues_installees:
            langue_effective = "eng"
            sortie["warnings"].append("Repli sur la langue Tesseract 'eng' (langues demandées absentes).")
    except Exception:
        # Si --list-langs échoue, on tente quand même la langue demandée.
        pass

    psm = str(ocr_cfg.get("tesseract_psm", 6)).strip() or "6"
    tesseract_config = f"--psm {psm}" if psm.isdigit() else "--psm 6"

    try:
        from PIL import Image

        with Image.open(image_path) as image:
            texte = pytesseract.image_to_string(image, lang=langue_effective, config=tesseract_config)
        sortie["text"] = (texte or "").strip()
    except Exception as exc:
        sortie["errors"].append(f"Échec de l'OCR Tesseract sur '{image_path}' : {exc}")
    return sortie


def _reconstruire_lignes_boites(boxes: Any, txts: Any) -> str:
    """Reconstruit des lignes lisibles à partir des boîtes détectées par RapidOCR.

    Les éléments d'une même ligne horizontale sont triés de gauche à droite ; un
    grand écart horizontal devient une tabulation (colonne de tableau).
    """
    elements = []
    if boxes is None or txts is None:
        return ""
    for boite, texte in zip(list(boxes), list(txts)):
        texte_propre = str(texte or "").strip()
        if not texte_propre:
            continue
        xs = [float(p[0]) for p in boite]
        ys = [float(p[1]) for p in boite]
        x_min, x_max = min(xs), max(xs)
        y_min, y_max = min(ys), max(ys)
        elements.append(
            {
                "x_min": x_min,
                "x_max": x_max,
                "y_centre": (y_min + y_max) / 2.0,
                "hauteur": max(1.0, y_max - y_min),
                "texte": texte_propre,
            }
        )
    if not elements:
        return ""

    hauteur_med = max(8.0, float(statistics.median(e["hauteur"] for e in elements)))
    elements.sort(key=lambda e: (e["y_centre"], e["x_min"]))

    lignes: list[list[dict]] = []
    moyennes_y: list[float] = []
    tolerance = max(8.0, 0.6 * hauteur_med)
    for el in elements:
        place = False
        for i, ligne in enumerate(lignes):
            if abs(el["y_centre"] - moyennes_y[i]) <= tolerance:
                ligne.append(el)
                moyennes_y[i] = sum(x["y_centre"] for x in ligne) / len(ligne)
                place = True
                break
        if not place:
            lignes.append([el])
            moyennes_y.append(el["y_centre"])

    paires = sorted(zip(moyennes_y, lignes), key=lambda p: p[0])
    largeur_char = max(5.0, hauteur_med * 0.55)
    seuil_colonne = 2.5 * largeur_char

    resultat_lignes = []
    for _, ligne in paires:
        ligne.sort(key=lambda e: e["x_min"])
        morceaux: list[str] = []
        for idx, el in enumerate(ligne):
            if idx == 0:
                morceaux.append(el["texte"])
            else:
                ecart = el["x_min"] - ligne[idx - 1]["x_max"]
                separateur = "\t" if ecart > seuil_colonne else " "
                morceaux.append(separateur + el["texte"])
        resultat_lignes.append("".join(morceaux).strip())
    return "\n".join(l for l in resultat_lignes if l)


def _ocr_rapidocr(image_path: str, config: dict) -> dict:
    """Exécute RapidOCR (ONNX Runtime) en local sur l'image."""
    ocr_cfg = config.get("ocr") or {}
    sortie = {"text": "", "warnings": [], "errors": []}

    try:
        from rapidocr import ModelType, RapidOCR
    except ImportError as exc:
        sortie["errors"].append(
            f"RapidOCR non installé ({exc}). Installez-le avec : "
            ".venv/bin/pip install rapidocr onnxruntime"
        )
        return sortie

    langue = str(ocr_cfg.get("rapidocr_lang") or "fr").strip() or "fr"
    model_type = str(ocr_cfg.get("rapidocr_model_type") or "small").strip().lower() or "small"
    cle_cache = f"{langue}|{model_type}"

    try:
        logging.getLogger("RapidOCR").setLevel(logging.WARNING)
        try:
            import colorlog

            for handler in logging.getLogger("RapidOCR").handlers:
                handler.setLevel(logging.WARNING)
        except Exception:
            pass

        if cle_cache not in _MOTEURS_RAPIDOCR:
            params = {"Rec.lang_type": langue}
            if model_type in ("tiny", "small", "medium", "mobile", "server"):
                params["Rec.model_type"] = ModelType(model_type)
            _MOTEURS_RAPIDOCR[cle_cache] = RapidOCR(params=params)
        moteur = _MOTEURS_RAPIDOCR[cle_cache]
        res = moteur(image_path)
        boxes = getattr(res, "boxes", None)
        txts = getattr(res, "txts", None)
        if boxes is not None and txts is not None and len(txts) > 0:
            sortie["text"] = _reconstruire_lignes_boites(boxes, txts)
        else:
            sortie["text"] = ""
    except Exception as exc:
        sortie["errors"].append(f"Échec de l'OCR RapidOCR sur '{image_path}' : {type(exc).__name__}: {exc}")
    return sortie


def _cle_api(config: dict, nom_env: str, api_key_override: str | None, cle_config: str) -> str:
    """Récupère une clé API sans jamais l'écrire en dur ni la journaliser."""
    load_dotenv_if_present()
    if api_key_override and api_key_override.strip():
        return api_key_override.strip()
    ocr_cfg = config.get("ocr") or {}
    valeur_config = ocr_cfg.get(cle_config)
    if valeur_config and str(valeur_config).strip():
        return str(valeur_config).strip()
    return (os.environ.get(nom_env) or "").strip()


def _preparer_upload_ocr_space(image_path: str, max_octets: int) -> tuple[bytes, str, str | None]:
    """Prépare le contenu pour OCR.Space (limite gratuite de 1 Mo par fichier).

    Si l'image dépasse ``max_octets``, une copie JPEG compressée/réduite est créée
    en mémoire. Le fichier original sur disque n'est jamais modifié.

    Returns:
        ``(contenu_bytes, nom_fichier, avertissement_ou_None)``.
    """
    taille = os.path.getsize(image_path)
    nom_base = os.path.basename(image_path)
    with open(image_path, "rb") as f:
        contenu = f.read()
    if taille <= max_octets:
        return contenu, nom_base, None

    from PIL import Image

    avertissement = (
        f"Image de {taille / (1024 * 1024):.2f} Mo supérieure à la limite gratuite OCR.Space "
        "(1 Mo) : une copie JPEG compressée a été envoyée (fichier original inchangé)."
    )
    with Image.open(image_path) as image:
        image = image.convert("RGB")
        for qualite in (85, 70, 55, 40):
            tampon = io.BytesIO()
            image.save(tampon, format="JPEG", quality=qualite, optimize=True)
            if tampon.tell() <= max_octets:
                return tampon.getvalue(), (os.path.splitext(nom_base)[0] + ".jpg"), avertissement
            image.thumbnail((int(image.width * 0.85), int(image.height * 0.85)))

    raise ValueError(
        "Impossible de compresser l'image sous la limite de 1 Mo de l'offre gratuite OCR.Space. "
        "Utilisez un autre moteur OCR (tesseract, rapidocr, mistral, google_vision)."
    )


def _ocr_ocr_space(image_path: str, config: dict, api_key_override: str | None) -> dict:
    """Appelle l'API OCR.Space (POST multipart https://api.ocr.space/parse/image)."""
    ocr_cfg = config.get("ocr") or {}
    sortie = {"text": "", "warnings": [], "errors": []}

    cle = _cle_api(config, "OCRSPACE_API_KEY", api_key_override, "ocr_space_api_key")
    if not cle:
        sortie["errors"].append(
            "Clé API OCR.Space manquante. Obtenez une clé gratuite sur "
            "https://ocr.space/ocrapi/freekey puis définissez OCRSPACE_API_KEY "
            "(export OCRSPACE_API_KEY=votre_cle) ou saisissez-la dans l'interface."
        )
        return sortie

    langue_cfg = str(ocr_cfg.get("ocr_space_language") or "fre").strip().lower()
    correspondance = {"fra": "fre", "fr": "fre", "fre": "fre", "eng": "eng", "en": "eng"}
    langue_api = correspondance.get(langue_cfg, langue_cfg or "fre")
    moteur = str(ocr_cfg.get("ocr_space_engine") or "2").strip() or "2"
    timeout = float(ocr_cfg.get("api_timeout_seconds") or 60)

    try:
        contenu, nom_envoi, avert = _preparer_upload_ocr_space(image_path, 950_000)
        if avert:
            sortie["warnings"].append(avert)
    except Exception as exc:
        sortie["errors"].append(f"Préparation de l'image pour OCR.Space impossible : {exc}")
        return sortie

    try:
        import requests

        reponse = requests.post(
            "https://api.ocr.space/parse/image",
            files={"file": (nom_envoi, contenu)},
            data={
                "language": langue_api,
                "OCREngine": moteur,
                "scale": "true",
                "isTable": "true",
            },
            headers={"apikey": cle},
            timeout=timeout,
        )
    except Exception as exc:
        sortie["errors"].append(f"Connexion à l'API OCR.Space impossible : {type(exc).__name__}: {exc}")
        return sortie

    if reponse.status_code != 200:
        extrait = (reponse.text or "")[:300].replace("\n", " ")
        sortie["errors"].append(f"API OCR.Space : erreur HTTP {reponse.status_code} — {extrait}")
        return sortie

    try:
        donnees = reponse.json()
    except Exception:
        sortie["errors"].append("API OCR.Space : réponse JSON invalide.")
        return sortie

    if donnees.get("IsErroredOnProcessing"):
        messages = donnees.get("ErrorMessage") or donnees.get("ErrorDetails") or ["erreur non précisée"]
        if isinstance(messages, str):
            messages = [messages]
        sortie["errors"].append("API OCR.Space a refusé le traitement : " + " ; ".join(str(m) for m in messages))
        return sortie

    morceaux = []
    for page in donnees.get("ParsedResults") or []:
        if isinstance(page, dict) and page.get("ParsedText"):
            morceaux.append(str(page["ParsedText"]).strip())
    sortie["text"] = "\n\n".join(m for m in morceaux if m).strip()
    return sortie


def _nettoyer_markdown_ocr(markdown: str) -> str:
    """Convertit le Markdown d'un OCR (tableaux ``| a | b |``) en texte tabulé."""
    lignes_propres = []
    for ligne in (markdown or "").splitlines():
        brute = ligne.strip()
        if not brute:
            lignes_propres.append("")
            continue
        if "|" in brute:
            cellules = [c.strip() for c in brute.strip("|").split("|")]
            non_vides = [c for c in cellules if c]
            if non_vides and all(re.fullmatch(r":?-{2,}:?", c.replace(" ", "")) for c in non_vides):
                continue  # ligne de séparation Markdown |---|---|
            brut_joint = "\t".join(cellules)
            if brut_joint.strip():
                lignes_propres.append(brut_joint)
                continue
        brute = re.sub(r"^#{1,6}\s+", "", brute)
        lignes_propres.append(brute)
    texte = "\n".join(lignes_propres)
    texte = re.sub(r"\n{3,}", "\n\n", texte)
    return texte.strip()


def _ocr_mistral(image_path: str, config: dict, api_key_override: str | None) -> dict:
    """Appelle l'API Mistral OCR (POST https://api.mistral.ai/v1/ocr)."""
    ocr_cfg = config.get("ocr") or {}
    sortie = {"text": "", "warnings": [], "errors": []}

    cle = _cle_api(config, "MISTRAL_API_KEY", api_key_override, "mistral_api_key")
    if not cle:
        sortie["errors"].append(
            "Clé API Mistral manquante. Créez une clé sur https://console.mistral.ai/api-keys "
            "puis définissez MISTRAL_API_KEY (export MISTRAL_API_KEY=votre_cle) "
            "ou saisissez-la dans l'interface."
        )
        return sortie

    modele = (
        os.environ.get("MISTRAL_OCR_MODEL")
        or ocr_cfg.get("mistral_model")
        or "mistral-ocr-latest"
    )
    timeout = float(ocr_cfg.get("api_timeout_seconds") or 90)

    try:
        with open(image_path, "rb") as f:
            brut = f.read()
        from PIL import Image

        with Image.open(image_path) as im:
            fmt = (im.format or "PNG").lower()
        mime = "image/jpeg" if fmt in ("jpg", "jpeg") else f"image/{fmt}"
        b64 = base64.b64encode(brut).decode("ascii")
        data_uri = f"data:{mime};base64,{b64}"
    except Exception as exc:
        sortie["errors"].append(f"Encodage de l'image pour Mistral impossible : {exc}")
        return sortie

    try:
        import requests

        reponse = requests.post(
            "https://api.mistral.ai/v1/ocr",
            headers={
                "Authorization": f"Bearer {cle}",
                "Content-Type": "application/json",
            },
            json={
                "model": modele,
                "document": {"type": "image_url", "image_url": data_uri},
                "include_image_base64": False,
            },
            timeout=timeout,
        )
    except Exception as exc:
        sortie["errors"].append(f"Connexion à l'API Mistral impossible : {type(exc).__name__}: {exc}")
        return sortie

    if reponse.status_code != 200:
        extrait = (reponse.text or "")[:300].replace("\n", " ")
        sortie["errors"].append(
            f"API Mistral OCR : erreur HTTP {reponse.status_code} — {extrait} "
            "(vérifiez la clé, le quota et le modèle configuré)."
        )
        return sortie

    try:
        donnees = reponse.json()
    except Exception:
        sortie["errors"].append("API Mistral OCR : réponse JSON invalide.")
        return sortie

    pages = []
    for page in donnees.get("pages") or []:
        if isinstance(page, dict) and page.get("markdown"):
            pages.append(str(page["markdown"]))
    sortie["text"] = _nettoyer_markdown_ocr("\n\n".join(pages))
    return sortie


def _ocr_google_vision(image_path: str, config: dict, api_key_override: str | None) -> dict:
    """Appelle Google Cloud Vision (POST /v1/images:annotate, DOCUMENT_TEXT_DETECTION)."""
    ocr_cfg = config.get("ocr") or {}
    sortie = {"text": "", "warnings": [], "errors": []}

    token_oauth = (os.environ.get("GOOGLE_VISION_ACCESS_TOKEN") or "").strip()
    cle = _cle_api(config, "GOOGLE_VISION_API_KEY", api_key_override, "google_vision_api_key")
    if not token_oauth and not cle:
        sortie["errors"].append(
            "Identifiants Google Cloud Vision manquants. Définissez GOOGLE_VISION_API_KEY "
            "(ou GOOGLE_VISION_ACCESS_TOKEN pour un jeton OAuth2) ou saisissez la clé dans l'interface."
        )
        return sortie

    timeout = float(ocr_cfg.get("api_timeout_seconds") or 60)
    try:
        with open(image_path, "rb") as f:
            b64 = base64.b64encode(f.read()).decode("ascii")
    except Exception as exc:
        sortie["errors"].append(f"Lecture de l'image pour Google Vision impossible : {exc}")
        return sortie

    corps_requete: dict[str, Any] = {
        "image": {"content": b64},
        "features": [{"type": "DOCUMENT_TEXT_DETECTION"}],
    }
    hints = ocr_cfg.get("google_language_hints") or []
    if isinstance(hints, list) and hints:
        corps_requete["imageContext"] = {"languageHints": [str(h) for h in hints]}

    url = "https://vision.googleapis.com/v1/images:annotate"
    params = None
    headers = {"Content-Type": "application/json"}
    if token_oauth and not (api_key_override and api_key_override.strip()):
        headers["Authorization"] = f"Bearer {token_oauth}"
        projet = (os.environ.get("GOOGLE_CLOUD_PROJECT") or "").strip()
        if projet:
            headers["x-goog-user-project"] = projet
    else:
        params = {"key": cle}

    try:
        import requests

        reponse = requests.post(
            url,
            params=params,
            headers=headers,
            json={"requests": [corps_requete]},
            timeout=timeout,
        )
    except Exception as exc:
        sortie["errors"].append(f"Connexion à Google Cloud Vision impossible : {type(exc).__name__}: {exc}")
        return sortie

    if reponse.status_code != 200:
        extrait = (reponse.text or "")[:300].replace("\n", " ")
        sortie["errors"].append(f"API Google Cloud Vision : erreur HTTP {reponse.status_code} — {extrait}")
        return sortie

    try:
        donnees = reponse.json()
    except Exception:
        sortie["errors"].append("API Google Cloud Vision : réponse JSON invalide.")
        return sortie

    reponses = donnees.get("responses") or []
    if not reponses or not isinstance(reponses[0], dict):
        sortie["errors"].append("API Google Cloud Vision : réponse vide ou inattendue.")
        return sortie

    premier = reponses[0]
    if isinstance(premier.get("error"), dict) and premier["error"]:
        message = premier["error"].get("message") or "erreur Google Vision non précisée"
        sortie["errors"].append(f"API Google Cloud Vision a renvoyé une erreur : {message}")
        return sortie

    texte = ((premier.get("fullTextAnnotation") or {}).get("text") or "").strip()
    if not texte:
        annotations = premier.get("textAnnotations") or []
        if annotations and isinstance(annotations[0], dict):
            texte = (annotations[0].get("description") or "").strip()
    sortie["text"] = texte
    return sortie


def run_ocr(
    image_path: str,
    language: str = "fra+eng",
    config: dict | None = None,
    provider: str | None = None,
    api_key: str | None = None,
) -> dict:
    """Extrait le texte d'une image avec le moteur OCR choisi (sans secours .txt).

    Args:
        image_path: Chemin de l'image à analyser.
        language: Langue(s) pour Tesseract (ex. ``"fra+eng"``).
        config: Configuration du projet (dictionnaire ``config.json``).
        provider: Identifiant du moteur (``tesseract``, ``rapidocr``, ``ocr_space``,
            ``mistral``, ``google_vision``). Si ``None``, lu dans la configuration.
        api_key: Clé API optionnelle fournie pour cet appel uniquement (jamais
            persistée ni renvoyée dans le résultat).

    Returns:
        Un dictionnaire « résultat de texte » (voir docstring du module). Aucune
        exception ne sort de cette fonction.
    """
    config = config or {}
    ocr_cfg = config.get("ocr") or {}
    provider_effectif = (provider or ocr_cfg.get("provider") or "tesseract").strip().lower()

    resultat = {
        "text": "",
        "success": False,
        "source": "image_ocr",
        "provider": provider_effectif,
        "warnings": [],
        "errors": [],
    }

    if provider_effectif not in OCR_PROVIDERS:
        resultat["errors"].append(
            f"Moteur OCR inconnu : '{provider_effectif}'. "
            f"Moteurs disponibles : {', '.join(OCR_PROVIDERS)}."
        )
        return resultat

    if ocr_cfg.get("enabled", True) is False:
        resultat["errors"].append("L'OCR est désactivé dans la configuration (ocr.enabled = false).")
        return resultat

    # Vérification Pillow systématique AVANT tout envoi réseau ou calcul OCR.
    verif = _verifier_image_decodable(image_path)
    if not verif.get("ok"):
        if verif.get("rejected"):
            resultat["rejected"] = True
        resultat["errors"].append(verif.get("error") or "Image non exploitable.")
        return resultat

    chemin_abs = os.path.abspath(image_path)
    try:
        if provider_effectif == "tesseract":
            brut = _ocr_tesseract(chemin_abs, language, config)
        elif provider_effectif == "rapidocr":
            brut = _ocr_rapidocr(chemin_abs, config)
        elif provider_effectif == "ocr_space":
            brut = _ocr_ocr_space(chemin_abs, config, api_key)
        elif provider_effectif == "mistral":
            brut = _ocr_mistral(chemin_abs, config, api_key)
        elif provider_effectif == "google_vision":
            brut = _ocr_google_vision(chemin_abs, config, api_key)
        else:
            brut = {"text": "", "warnings": [], "errors": ["Moteur non implémenté."]}
    except Exception as exc:
        brut = {
            "text": "",
            "warnings": [],
            "errors": [f"Échec inattendu du moteur OCR '{provider_effectif}' : {type(exc).__name__}: {exc}"],
        }

    resultat["warnings"].extend(brut.get("warnings") or [])
    resultat["errors"].extend(brut.get("errors") or [])
    texte = (brut.get("text") or "").strip()
    texte = re.sub(r"\r\n?", "\n", texte)

    if not texte:
        if not resultat["errors"]:
            resultat["errors"].append(
                f"L'OCR ({provider_effectif}) n'a extrait aucun texte exploitable de '{os.path.basename(chemin_abs)}'."
            )
        return resultat

    resultat["text"] = texte
    resultat["success"] = True
    return resultat


def extract_text_from_image(
    image_path: str,
    config: dict | None = None,
    provider: str | None = None,
    api_key: str | None = None,
) -> dict:
    """Point d'entrée unique d'extraction de texte d'une image via OCR.

    Aucune transcription ``.txt`` de secours n'est utilisée : un échec d'OCR est
    remonté tel quel dans ``errors`` avec ``success=False``.
    """
    config = config or {}
    language = str((config.get("ocr") or {}).get("language") or "fra+eng")
    return run_ocr(image_path, language=language, config=config, provider=provider, api_key=api_key)
