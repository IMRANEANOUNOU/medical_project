"""Lecture OCR des images uploadées (100 % local, conforme à la loi 09-08).

Aucune classe n'est utilisée : uniquement des fonctions et des dictionnaires.

Deux moteurs OCR locaux et hors ligne sont proposés (sélection via
``config["ocr"]["provider"]`` ou l'argument ``provider``) :

- ``tesseract``     : local, hors ligne, gratuit (binaire Tesseract + pytesseract) ;
- ``rapidocr``      : local, hors ligne, gratuit (RapidOCR + ONNX Runtime, modèle FR).

Aucune donnée personnelle ni image n'est envoyée vers une IA externe ou un service
cloud, garantissant la conformité avec la loi 09-08 relative à la protection des
personnes physiques à l'égard du traitement des données à caractère personnel.

Il n'y a AUCUNE transcription ``.txt`` de secours : l'analyse repose uniquement
sur l'OCR de l'image fournie.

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

import hashlib
import importlib.util
import logging
import os
import re
import shutil
import statistics
from typing import Any

from common import PROJECT_DIR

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
        "privacy_note": "100 % local : les images restent sur votre machine (conforme loi 09-08).",
        "setup_hint": ".venv/bin/pip install rapidocr onnxruntime (modèles téléchargés automatiquement au 1er usage).",
        "docs_url": "https://github.com/RapidAI/RapidOCR",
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
    """Décrit les moteurs OCR locaux pour l'interface (disponibilité)."""
    config = config or {}
    infos = []
    for pid, meta in OCR_PROVIDERS.items():
        entree = dict(meta)
        entree["id"] = pid
        entree["key_configured"] = False

        if pid == "tesseract":
            entree["available"] = resoudre_commande_tesseract(config) is not None
        elif pid == "rapidocr":
            entree["available"] = (
                importlib.util.find_spec("rapidocr") is not None
                and importlib.util.find_spec("onnxruntime") is not None
            )
        else:
            entree["available"] = False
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
            "(ou choisissez le moteur local 'rapidocr')."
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


def run_ocr(
    image_path: str,
    language: str = "fra+eng",
    config: dict | None = None,
    provider: str | None = None,
) -> dict:
    """Extrait le texte d'une image avec le moteur OCR local choisi (sans secours .txt).

    Args:
        image_path: Chemin de l'image à analyser.
        language: Langue(s) pour Tesseract (ex. ``"fra+eng"``).
        config: Configuration du projet (dictionnaire ``config.json``).
        provider: Identifiant du moteur local (``tesseract`` ou ``rapidocr``).
            Si ``None``, lu dans la configuration.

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
            f"Moteur OCR inconnu ou non autorisé : '{provider_effectif}'. "
            f"Moteurs locaux disponibles : {', '.join(OCR_PROVIDERS)}."
        )
        return resultat

    if ocr_cfg.get("enabled", True) is False:
        resultat["errors"].append("L'OCR est désactivé dans la configuration (ocr.enabled = false).")
        return resultat

    # Vérification Pillow systématique AVANT tout calcul OCR.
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
) -> dict:
    """Point d'entrée unique d'extraction de texte d'une image via OCR local.

    Aucune transcription ``.txt`` de secours n'est utilisée : un échec d'OCR est
    remonté tel quel dans ``errors`` avec ``success=False``.
    """
    config = config or {}
    language = str((config.get("ocr") or {}).get("language") or "fra+eng")
    return run_ocr(image_path, language=language, config=config, provider=provider)
