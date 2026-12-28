"""Extraction des champs à partir du texte et appariement avec le catalogue.

Responsable : Développeur A (traitement des documents et restitution).

Aucune classe n'est utilisée : uniquement des fonctions et des dictionnaires.

Contrat du dictionnaire « champ extrait » ::

    {
        "label": str,        # libellé d'origine (jamais modifié)
        "field_id": str|None,# identifiant canonique si reconnu, sinon None
        "value": str|None,   # valeur d'origine
        "unit": str|None,    # unité d'origine
        "number": float|None,# valeur numérique si possible, sinon None
        "status": str,       # "recognized" | "unknown" | "ambiguous"
        "source": str|None,  # ligne de texte d'origine
    }

L'index de libellés ``label_index`` (construit par le catalogue, Développeur B)
est un dictionnaire simple ``libellé_normalisé -> field_id``.
"""

from __future__ import annotations

import re

# Séparateurs explicites entre libellé et valeur (deux-points, égal, tabulation).
_SEPARATEUR_RE = re.compile(r"[:=\t]")

# Nombre décimal avec point ou virgule (ex. "25", "-3,2", "13.5"), éventuel signe < >.
_NUMERO_RE = re.compile(r"^\s*([<>≤≥]\s*)?([+-]?(?:\d+(?:[.,]\d+)?|\.\d+))\s*(.*)$", re.DOTALL)

# Repli sans séparateur : « Libellé 25 ng/mL » (utile si l'OCR perd le « : »).
_SANS_SEPARATEUR_RE = re.compile(
    r"^([^\d:=\t][^:=\t]*?)\s+([+-]?(?:\d+(?:[.,]\d+)?|\.\d+))\s+([A-Za-zµ%][\w/%µ.^-]*)\s*$"
)


def _normaliser_libelle(libelle: str) -> str:
    """Normalise un libellé comme le catalogue : minuscules, espaces réduits."""
    return " ".join((libelle or "").split()).lower()


def parse_text(text: str) -> list[dict]:
    """Découpe un texte et en extrait les champs candidats.

    Args:
        text: Texte issu de l'OCR ou d'une transcription.

    Returns:
        Une liste de dictionnaires « champ extrait » (voir module). Le libellé
        et la ligne d'origine sont toujours conservés. Avant appariement avec
        ``match_fields``, ``field_id`` vaut ``None`` et ``status`` vaut
        ``"unknown"``.

    Edge cases:
        Un texte vide (ou ``None``) renvoie une liste vide. Les lignes vides et
        les lignes sans libellé ni valeur reconnaissable (titres, en-têtes) sont
        ignorées. Aucune mise en page fixe n'est supposée et aucune coordonnée
        n'est codée en dur.
    """
    champs: list[dict] = []
    if not text:
        return champs

    for ligne_origine in text.splitlines():
        ligne = ligne_origine.strip()
        if not ligne:
            continue

        separateur = _SEPARATEUR_RE.search(ligne)
        if separateur is not None:
            label = ligne[: separateur.start()].strip()
            label = re.sub(r"^[-*•·]\s+", "", label).strip()
            if not label:
                continue
            valeurs = extract_value_and_unit(ligne)
        else:
            repli = _SANS_SEPARATEUR_RE.match(ligne)
            if not repli:
                continue
            label = repli.group(1).strip()
            valeurs = extract_value_and_unit(f"{repli.group(2)} {repli.group(3)}")

        champs.append(
            {
                "label": label,
                "field_id": None,
                "value": valeurs["value"],
                "unit": valeurs["unit"],
                "number": valeurs["number"],
                "status": "unknown",
                "source": ligne_origine,
            }
        )

    return champs


def extract_value_and_unit(line: str) -> dict:
    """Sépare la valeur et l'unité d'une ligne de texte.

    Args:
        line: Une ligne de texte (ex. ``"Vitamine D : 25 ng/mL"`` ou
            ``"25 ng/mL"``). Si un séparateur (``:``, ``=`` ou tabulation) est
            présent, seule la partie qui suit le premier séparateur est lue.

    Returns:
        Un dictionnaire ``{"value": str|None, "unit": str|None, "number":
        float|None}``. ``value`` conserve l'écriture d'origine du nombre (ex.
        ``"13,5"``) et ``number`` est sa valeur ``float`` (ex. ``13.5``).

    Edge cases:
        Une ligne sans unité renvoie ``unit = None`` ; une valeur non numérique
        (ex. ``"A+"``) renvoie ``number = None`` et ``unit = None`` avec ``value``
        conservé. Une ligne vide (ou sans partie valeur) renvoie les trois clés
        à ``None``.
    """
    resultat = {"value": None, "unit": None, "number": None}
    if not line or not line.strip():
        return resultat

    morceaux = re.split(r"[:=\t]", line.strip(), maxsplit=1)
    partie_valeur = morceaux[1].strip() if len(morceaux) == 2 else morceaux[0].strip()
    if not partie_valeur:
        return resultat

    correspondance = _NUMERO_RE.match(partie_valeur)
    if correspondance is not None:
        prefixe = (correspondance.group(1) or "").strip()
        brut_nombre = correspondance.group(2)
        reste = correspondance.group(3).strip()
        try:
            nombre = float(brut_nombre.replace(",", "."))
        except ValueError:
            return {"value": partie_valeur, "unit": None, "number": None}
        resultat["value"] = f"{prefixe} {brut_nombre}".strip() if prefixe else brut_nombre
        resultat["unit"] = reste if reste else None
        resultat["number"] = nombre
    else:
        resultat["value"] = partie_valeur

    return resultat


def match_label(label: str, label_index: dict) -> dict:
    """Associe un libellé extrait à un identifiant de champ canonique.

    Args:
        label: Libellé tel qu'extrait du document.
        label_index: Dictionnaire ``libellé_normalisé -> field_id`` (la valeur
            peut aussi être une liste d'identifiants en cas de collision).

    Returns:
        Un dictionnaire ``{"field_id": str|None, "status": str}`` où ``status``
        vaut ``"recognized"`` (un seul identifiant trouvé), ``"ambiguous"``
        (plusieurs identifiants distincts correspondent au libellé) ou
        ``"unknown"`` (aucun identifiant trouvé).

    Edge cases:
        Un libellé inconnu ou vide renvoie ``field_id = None`` et ``status =
        "unknown"`` : il n'est jamais supprimé ni interprété de force. Un
        ``label_index`` vide renvoie également ``unknown``.
    """
    cle = _normaliser_libelle(label)
    if not cle or not label_index:
        return {"field_id": None, "status": "unknown"}

    valeurs_candidates = []
    if cle in label_index:
        valeurs_candidates.append(label_index[cle])
    else:
        for cle_index, valeur in label_index.items():
            if _normaliser_libelle(str(cle_index)) == cle:
                valeurs_candidates.append(valeur)

    ids: list[str] = []
    for valeur in valeurs_candidates:
        candidats = valeur if isinstance(valeur, (list, tuple, set)) else [valeur]
        for item in candidats:
            if isinstance(item, str) and item and item not in ids:
                ids.append(item)

    if not ids:
        return {"field_id": None, "status": "unknown"}
    if len(ids) == 1:
        return {"field_id": ids[0], "status": "recognized"}
    return {"field_id": None, "status": "ambiguous"}


def match_fields(fields: list[dict], label_index: dict) -> list[dict]:
    """Applique :func:`match_label` à une liste de champs extraits.

    Args:
        fields: Liste de dictionnaires « champ extrait ».
        label_index: Dictionnaire ``libellé_normalisé -> field_id``.

    Returns:
        La nouvelle liste des champs, enrichis de ``field_id`` et ``status``.
        Les autres clés (libellé, valeur, unité d'origine...) sont conservées.

    Edge cases:
        Une liste vide (ou ``None``) renvoie une liste vide.
    """
    resultat: list[dict] = []
    for champ in fields or []:
        enrichi = dict(champ)
        appariement = match_label(champ.get("label") or "", label_index)
        enrichi["field_id"] = appariement["field_id"]
        enrichi["status"] = appariement["status"]
        resultat.append(enrichi)
    return resultat
