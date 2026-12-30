"""Fonctions et constantes partagées par tout le projet.

Projet : « Outil pédagogique d'analyse OCR et de vérification des données
extraites d'images de documents uploadés ».

ATTENTION : « simulation pédagogique, sans usage diagnostique ».
Ce programme ne produit AUCUN diagnostic médical : il vérifie seulement la
cohérence technique des données extraites par OCR selon des règles configurées.

Aucune classe n'est utilisée : uniquement des fonctions et des dictionnaires.
"""

from __future__ import annotations

import json
import os

# Répertoire du projet (le dossier qui contient ce fichier).
PROJECT_DIR = os.path.dirname(os.path.abspath(__file__))

# Avertissement obligatoire à faire figurer dans tout rapport généré.
DISCLAIMER = "« simulation pédagogique, sans usage diagnostique »"

# Statuts techniques de vérification. Ce ne sont PAS des statuts médicaux.
COHERENT_SELON_REGLES = "COHERENT_SELON_REGLES"  # aucune règle déclenchée
A_VERIFIER = "A_VERIFIER"                        # au moins une règle déclenchée
NON_EVALUABLE = "NON_EVALUABLE"                  # données insuffisantes
REJETE = "REJETE"                                # dossier inutilisable

# Liste de tous les statuts autorisés.
ALL_STATUSES = [COHERENT_SELON_REGLES, A_VERIFIER, NON_EVALUABLE, REJETE]


def load_dotenv_if_present(path: str | None = None) -> None:
    """Charge un fichier ``.env`` local sans écraser les variables d'environnement.

    Pratique pour stocker ``OCRSPACE_API_KEY``, ``MISTRAL_API_KEY`` ou
    ``GOOGLE_VISION_API_KEY`` en local : le fichier ``.env`` est ignoré par git.
    Aucune erreur n'est levée si le fichier est absent.
    """
    chemin = path or os.path.join(PROJECT_DIR, ".env")
    if not os.path.isfile(chemin):
        return
    try:
        with open(chemin, "r", encoding="utf-8") as f:
            for ligne in f:
                s = ligne.strip()
                if not s or s.startswith("#") or "=" not in s:
                    continue
                if s.startswith("export "):
                    s = s[len("export "):].strip()
                cle, valeur = s.split("=", 1)
                cle = cle.strip()
                valeur = valeur.strip().strip('"').strip("'")
                if cle and cle not in os.environ:
                    os.environ[cle] = valeur
    except OSError:
        pass


def load_config(path: str = "config.json") -> dict:
    """Charge le fichier de configuration unique du projet.

    Args:
        path: Chemin du fichier ``config.json`` (relatif ou absolu).

    Returns:
        Un dictionnaire contenant les clés ``paths``, ``images``, ``ocr``,
        ``fields``, ``units``, ``conversions`` et ``rules``.

    Raises:
        FileNotFoundError: Si le fichier n'existe pas.
        ValueError: Si le contenu du fichier n'est pas un objet JSON valide.

    Edge cases:
        Un fichier vide doit provoquer une ``ValueError``. Si un chemin relatif
        n'existe pas dans le dossier courant, il est cherché dans ``PROJECT_DIR``.
    """
    resolved = path
    if not os.path.isabs(path) and not os.path.isfile(path):
        candidate = os.path.join(PROJECT_DIR, path)
        if os.path.isfile(candidate):
            resolved = candidate

    with open(resolved, "r", encoding="utf-8") as fichier:
        contenu = fichier.read()

    if not contenu.strip():
        raise ValueError(f"Le fichier de configuration est vide : {resolved}")

    try:
        config = json.loads(contenu)
    except json.JSONDecodeError as exc:
        raise ValueError(f"Configuration JSON invalide dans {resolved} : {exc}") from exc

    if not isinstance(config, dict):
        raise ValueError(f"Le fichier {resolved} doit contenir un objet JSON (dictionnaire).")

    return config


def resolve_path(config: dict, key: str) -> str:
    """Transforme un chemin relatif de la configuration en chemin absolu.

    Args:
        config: Dictionnaire de configuration renvoyé par :func:`load_config`.
        key: Nom du chemin dans ``config["paths"]`` (ex. ``"images_dir"``).

    Returns:
        Le chemin absolu correspondant (basé sur ``PROJECT_DIR``).

    Raises:
        KeyError: Si la clé demandée est absente de ``config["paths"]``.

    Edge cases:
        Un chemin déjà absolu est renvoyé tel quel.
    """
    chemin = config["paths"][key]
    if os.path.isabs(chemin):
        return chemin
    return os.path.normpath(os.path.join(PROJECT_DIR, chemin))
