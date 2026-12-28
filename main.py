"""Point d'entrée en ligne de commande (CLI) de l'application.

Responsable : fichier partagé. Propriétaire de l'intégration : Développeur A.

Aucune classe n'est utilisée : uniquement des fonctions et des dictionnaires.

Exemple d'utilisation prévue ::

    python medical_diagnostic_demo/main.py            # tout traiter
    python medical_diagnostic_demo/main.py --help     # afficher l'aide

ATTENTION : « simulation pédagogique, sans usage diagnostique ».
Ce programme ne produit aucun diagnostic médical.
"""

from __future__ import annotations

import sys

from common import ALL_STATUSES, DISCLAIMER
from pipeline import run_pipeline


def print_usage() -> None:
    """Affiche le mode d'emploi de la ligne de commande.

    Returns:
        ``None``. Le texte est écrit sur la sortie standard.

    Edge cases:
        L'affichage fonctionne même si aucun dossier n'est présent.
    """
    texte = f"""Outil pédagogique de vérification de données médicales fictives
{DISCLAIMER}

Usage :
    python main.py [--config CHEMIN_CONFIG]
    python medical_diagnostic_demo/main.py [--config CHEMIN_CONFIG]

Options :
    --help, -h              Affiche ce mode d'emploi et quitte (code 0).
    --config CHEMIN         Chemin du fichier de configuration JSON
                            (par défaut : config.json).

Sans option, tous les dossiers du manifeste sont traités et les résultats
(rapports texte, CSV, JSON, graphiques PNG, brouillon d'e-mail) sont écrits
dans le dossier de sortie configuré (par défaut : outputs/).
"""
    print(texte)


def main(argv: list[str] | None = None) -> int:
    """Exécute l'application en ligne de commande.

    Args:
        argv: Arguments de la ligne de commande (``sys.argv[1:]`` par défaut).

    Returns:
        Un code de sortie : ``0`` en cas de succès, ``1`` en cas d'erreur.

    Edge cases:
        Sans argument, le traitement complet est lancé ; l'option ``--help``
        (ou ``-h``) affiche seulement le mode d'emploi et renvoie ``0``. Un
        argument inconnu ou une erreur de traitement renvoie ``1``.
    """
    if argv is None:
        argv = sys.argv[1:]

    config_path = "config.json"
    i = 0
    while i < len(argv):
        arg = argv[i]
        if arg in ("--help", "-h"):
            print_usage()
            return 0
        if arg == "--config":
            if i + 1 >= len(argv):
                print("Erreur : l'option --config attend un chemin de fichier.", file=sys.stderr)
                return 1
            config_path = argv[i + 1]
            i += 2
            continue
        if arg.startswith("--config="):
            config_path = arg.split("=", 1)[1]
            if not config_path:
                print("Erreur : le chemin passé à --config est vide.", file=sys.stderr)
                return 1
            i += 1
            continue
        print(f"Erreur : argument non reconnu '{arg}'. Utilisez --help.", file=sys.stderr)
        return 1

    try:
        sortie = run_pipeline(config_path)
    except Exception as exc:
        print(f"Erreur lors de l'exécution du pipeline : {type(exc).__name__} : {exc}", file=sys.stderr)
        print(DISCLAIMER, file=sys.stderr)
        return 1

    results = sortie.get("results", [])
    summary = sortie.get("summary", {})

    print(DISCLAIMER)
    print(f"Traitement terminé : {len(results)} dossier(s) traité(s).")
    by_status = summary.get("by_status", {})
    for statut in ALL_STATUSES:
        if statut in by_status:
            print(f"  - {statut} : {by_status[statut]}")
    print("Les rapports, exports, graphiques et le brouillon d'e-mail ont été écrits dans le dossier de sortie configuré (outputs/ par défaut).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
