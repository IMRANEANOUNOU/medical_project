"""Catalogue des champs et normalisation des unités.

Responsable : Développeur B (validation des données et règles).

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


def _normaliser_libelle(texte: str) -> str:
    """Normalise un libellé en minuscules avec espaces simples."""
    return " ".join((texte or "").split()).lower()


def _extraire_symbole_unite(entree) -> str:
    """Extrait le symbole d'une unité (chaîne ou dictionnaire)."""
    if isinstance(entree, str):
        return entree.strip()
    if isinstance(entree, dict):
        for cle in ("symbol", "unit", "name", "code"):
            valeur = entree.get(cle)
            if isinstance(valeur, str) and valeur.strip():
                return valeur.strip()
    return ""


def _dimension_unite(unit: str, units: list[dict]) -> str | None:
    """Retourne la dimension configurée d'une unité si elle existe."""
    cible = (unit or "").strip()
    if not cible:
        return None
    for entree in units or []:
        if isinstance(entree, dict):
            symbole = _extraire_symbole_unite(entree)
            aliases = [str(a).strip() for a in (entree.get("aliases") or []) if a]
            if cible == symbole or cible in aliases:
                dim = entree.get("dimension")
                return str(dim).strip() if dim else None
    return None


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
    if not isinstance(config, dict):
        return {}

    champs = config.get("fields")
    if not champs:
        return {}

    catalogue: dict[str, dict] = {}

    if isinstance(champs, dict):
        elements = list(champs.items())
    elif isinstance(champs, list):
        elements = []
        for item in champs:
            if isinstance(item, dict):
                fid = (item.get("field_id") or item.get("id") or "").strip()
                if fid:
                    elements.append((fid, item))
    else:
        return {}

    for field_id, definition in elements:
        if not isinstance(definition, dict):
            continue
        entree = dict(definition)
        entree["labels"] = list(definition.get("labels") or [])
        entree["synonyms"] = list(definition.get("synonyms") or [])
        entree["dimension"] = definition.get("dimension") or ""
        entree["accepted_units"] = list(definition.get("accepted_units") or [])
        catalogue[field_id] = entree

    return catalogue


def build_label_index(catalog: dict) -> dict:
    """Construit l'index ``libellé_normalisé -> field_id`` du catalogue.

    Args:
        catalog: Catalogue renvoyé par :func:`load_field_catalog`.

    Returns:
        Un dictionnaire associant chaque libellé et synonyme (normalisé :
        minuscules, espaces réduits) à son ``field_id`` (ou une liste de
        ``field_id`` en cas de collision entre deux champs).

    Edge cases:
        Un catalogue vide renvoie un dictionnaire vide.
    """
    if not isinstance(catalog, dict) or not catalog:
        return {}

    index: dict[str, str | list[str]] = {}

    for field_id, definition in catalog.items():
        if not isinstance(definition, dict) or not field_id:
            continue
        tous_libelles = list(definition.get("labels") or []) + list(definition.get("synonyms") or [])
        for libelle in tous_libelles:
            cle = _normaliser_libelle(str(libelle))
            if not cle:
                continue
            if cle not in index:
                index[cle] = field_id
            else:
                existant = index[cle]
                if isinstance(existant, list):
                    if field_id not in existant:
                        existant.append(field_id)
                elif existant != field_id:
                    index[cle] = [existant, field_id]

    return index


def is_known_unit(unit: str, units: list[dict]) -> bool:
    """Indique si une unité est présente dans le registre configuré.

    Args:
        unit: Unité à vérifier (ex. ``"mg/L"``).
        units: Liste des unités configurées (clé ``"units"`` du fichier de
            configuration).

    Returns:
        ``True`` si l'unité est reconnue, ``False`` sinon.
    """
    cible = (unit or "").strip()
    if not cible or not units:
        return False

    for entree in units:
        symbole = _extraire_symbole_unite(entree)
        if cible == symbole:
            return True
        if isinstance(entree, dict):
            aliases = [str(a).strip() for a in (entree.get("aliases") or []) if a]
            if cible in aliases:
                return True

    return False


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
    if value is None or isinstance(value, bool) or not isinstance(value, (int, float)):
        return {
            "value": None,
            "status": "blocked",
            "reason": "Valeur numérique invalide pour la conversion.",
        }

    unite_source = (from_unit or "").strip()
    unite_cible = (to_unit or "").strip()
    if not unite_source or not unite_cible:
        return {
            "value": None,
            "status": "blocked",
            "reason": "Unité d'origine ou unité cible manquante.",
        }

    if unite_source == unite_cible:
        return {
            "value": float(value),
            "status": "converted",
            "reason": None,
        }

    for conv in conversions or []:
        if not isinstance(conv, dict):
            continue
        c_from = str(conv.get("from") or conv.get("from_unit") or "").strip()
        c_to = str(conv.get("to") or conv.get("to_unit") or "").strip()
        if c_from == unite_source and c_to == unite_cible:
            facteur = conv.get("factor")
            decalage = conv.get("offset", 0.0)
            if (
                facteur is None
                or isinstance(facteur, bool)
                or not isinstance(facteur, (int, float))
                or isinstance(decalage, bool)
                or not isinstance(decalage, (int, float))
            ):
                return {
                    "value": None,
                    "status": "blocked",
                    "reason": f"Paramètres de conversion invalides pour '{unite_source}' -> '{unite_cible}'.",
                }
            resultat = round(float(value) * float(facteur) + float(decalage), 6)
            return {
                "value": resultat,
                "status": "converted",
                "reason": None,
            }

    return {
        "value": None,
        "status": "blocked",
        "reason": f"Aucune conversion configurée de '{unite_source}' vers '{unite_cible}'.",
    }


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
    field = field or {}
    label = field.get("label") or ""
    valeur_origine = field.get("value")
    unite_origine = field.get("unit")
    nombre = field.get("number")

    base = {
        "label": label,
        "value": valeur_origine,
        "unit": unite_origine,
        "normalized_value": None,
        "normalized_unit": None,
        "status": "not_requested",
        "reason": None,
    }
    # Conserver field_id et source s'ils sont présents pour faciliter la validation.
    if "field_id" in field:
        base["field_id"] = field.get("field_id")
    if "source" in field:
        base["source"] = field.get("source")

    # Champ non numérique (ex. Oui/Non) ou sans unité : aucune conversion demandée.
    if nombre is None or isinstance(nombre, bool) or not unite_origine or not str(unite_origine).strip():
        return base

    unite_propre = str(unite_origine).strip()

    # Règle stricte : une unité inconnue bloque le calcul concerné.
    if not is_known_unit(unite_propre, units or []):
        base["status"] = "blocked"
        base["reason"] = f"Unité inconnue : '{unite_propre}' (calcul bloqué)."
        return base

    # Chercher si une conversion explicite est configurée depuis cette unité.
    target_demandee = (field.get("target_unit") or "").strip()
    unite_cible = ""

    if target_demandee:
        unite_cible = target_demandee
    else:
        for conv in conversions or []:
            if not isinstance(conv, dict):
                continue
            c_from = str(conv.get("from") or conv.get("from_unit") or "").strip()
            c_to = str(conv.get("to") or conv.get("to_unit") or "").strip()
            if c_from == unite_propre and c_to:
                unite_cible = c_to
                break

    # Si aucune conversion n'est demandée/configurée pour cette unité connue :
    # la valeur reste dans son unité d'origine.
    if not unite_cible or unite_cible == unite_propre:
        base["normalized_value"] = float(nombre)
        base["normalized_unit"] = unite_propre
        base["status"] = "not_requested"
        return base

    # Vérifier qu'on ne convertit jamais entre deux dimensions différentes.
    dim_source = _dimension_unite(unite_propre, units or [])
    dim_cible = _dimension_unite(unite_cible, units or [])
    if dim_source and dim_cible and dim_source != dim_cible:
        base["status"] = "blocked"
        base["reason"] = (
            f"Conversion interdite entre dimensions différentes : "
            f"'{unite_propre}' ({dim_source}) -> '{unite_cible}' ({dim_cible})."
        )
        return base

    conv_res = convert_value(float(nombre), unite_propre, unite_cible, conversions or [])
    if conv_res["status"] == "converted":
        base["normalized_value"] = conv_res["value"]
        base["normalized_unit"] = unite_cible
        base["status"] = "converted"
        base["reason"] = None
    else:
        base["normalized_value"] = None
        base["normalized_unit"] = None
        base["status"] = "blocked"
        base["reason"] = conv_res["reason"]

    return base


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
    return [normalize_field(champ, units, conversions) for champ in (fields or [])]
