"""Lecture des documents d'entrée : images, OCR et transcription de secours.

Responsable : Développeur A (traitement des documents et restitution).

Ce fichier est un SQUELETTE : les fonctions sont déclarées mais NON implémentées.
Aucune classe n'est utilisée : uniquement des fonctions et des dictionnaires.

Formes de dictionnaires échangées (contrat simple) :

- résultat de texte ::

    {
        "text": str,        # texte obtenu (ou "")
        "success": bool,    # True si du texte exploitable a été obtenu
        "source": str,      # "image_ocr" | "transcription_file" | "unknown"
        "warnings": list,   # avertissements (liste de chaînes)
        "errors": list,     # erreurs (liste de chaînes)
    }
"""

from __future__ import annotations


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
        Un dossier vide renvoie une liste vide.
    """
    raise NotImplementedError("TODO: implement this function")


def is_supported_image(path: str, extensions: list[str]) -> bool:
    """Vérifie qu'un fichier existe et que son extension est acceptée.

    Args:
        path: Chemin du fichier à vérifier.
        extensions: Extensions acceptées.

    Returns:
        ``True`` si le fichier existe et a une extension supportée,
        ``False`` sinon.

    Edge cases:
        Un dossier passé à la place d'un fichier renvoie ``False``.
    """
    raise NotImplementedError("TODO: implement this function")


def compute_file_hash(path: str, algorithm: str = "sha256") -> str:
    """Calcule l'empreinte (hash) d'un fichier pour détecter les doublons.

    Args:
        path: Chemin du fichier.
        algorithm: Algorithme de hachage (``"sha256"`` par défaut).

    Returns:
        L'empreinte du fichier sous forme de chaîne hexadécimale.

    Raises:
        FileNotFoundError: Si le fichier n'existe pas.

    Edge cases:
        Un fichier illisible doit lever une erreur claire (pas de plantage).
    """
    raise NotImplementedError("TODO: implement this function")


def find_duplicate_images(paths: list[str]) -> dict[str, list[str]]:
    """Regroupe les images identiques selon leur empreinte.

    Args:
        paths: Liste des chemins d'images.

    Returns:
        Un dictionnaire ``empreinte -> liste de chemins`` ne contenant que les
        empreintes présentes plus d'une fois (les doublons).

    Edge cases:
        Une liste vide renvoie un dictionnaire vide.
    """
    raise NotImplementedError("TODO: implement this function")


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
        Si Tesseract n'est pas installé, le résultat a ``success=False`` pour
        permettre la transcription de secours.
    """
    raise NotImplementedError("TODO: implement this function")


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
    raise NotImplementedError("TODO: implement this function")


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
        Un dictionnaire « résultat de texte ».

    Edge cases:
        Si aucune source de texte n'est disponible, ``success=False`` avec une
        raison explicite ; aucune exception n'est levée.
    """
    raise NotImplementedError("TODO: implement this function")
