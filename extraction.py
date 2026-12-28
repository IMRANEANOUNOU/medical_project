"""Extraction des champs à partir du texte OCR et appariement au catalogue.

Aucune classe n'est utilisée : uniquement des fonctions et des dictionnaires.

Contrat du dictionnaire « champ extrait » ::

    {
        "label": str,        # libellé d'origine (jamais modifié)
        "field_id": str|None,# identifiant canonique si reconnu, sinon None
        "value": str|None,   # valeur d'origine
        "unit": str|None,    # unité d'origine (sans l'intervalle de référence)
        "number": float|None,# valeur numérique si possible, sinon None
        "status": str,       # "recognized" | "unknown" | "ambiguous"
        "source": str|None,  # ligne de texte d'origine
    }

Formats d'OCR réels pris en charge (aucune position codée en dur) :

- ``Libellé : valeur unité`` (ou ``=``), avec intervalle de référence éventuel
  après l'unité (ex. ``0,70 - 1,10`` ou ``(0,70-1,10)``) ignoré pour l'unité ;
- colonnes séparées par tabulation, ``|`` (tableaux Markdown) ou espaces multiples
  (ex. ``Glycémie\\t0,95\\tg/L\\t0,70 - 1,10``) ;
- repli ``Libellé valeur unité`` quand l'OCR perd le deux-points.

Le libellé, la valeur et l'unité lus restent toujours conservés tels quels : on
n'invente ni valeur ni conversion.

« simulation pédagogique, sans usage diagnostique ».
"""

from __future__ import annotations

import re

# Séparateurs explicites entre libellé et valeur.
_SEPARATEUR_RE = re.compile(r"[:=]")

# Nombre décimal avec point ou virgule, éventuel signe <, >, ≤, ≥.
_NUMERO_RE = re.compile(r"^\s*([<>≤≥]\s*)?([+-]?(?:\d+(?:[.,]\d+)?|\.\d+))\s*(.*)$", re.DOTALL)

# Repli sans séparateur : « Libellé 25 ng/mL ».
_SANS_SEPARATEUR_RE = re.compile(
    r"^([^\d:=\t\|][^:=\t\|]*?)\s+([<>≤≥]?\s*[+-]?(?:\d+(?:[.,]\d+)?|\.\d+).*)$"
)

# Repli Oui/Non sans deux-points : « Fièvre signalée non ».
_BOOLEEN_SANS_SEP_RE = re.compile(
    r"^([A-Za-zÀ-ÿ°µ'’\s\-]{2,}?)\s+(oui|non|positif|négatif|negatif)(\s*\([^)]*\))?\s*$",
    re.IGNORECASE,
)

# Unité en début de chaîne (ex. "g/L", "mg/dL", "%", "/10", "°C").
_UNITE_GENERIQUE_RE = re.compile(r"^\s*(/10|%|[A-Za-z°µ]+(?:\s*/\s*[A-Za-z°µ]+)?)")

# Lignes de séparation des tableaux Markdown (ex. |---|:---:|).
_LIGNE_SEP_MD_RE = re.compile(r"^\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?$")


def _normaliser_libelle(libelle: str) -> str:
    """Normalise un libellé comme le catalogue : minuscules, espaces réduits."""
    return " ".join((libelle or "").split()).lower()


def _nettoyer_prefixe_libelle(texte: str) -> str:
    """Retire puces, crochets Markdown et espaces autour du libellé."""
    propre = (texte or "").strip().strip("|").strip()
    propre = re.sub(r"^(?:[-*•·#]|\d+[.)])\s+", "", propre).strip()
    propre = propre.strip("*_").strip()
    return propre


def _decouper_cellules(reste: str) -> list[str]:
    """Découpe la partie valeur en cellules (tabulation ou pipe)."""
    if "|" in reste:
        brut = reste.split("|")
    elif "\t" in reste:
        brut = reste.split("\t")
    else:
        return [reste.strip()] if reste.strip() else []
    return [c.strip() for c in brut if c and c.strip()]


def _extraire_unite(texte_unite: str, known_units: list[str] | None = None) -> str | None:
    """Isole l'unité en début de ``texte_unite`` sans avaler l'intervalle de référence.

    Cherche d'abord une correspondance avec les unités connues (les plus longues
    d'abord, avec frontière nette), puis retombe sur un motif syntaxique pour que
    les unités inconnues restent visibles (et bloquées par la normalisation).
    """
    reste = (texte_unite or "").strip()
    if not reste:
        return None

    if known_units:
        connues = sorted(
            {str(u).strip() for u in known_units if u and str(u).strip()},
            key=len,
            reverse=True,
        )
        # 1) Correspondance exacte de casse (prioritaire : jamais ambiguë).
        for u in connues:
            m = re.match(re.escape(u) + r"(?=$|[\s\(\[;|,])", reste)
            if m:
                return u

        # 2) Repli insensible à la casse uniquement pour les symboles non ambigus
        #    et de 2 caractères ou plus (ex. mmhg -> mmHg, °c -> °C).
        comptes_minuscules: dict[str, set[str]] = {}
        for u in connues:
            if len(u) >= 2:
                comptes_minuscules.setdefault(u.lower(), set()).add(u)
        par_minuscule = {
            k: next(iter(v)) for k, v in comptes_minuscules.items() if len(v) == 1
        }
        for u in connues:
            cle_min = u.lower()
            if cle_min not in par_minuscule:
                continue
            m = re.match(re.escape(u) + r"(?=$|[\s\(\[;|,])", reste, flags=re.IGNORECASE)
            if m:
                return par_minuscule[cle_min]

    m = _UNITE_GENERIQUE_RE.match(reste)
    if not m:
        return None
    candidat = m.group(1).strip()
    candidat = re.sub(r"\s*/\s*", "/", candidat)
    return candidat or None


def _valeur_unite_depuis_cellules(
    cellules: list[str], known_units: list[str] | None = None
) -> dict:
    """Construit ``value``, ``unit`` et ``number`` à partir des cellules de valeur."""
    resultat = {"value": None, "unit": None, "number": None}
    if not cellules:
        return resultat

    premiere = cellules[0].strip()
    if not premiere:
        return resultat

    correspondance = _NUMERO_RE.match(premiere)
    if correspondance is None:
        resultat["value"] = premiere
        return resultat

    prefixe = (correspondance.group(1) or "").strip()
    brut_nombre = correspondance.group(2)
    reste0 = correspondance.group(3).strip()
    try:
        nombre = float(brut_nombre.replace(",", "."))
    except ValueError:
        resultat["value"] = premiere
        return resultat

    unite = _extraire_unite(reste0, known_units) if reste0 else None
    if not reste0 and len(cellules) > 1:
        unite = _extraire_unite(cellules[1], known_units)

    # Cas d'une tension notée « 12/8 » (ou « 120/80 ») : ne pas réduire à « 12 »
    # en laissant passer « /8 » comme une unité.
    if reste0.startswith("/") and not unite:
        premier_mot = premiere.split()[0]
        resultat["value"] = f"{prefixe} {premier_mot}".strip() if prefixe else premier_mot
        resultat["number"] = None
        resultat["unit"] = None
        return resultat

    resultat["value"] = f"{prefixe} {brut_nombre}".strip() if prefixe else brut_nombre
    resultat["unit"] = unite
    resultat["number"] = nombre
    return resultat


def _decouper_ligne(ligne: str) -> tuple[str, list[str]] | None:
    """Extrait ``(label, cellules_valeur)`` d'une ligne de texte OCR.

    Renvoie ``None`` pour les lignes sans libellé ou sans valeur identifiable
    (titres, en-têtes vides, séparateurs Markdown).
    """
    if _LIGNE_SEP_MD_RE.match(ligne) and "|" in ligne:
        return None

    separateur = _SEPARATEUR_RE.search(ligne)
    premier_col = len(ligne)
    for sep_col in ("\t", "|"):
        idx = ligne.find(sep_col)
        if idx != -1 and idx < premier_col:
            premier_col = idx

    if separateur is not None and separateur.start() < premier_col:
        label = _nettoyer_prefixe_libelle(ligne[: separateur.start()])
        if not label:
            return None
        reste = ligne[separateur.end() :]
        cellules = _decouper_cellules(reste)
        return label, cellules

    # Pas de « : »/« = » avant la première colonne : découpage en cellules.
    cellules: list[str] = []
    if "|" in ligne:
        cellules = [c.strip() for c in ligne.split("|") if c.strip()]
    elif "\t" in ligne:
        cellules = [c.strip() for c in ligne.split("\t") if c.strip()]
    else:
        par_espaces = [c.strip() for c in re.split(r"\s{2,}", ligne.strip()) if c.strip()]
        if len(par_espaces) >= 2:
            cellules = par_espaces

    if cellules:
        premier = _nettoyer_prefixe_libelle(cellules[0])
        sep_dans_cellule = _SEPARATEUR_RE.search(premier)
        if sep_dans_cellule is not None:
            label = premier[: sep_dans_cellule.start()].strip()
            reste_premier = premier[sep_dans_cellule.end() :].strip()
            if reste_premier:
                cellules = [reste_premier] + cellules[1:]
            else:
                cellules = cellules[1:]
        else:
            label = premier
            cellules = cellules[1:]
        if not label or not cellules:
            return None
        return label, cellules

    # Ligne sans colonne ni deux-points : repli « Libellé valeur unité ».
    repli = _SANS_SEPARATEUR_RE.match(ligne)
    if repli:
        label = _nettoyer_prefixe_libelle(repli.group(1))
        val = repli.group(2).strip()
        if label and val:
            return label, [val]

    repli_bool = _BOOLEEN_SANS_SEP_RE.match(ligne)
    if repli_bool:
        label = _nettoyer_prefixe_libelle(repli_bool.group(1))
        val = (repli_bool.group(2) + (repli_bool.group(3) or "")).strip()
        if label:
            return label, [val]

    return None


def parse_text(text: str, known_units: list[str] | None = None) -> list[dict]:
    """Découpe un texte OCR et en extrait les champs candidats.

    Args:
        text: Texte issu de l'OCR.
        known_units: Liste optionnelle des unités connues (symboles et alias de
            ``config.json``) pour isoler proprement l'unité des intervalles de
            référence ou du texte adjacent.

    Returns:
        Liste de dictionnaires « champ extrait » (``field_id=None`` avant
        appariement par :func:`match_fields`).

    Edge cases:
        Un texte vide (ou ``None``) renvoie une liste vide. Aucune ligne n'est
        devinée : les libellés non reconnus seront marqués ``"unknown"`` par
        ``match_fields`` et jamais supprimés après extraction.
    """
    champs: list[dict] = []
    if not text:
        return champs

    for ligne_origine in text.splitlines():
        ligne = ligne_origine.strip()
        if not ligne:
            continue
        decoupe = _decouper_ligne(ligne)
        if not decoupe:
            continue
        label, cellules_valeur = decoupe
        valeurs = _valeur_unite_depuis_cellules(cellules_valeur, known_units)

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


def extract_value_and_unit(line: str, known_units: list[str] | None = None) -> dict:
    """Sépare la valeur et l'unité d'une ligne ou d'un fragment de valeur.

    Args:
        line: Ex. ``"Vitamine D : 25 ng/mL"`` ou ``"25 ng/mL"``.
        known_units: Unités connues facultatives (voir :func:`parse_text`).

    Returns:
        ``{"value": str|None, "unit": str|None, "number": float|None}``.
        La valeur et l'unité d'origine sont conservées ; si une unité inconnue
        suit le nombre, elle est tout de même retournée dans ``unit`` pour être
        bloquée par la normalisation plutôt qu'inventée ou masquée.
    """
    resultat = {"value": None, "unit": None, "number": None}
    if not line or not line.strip():
        return resultat

    morceaux = re.split(r"[:=\t|]", line.strip(), maxsplit=1)
    partie_valeur = (morceaux[1] if len(morceaux) == 2 else morceaux[0]).strip()
    if not partie_valeur:
        return resultat
    cellules = _decouper_cellules(partie_valeur) or [partie_valeur]
    return _valeur_unite_depuis_cellules(cellules, known_units)


def match_label(label: str, label_index: dict) -> dict:
    """Associe un libellé extrait à un identifiant de champ canonique.

    Returns:
        ``{"field_id": str|None, "status": "recognized"|"ambiguous"|"unknown"}``.
        Un libellé inconnu n'est jamais supprimé ni interprété de force.
    """
    cle = _normaliser_libelle(label)
    cle_sans_ponct = cle.rstrip(".:").strip()
    if not cle or not label_index:
        return {"field_id": None, "status": "unknown"}

    valeurs_candidates = []
    cles_a_tester = [cle]
    if cle_sans_ponct and cle_sans_ponct not in cles_a_tester:
        cles_a_tester.append(cle_sans_ponct)
    for c in cles_a_tester:
        if c in label_index:
            valeurs_candidates.append(label_index[c])
    if not valeurs_candidates:
        for cle_index, valeur in label_index.items():
            k_norm = _normaliser_libelle(str(cle_index)).rstrip(".:").strip()
            if k_norm in cles_a_tester:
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
    """Applique :func:`match_label` à une liste de champs extraits."""
    resultat: list[dict] = []
    for champ in fields or []:
        enrichi = dict(champ)
        appariement = match_label(champ.get("label") or "", label_index)
        enrichi["field_id"] = appariement["field_id"]
        enrichi["status"] = appariement["status"]
        resultat.append(enrichi)
    return resultat
