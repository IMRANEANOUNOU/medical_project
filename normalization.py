"""Catalogue des champs et normalisation des unités.

Responsable : Développeur B (validation des données et règles).

Ce fichier est un SQUELETTE : les fonctions sont déclarées mais NON implémentées.
Aucune classe n'est utilisée : uniquement des fonctions et des dictionnaires.

Le catalogue et les unités sont CONFIGURABLES via ``config.json`` (clés
``fields``, ``units``, ``conversions``). Ajouter un champ ou une unité ne doit
JAMAIS obliger à modifier le code Python.

Règles strictes :
- une unité inconnue BLOQUE le calcul concerné ;
- on n'invente JAMAIS un facteur de conversion ;
- on ne convertit JAMAIS entre deux dimensions différentes ;
- la valeur et l'unité d'origine sont toujours conservées.

Contrat du dictionnaire « champ normalisé » ::

    {
        "label": str,             # libellé d'origine
        "value": str|None,        # valeur d'origine
        "unit": str|None,         # unité d'origine
        "normalized_value": float|None,
        "normalized_unit": str|None,
        "status": str,            # "converted" | "blocked" | "not_requested"
        "reason": str|None,       # raison du blocage éventuel
    }
"""

from __future__ import annotations


def load_field_catalog(config: dict) -> dict:
    """Lit le catalogue de champs depuis la configuration.

    Args:
        config: Dictionnaire de configuration (clé ``"fields"``).

    Returns:
        Un dictionnaire ``field_id -> définition`` où chaque définition contient
        ``labels``, ``synonyms``, ``dimension`` et ``accepted_units``.

    Edge cases:
        Un catalogue vide renvoie un dictionnaire vide (aucune erreur).
    """
    raise NotImplementedError("TODO: implement this function")


def build_label_index(catalog: dict) -> dict:
    """Construit l'index ``libellé_normalisé -> field_id`` du catalogue.

    Args:
        catalog: Catalogue renvoyé par :func:`load_field_catalog`.

    Returns:
        Un dictionnaire associant chaque libellé et synonyme (normalisé :
        minuscules, espaces réduits) à son ``field_id``.

    Edge cases:
        Un catalogue vide renvoie un dictionnaire vide.
    """
    raise NotImplementedError("TODO: implement this function")


def is_known_unit(unit: str, units: list[dict]) -> bool:
    """Indique si une unité est présente dans le registre configuré.

    Args:
        unit: Unité à vérifier (ex. ``"mg/L"``).
        units: Liste des unités configurées (clé ``"units"`` du fichier de
            configuration).

    Returns:
        ``True`` si l'unité est reconnue, ``False`` sinon.
    """
    raise NotImplementedError("TODO: implement this function")


def convert_value(value: float, from_unit: str, to_unit: str, conversions: list[dict]) -> dict:
    """Convertit une valeur entre deux unités configurées explicitement.

    Args:
        value: Valeur numérique à convertir.
        from_unit: Unité d'origine.
        to_unit: Unité cible.
        conversions: Liste des conversions configurées (clé ``"conversions"``).

    Returns:
        Un dictionnaire ``{"value": float|None, "status": str, "reason":
        str|None}`` où ``status`` vaut ``"converted"`` ou ``"blocked"``.

    Edge cases:
        Si l'unité est inconnue ou si la conversion n'est pas configurée, le
        calcul est BLOQUÉ (``value = None``) avec une raison explicite ; aucune
        exception n'est levée.
    """
    raise NotImplementedError("TODO: implement this function")


def normalize_field(field: dict, units: list[dict], conversions: list[dict]) -> dict:
    """Normalise un champ extrait en un champ normalisé.

    Args:
        field: Dictionnaire « champ extrait » (voir ``extraction.py``).
        units: Liste des unités configurées.
        conversions: Liste des conversions configurées.

    Returns:
        Un dictionnaire « champ normalisé » (voir la docstring du module).

    Edge cases:
        Un champ sans valeur numérique ou sans unité est marqué
        ``"not_requested"`` ; la valeur d'origine reste toujours présente.
    """
    raise NotImplementedError("TODO: implement this function")


def normalize_fields(fields: list[dict], units: list[dict], conversions: list[dict]) -> list[dict]:
    """Normalise une liste de champs extraits.

    Args:
        fields: Liste de dictionnaires « champ extrait ».
        units: Liste des unités configurées.
        conversions: Liste des conversions configurées.

    Returns:
        Une liste de dictionnaires « champ normalisé ».

    Edge cases:
        Une liste vide renvoie une liste vide.
    """
    raise NotImplementedError("TODO: implement this function")
