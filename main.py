"""Point d'entrée en ligne de commande (CLI) de l'application.

Responsable : fichier partagé. Propriétaire de l'intégration : Développeur A.

Ce fichier est un SQUELETTE : les fonctions sont déclarées mais NON implémentées.
Aucune classe n'est utilisée : uniquement des fonctions et des dictionnaires.

Exemple d'utilisation prévue une fois implémenté ::

    python medical_diagnostic_demo/main.py            # tout traiter
    python medical_diagnostic_demo/main.py --help     # afficher l'aide

ATTENTION : « simulation pédagogique, sans usage diagnostique ».
Ce programme ne produit aucun diagnostic médical.
"""

from __future__ import annotations


def print_usage() -> None:
    """Affiche le mode d'emploi de la ligne de commande.

    Returns:
        ``None``. Le texte est écrit sur la sortie standard.

    Edge cases:
        L'affichage fonctionne même si aucun dossier n'est présent.
    """
    raise NotImplementedError("TODO: implement this function")


def main(argv: list[str] | None = None) -> int:
    """Exécute l'application en ligne de commande.

    Args:
        argv: Arguments de la ligne de commande (``sys.argv[1:]`` par défaut).

    Returns:
        Un code de sortie : ``0`` en cas de succès, ``1`` en cas d'erreur.

    Edge cases:
        Sans argument, le traitement complet est lancé ; l'option ``--help``
        affiche seulement le mode d'emploi et renvoie ``0``.
    """
    raise NotImplementedError("TODO: implement this function")


if __name__ == "__main__":
    raise SystemExit(main())
