"""Lecture des documents d'entrée : images, OCR et transcription de secours.

Responsable : Développeur A (traitement des documents et restitution).

Aucune classe n'est utilisée : uniquement des fonctions et des dictionnaires.

Formes de dictionnaires échangées (contrat simple) :

- résultat de texte ::

    {
        "text": str,        # texte obtenu (ou "")
        "success": bool,    # True si du texte exploitable a été obtenu
        "source": str,      # "image_ocr" | "transcription_file" | "unknown"
        "warnings": list,   # avertissements (liste de chaînes)
        "errors": list,     # erreurs (liste de chaînes)
        "rejected": bool,   # optionnel : True si une image existante est corrompue
    }
"""

from __future__ import annotations

import hashlib
import os

from common import PROJECT_DIR, resolve_path


def _normaliser_extensions(extensions: list[str]) -> set[str]:
    """Normalise une liste d'extensions en minuscules avec point initial."""
    resultat = set()
    for ext in extensions or []:
        ext = ext.strip().lower()
        if ext and not ext.startswith("."):
            ext = "." + ext
        if ext:
            resultat.add(ext)
    return resultat


def _resoudre_chemin_local(path: str | None) -> str | None:
    """Résout un chemin éventuellement relatif au dossier du projet."""
    if not path:
        return None
    if os.path.exists(path) or os.path.isabs(path):
        return path
    candidat = os.path.join(PROJECT_DIR, path)
    if os.path.exists(candidat):
        return candidat
    return path


def list_image_files(images_dir: str, extensions: list[str]) -> list[str]:
    """Liste les fichiers images présents dans un dossier.

    Args:
        images_dir: Dossier à explorer.
        extensions: Extensions acceptées (ex. ``[".jpg", ".jpeg", ".png"]``).

    Returns:
        La liste des chemins des images trouvées, triée par nom.

    Raises:
        FileNotFoundError: Si le dossier n'existe pas.

    Edge cases:
        Un dossier vide (ou ne contenant aucune image acceptée) renvoie une
        liste vide. La casse de l'extension est ignorée (``.JPG`` accepté).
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


def is_supported_image(path: str, extensions: list[str]) -> bool:
    """Vérifie qu'un fichier existe et que son extension est acceptée.

    Args:
        path: Chemin du fichier à vérifier.
        extensions: Extensions acceptées.

    Returns:
        ``True`` si le fichier existe et a une extension supportée,
        ``False`` sinon.

    Edge cases:
        Un dossier passé à la place d'un fichier (ou un chemin vide) renvoie
        ``False``. La casse de l'extension est ignorée.
    """
    if not path or not os.path.isfile(path):
        return False
    return os.path.splitext(path)[1].lower() in _normaliser_extensions(extensions)


def compute_file_hash(path: str, algorithm: str = "sha256") -> str:
    """Calcule l'empreinte (hash) d'un fichier pour détecter les doublons.

    Args:
        path: Chemin du fichier.
        algorithm: Algorithme de hachage (``"sha256"`` par défaut).

    Returns:
        L'empreinte du fichier sous forme de chaîne hexadécimale.

    Raises:
        FileNotFoundError: Si le fichier n'existe pas.
        ValueError: Si l'algorithme de hachage est inconnu.

    Edge cases:
        Un fichier illisible (permissions, dossier passé en chemin...) lève une
        ``OSError`` avec un message explicite.
    """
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
    """Regroupe les images identiques selon leur empreinte.

    Args:
        paths: Liste des chemins d'images.

    Returns:
        Un dictionnaire ``empreinte -> liste de chemins`` ne contenant que les
        empreintes présentes plus d'une fois (les doublons).

    Edge cases:
        Une liste vide (ou sans doublon) renvoie un dictionnaire vide.
    """
    groupes: dict[str, list[str]] = {}
    for chemin in paths or []:
        empreinte = compute_file_hash(chemin)
        groupes.setdefault(empreinte, []).append(chemin)
    return {empreinte: chemins for empreinte, chemins in groupes.items() if len(chemins) > 1}


def run_ocr(image_path: str, language: str = "fra+eng") -> dict:
    """Extrait le texte d'une image avec l'OCR (Tesseract).

    Args:
        image_path: Chemin de l'image à traiter.
        language: Langue(s) demandée(s) à l'OCR (ex. ``"fra+eng"``).

    Returns:
        Un dictionnaire « résultat de texte » (voir la docstring du module).
        En cas d'échec, ``success`` vaut ``False`` et ``errors`` est renseigné ;
        aucune exception n'est levée.

    Edge cases:
        Si Tesseract n'est pas installé, l'image est introuvable, illisible ou
        si aucun texte n'est extrait, ``success`` vaut ``False`` et ``text``
        vaut ``""`` afin de permettre la transcription de secours. Une image
        existante mais corrompue (non décodable par Pillow) reçoit en outre
        ``rejected = True`` pour que la validation puisse la distinguer d'un
        simple document sans texte (``REJETE`` vs ``NON_EVALUABLE``).
    """
    resultat = {
        "text": "",
        "success": False,
        "source": "image_ocr",
        "warnings": [],
        "errors": [],
    }

    if not image_path or not os.path.isfile(image_path):
        resultat["errors"].append(f"Image introuvable ou inexistante : {image_path}")
        return resultat

    try:
        import pytesseract
        from PIL import Image
    except ImportError as exc:
        resultat["errors"].append(f"Bibliothèque OCR non disponible (pytesseract/Pillow) : {exc}")
        return resultat

    try:
        with Image.open(image_path) as image:
            image.load()
    except Exception as exc:
        resultat["rejected"] = True
        resultat["errors"].append(
            f"Image corrompue ou illisible : '{image_path}' ({exc})"
        )
        return resultat

    try:
        with Image.open(image_path) as image:
            texte = pytesseract.image_to_string(image, lang=language)
    except pytesseract.TesseractNotFoundError:
        resultat["errors"].append(
            "Tesseract n'est pas installé ou est introuvable dans le PATH."
        )
        return resultat
    except Exception as exc:  # TesseractError, image corrompue, etc.
        resultat["errors"].append(f"Échec de l'OCR sur '{image_path}' : {exc}")
        return resultat

    texte = (texte or "").strip()
    if not texte:
        resultat["errors"].append(
            f"L'OCR n'a extrait aucun texte exploitable de l'image '{image_path}'."
        )
        return resultat

    resultat["text"] = texte
    resultat["success"] = True
    return resultat


def load_transcription(case_id: str, transcriptions_dir: str) -> dict:
    """Charge la transcription de secours d'un dossier (fichier ``.txt``).

    Args:
        case_id: Identifiant du dossier (ex. ``"CASE_001"``).
        transcriptions_dir: Dossier contenant les transcriptions.

    Returns:
        Un dictionnaire « résultat de texte » avec ``source`` valant
        ``"transcription_file"``.

    Raises:
        FileNotFoundError: Si la transcription est introuvable.

    Edge cases:
        Une transcription vide a ``success=False`` et une raison explicite dans
        ``errors``.
    """
    chemin = os.path.join(transcriptions_dir, f"{case_id}.txt")
    if not os.path.isfile(chemin):
        raise FileNotFoundError(f"Transcription introuvable : {chemin}")

    with open(chemin, "r", encoding="utf-8") as fichier:
        texte = fichier.read().strip()

    resultat = {
        "text": texte,
        "success": bool(texte),
        "source": "transcription_file",
        "warnings": [],
        "errors": [],
    }
    if not texte:
        resultat["errors"].append(
            f"La transcription du dossier '{case_id}' ({chemin}) est vide : texte non exploitable."
        )
    return resultat


def get_text_for_case(
    case_id: str,
    image_path: str | None,
    transcription_path: str | None,
    config: dict,
) -> dict:
    """Renvoie le texte d'un dossier en utilisant l'OCR puis la transcription.

    Ordre : on tente l'OCR sur l'image ; si l'OCR échoue ou est indisponible,
    on utilise la transcription de secours.

    Args:
        case_id: Identifiant du dossier.
        image_path: Chemin de l'image (ou ``None``).
        transcription_path: Chemin de la transcription de secours (ou ``None``).
        config: Dictionnaire de configuration (langue OCR, dossiers, ...).

    Returns:
        Un dictionnaire « résultat de texte ». Quand la transcription de secours
        est utilisée après un échec de l'OCR, les raisons de l'échec de l'OCR
        sont reportées dans ``warnings``.

    Edge cases:
        Si aucune source de texte n'est disponible, ``success=False`` avec une
        raison explicite dans ``errors`` et ``source="unknown"`` ; aucune
        exception n'est levée.
    """
    warnings: list[str] = []
    image_rejetee = False
    config = config or {}
    ocr_config = config.get("ocr") or {}
    ocr_enabled = ocr_config.get("enabled", True)
    language = ocr_config.get("language", "fra+eng")

    chemin_image = _resoudre_chemin_local(image_path)
    if ocr_enabled and chemin_image:
        try:
            ocr_result = run_ocr(chemin_image, language=language)
        except Exception as exc:  # sécurité : l'OCR ne doit jamais bloquer le dossier
            ocr_result = {"text": "", "success": False, "errors": [str(exc)]}
        if ocr_result.get("rejected"):
            image_rejetee = True
        if ocr_result.get("success") and ocr_result.get("text", "").strip():
            return {
                "text": ocr_result["text"],
                "success": True,
                "source": "image_ocr",
                "warnings": list(ocr_result.get("warnings", [])),
                "errors": [],
            }
        raisons_ocr = "; ".join(ocr_result.get("errors", [])) or "résultat vide"
        warnings.append(f"OCR non exploitable pour '{case_id}' ({raisons_ocr}) : secours utilisé si disponible.")
    elif not ocr_enabled:
        warnings.append(f"OCR désactivé dans la configuration pour '{case_id}' : secours utilisé si disponible.")
    else:
        warnings.append(f"Aucune image fournie pour '{case_id}' : secours utilisé si disponible.")

    # Chemins de transcription candidats : chemin explicite puis emplacement par défaut.
    chemins_transcription: list[str] = []
    chemin_explicite = _resoudre_chemin_local(transcription_path)
    if chemin_explicite:
        chemins_transcription.append(chemin_explicite)
    try:
        dossier_defaut = resolve_path(config, "transcriptions_dir")
        chemin_defaut = os.path.join(dossier_defaut, f"{case_id}.txt")
        if chemin_defaut not in chemins_transcription and os.path.normpath(chemin_defaut) not in [
            os.path.normpath(c) for c in chemins_transcription
        ]:
            chemins_transcription.append(chemin_defaut)
    except KeyError:
        pass

    errors: list[str] = []
    for chemin_txt in chemins_transcription:
        dossier = os.path.dirname(chemin_txt) or "."
        nom_base = os.path.splitext(os.path.basename(chemin_txt))[0]
        try:
            trans_result = load_transcription(nom_base, dossier)
        except FileNotFoundError:
            errors.append(f"Transcription introuvable : {chemin_txt}")
            continue
        except Exception as exc:
            errors.append(f"Erreur de lecture de la transcription '{chemin_txt}' : {exc}")
            continue

        if trans_result.get("success") and trans_result.get("text", "").strip():
            return {
                "text": trans_result["text"],
                "success": True,
                "source": "transcription_file",
                "warnings": warnings + list(trans_result.get("warnings", [])),
                "errors": [],
            }
        for erreur in trans_result.get("errors", []):
            if erreur not in errors:
                errors.append(erreur)

    if not errors:
        errors.append(f"Aucune source de texte disponible pour le dossier '{case_id}'.")
    if image_rejetee:
        errors.append(
            f"Image corrompue ou illisible et aucune transcription exploitable pour '{case_id}' : dossier à rejeter."
        )
    resultat_echec = {
        "text": "",
        "success": False,
        "source": "unknown",
        "warnings": warnings,
        "errors": errors,
    }
    if image_rejetee:
        resultat_echec["rejected"] = True
    return resultat_echec
