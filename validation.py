"""Validation des données, moteur de règles et comparaison des statuts.

Responsable : Développeur B (validation des données et règles).

Aucune classe n'est utilisée : uniquement des fonctions et des dictionnaires.

Trois familles de règles explicites sont supportées (voir ``config.json``) :

1. champ obligatoire manquant  -> le dossier devient ``A_VERIFIER`` ;
2. unité inconnue              -> le calcul du champ est bloqué, dossier ``A_VERIFIER`` ;
3. valeurs contradictoires     -> les valeurs sont conservées, dossier ``A_VERIFIER``.

Le moteur ne produit JAMAIS de conclusion médicale. Il ne fait que vérifier la
cohérence de données fictives selon des règles configurées.

Contrat du dictionnaire « problème » (issue) ::

    {
        "code": str,        # "MISSING_REQUIRED_FIELD" | "UNKNOWN_UNIT" | "CONTRADICTORY_VALUES"
        "severity": str,    # "warning" | "error"
        "message": str,     # explication lisible
        "field_id": str|None,
        "rule_id": str|None,
        "source": str|None, # ligne d'origine éventuelle
    }

Contrat du dictionnaire « trace de règle » ::

    {
        "rule_id": str,
        "triggered": bool,
        "explanation": str,
        "field_id": str|None,
    }
"""

from __future__ import annotations

import os
import re

from common import (
    A_VERIFIER,
    COHERENT_SELON_REGLES,
    NON_EVALUABLE,
    REJETE,
    load_csv_rows,
)

_PROFIL_RE = re.compile(r"profil\s*:\s*([A-Za-z0-9_-]+)", re.IGNORECASE)


def _normaliser_valeur_comparaison(champ: dict) -> tuple[str, str]:
    """Retourne une clé normalisée pour comparer deux valeurs d'un même champ.

    Returns:
        Un tuple ``(cle_comparaison, affichage_origine)``.
    """
    nombre = champ.get("number")
    valeur_brute = champ.get("value")
    unite = (champ.get("unit") or "").strip()

    if nombre is not None and not isinstance(nombre, bool):
        cle_num = f"num:{round(float(nombre), 6)}|{unite}"
        affichage = f"{valeur_brute} {unite}".strip() if valeur_brute is not None else str(nombre)
        return cle_num, affichage

    texte = " ".join(str(valeur_brute or "").split())
    return f"str:{texte.lower()}", texte


def load_rules(config: dict) -> list[dict]:
    """Retourne les règles de vérification activées.

    Args:
        config: Dictionnaire de configuration (clé ``"rules"``).

    Returns:
        La liste des règles dont le champ ``enabled`` vaut ``True``.

    Edge cases:
        Une configuration sans règle renvoie une liste vide (aucune erreur).
    """
    if not isinstance(config, dict):
        return []

    regles = config.get("rules") or []
    if not isinstance(regles, list):
        return []

    actives: list[dict] = []
    profiles_map: dict[str, list[str]] = {}
    for prof in config.get("profiles") or []:
        if isinstance(prof, dict):
            pid = str(prof.get("profile_id") or "").strip().lower()
            if pid:
                profiles_map[pid] = list(prof.get("required_fields") or [])

    bounds_map: dict[str, dict] = {}
    accepted_units_map: dict[str, list[str]] = {}
    for champ in config.get("fields") or []:
        if not isinstance(champ, dict):
            continue
        fid = str(champ.get("field_id") or champ.get("id") or "").strip()
        if not fid:
            continue
        if "min_possible" in champ or "max_possible" in champ:
            bounds_map[fid] = {
                "min": champ.get("min_possible"),
                "max": champ.get("max_possible"),
            }
        if champ.get("accepted_units"):
            accepted_units_map[fid] = list(champ.get("accepted_units") or [])

    for r in regles:
        if not (isinstance(r, dict) and r.get("enabled") is True):
            continue
        copie = dict(r)
        cat = copie.get("category")
        if cat == "missing_field" and profiles_map and "profiles" not in copie:
            copie["profiles"] = profiles_map
        elif cat == "impossible_value" and bounds_map and "bounds" not in copie:
            copie["bounds"] = bounds_map
        elif cat == "unknown_unit" and accepted_units_map and "field_accepted_units" not in copie:
            copie["field_accepted_units"] = accepted_units_map
        actives.append(copie)

    return actives


def load_expected_statuses(path: str) -> dict:
    """Charge les statuts attendus depuis un fichier CSV.

    Args:
        path: Chemin de ``expected_status.csv``.

    Returns:
        Un dictionnaire ``case_id -> expected_status``.

    Raises:
        FileNotFoundError: Si le fichier n'existe pas.

    Edge cases:
        Un statut attendu vide est conservé tel quel : il ne bloque pas le
        chargement des autres lignes.
    """
    if not path or not os.path.isfile(path):
        raise FileNotFoundError(f"Fichier des statuts attendus introuvable : {path}")

    lignes = load_csv_rows(path)
    statuts: dict[str, str] = {}
    for ligne in lignes:
        cid = (ligne.get("case_id") or "").strip()
        if not cid:
            continue
        statuts[cid] = (ligne.get("expected_status") or "").strip()
    return statuts


def find_missing_required_fields(
    fields: list[dict], rules: list[dict], profile_id: str | None = None
) -> list[dict]:
    """Détecte les champs obligatoires absents.

    Args:
        fields: Liste de champs extraits (voir ``extraction.py``).
        rules: Règles activées (catégorie ``missing_field``).
        profile_id: Profil explicite du dossier (ex. colonne ``profile_id`` du
            manifeste). Si absent ou vide, le profil est cherché dans le texte
            des champs (ligne « Profil : ... »).

    Returns:
        La liste des problèmes correspondants (voir module).

    Edge cases:
        Aucun champ n'est obligatoire tant que la configuration ne le déclare
        pas explicitement comme tel.
    """
    regles_manquantes = [
        r for r in (rules or [])
        if isinstance(r, dict) and r.get("category") == "missing_field"
    ]
    if not regles_manquantes:
        return []

    presents: set[str] = set()
    profil_detecte = (profile_id or "").strip().lower()
    if profil_detecte == "aucun":
        profil_detecte = ""
    for champ in fields or []:
        if not isinstance(champ, dict):
            continue
        fid = (champ.get("field_id") or "").strip()
        valeur = champ.get("value")
        if fid and valeur is not None and str(valeur).strip() != "":
            presents.add(fid)
        if not profil_detecte:
            for texte_cand in (champ.get("source") or "", str(valeur or "")):
                m = _PROFIL_RE.search(texte_cand)
                if m:
                    cand = m.group(1).strip().lower()
                    if cand and cand != "aucun":
                        profil_detecte = cand
                        break

    problemes: list[dict] = []
    deja_signales: set[str] = set()

    for regle in regles_manquantes:
        rule_id = regle.get("rule_id")
        requis = list(regle.get("required_fields") or [])
        profiles_regle = regle.get("profiles") or {}
        if profil_detecte and isinstance(profiles_regle, dict) and profil_detecte in profiles_regle:
            requis.extend(profiles_regle[profil_detecte] or [])
        for field_id in requis:
            fid = str(field_id).strip()
            if fid and fid not in presents and fid not in deja_signales:
                deja_signales.add(fid)
                problemes.append(
                    {
                        "code": "MISSING_REQUIRED_FIELD",
                        "severity": "error",
                        "message": f"Champ obligatoire manquant : '{fid}'.",
                        "field_id": fid,
                        "rule_id": rule_id,
                        "source": None,
                    }
                )

    return problemes


def find_unknown_units(normalized_fields: list[dict], rules: list[dict]) -> list[dict]:
    """Détecte les champs dont l'unité est inconnue ou le calcul bloqué.

    Args:
        normalized_fields: Liste de champs normalisés (voir ``normalization.py``).
        rules: Règles activées (catégorie ``unknown_unit``).

    Returns:
        La liste des problèmes correspondants.

    Edge cases:
        Un champ sans unité demandée n'est pas considéré comme une erreur.
    """
    regles_unites = [
        r for r in (rules or [])
        if isinstance(r, dict) and r.get("category") == "unknown_unit"
    ]
    if not regles_unites:
        return []

    rule_id = regles_unites[0].get("rule_id")
    accepted_map = regles_unites[0].get("field_accepted_units") or {}
    problemes: list[dict] = []

    for champ in normalized_fields or []:
        if not isinstance(champ, dict):
            continue
        label = champ.get("label") or "champ inconnu"
        unite = (champ.get("unit") or "").strip()
        fid = champ.get("field_id")

        if champ.get("status") == "blocked":
            raison = champ.get("reason") or f"Unité inconnue ou calcul bloqué pour '{label}' ({unite})."
            problemes.append(
                {
                    "code": "UNKNOWN_UNIT",
                    "severity": "error",
                    "message": raison,
                    "field_id": fid,
                    "rule_id": rule_id,
                    "source": champ.get("source"),
                }
            )
        elif fid and unite and isinstance(accepted_map, dict) and fid in accepted_map:
            acceptees = accepted_map[fid]
            if acceptees and unite not in acceptees:
                problemes.append(
                    {
                        "code": "UNKNOWN_UNIT",
                        "severity": "error",
                        "message": (
                            f"Unité '{unite}' incompatible avec le champ '{fid}' "
                            f"(unités acceptées : {', '.join(acceptees)})."
                        ),
                        "field_id": fid,
                        "rule_id": rule_id,
                        "source": champ.get("source"),
                    }
                )

    return problemes


def find_contradictory_values(fields: list[dict], rules: list[dict]) -> list[dict]:
    """Détecte les valeurs contradictoires entre champs.

    Args:
        fields: Liste de champs extraits.
        rules: Règles activées (catégorie ``contradictory_values``).

    Returns:
        La liste des problèmes correspondants.

    Edge cases:
        Les valeurs contradictoires sont CONSERVÉES dans le problème : elles ne
        sont jamais supprimées ni arbitrées automatiquement.
    """
    regles_contra = [
        r for r in (rules or [])
        if isinstance(r, dict) and r.get("category") == "contradictory_values"
    ]
    if not regles_contra:
        return []

    rule_id = regles_contra[0].get("rule_id")

    # Regrouper les occurrences par field_id (ou libellé normalisé si non reconnu).
    groupes: dict[str, list[dict]] = {}
    for champ in fields or []:
        if not isinstance(champ, dict):
            continue
        if champ.get("value") is None or str(champ.get("value")).strip() == "":
            continue
        fid = (champ.get("field_id") or "").strip()
        label_norm = " ".join((champ.get("label") or "").split()).lower()
        cle_groupe = f"id:{fid}" if fid else (f"label:{label_norm}" if label_norm else "")
        if not cle_groupe:
            continue
        groupes.setdefault(cle_groupe, []).append(champ)

    problemes: list[dict] = []
    for cle_groupe, occurrences in groupes.items():
        if len(occurrences) < 2:
            continue

        cles_distinctes: list[str] = []
        valeurs_affichees: list[str] = []
        sources: list[str] = []

        for occ in occurrences:
            cle_val, affichage = _normaliser_valeur_comparaison(occ)
            if cle_val not in cles_distinctes:
                cles_distinctes.append(cle_val)
            if affichage not in valeurs_affichees:
                valeurs_affichees.append(affichage)
            src = occ.get("source")
            if src:
                sources.append(str(src))

        if len(cles_distinctes) > 1:
            premier = occurrences[0]
            fid = premier.get("field_id")
            nom_affiche = fid or premier.get("label") or cle_groupe
            problemes.append(
                {
                    "code": "CONTRADICTORY_VALUES",
                    "severity": "error",
                    "message": (
                        f"Valeurs contradictoires conservées pour '{nom_affiche}' : "
                        + " vs ".join(valeurs_affichees)
                    ),
                    "field_id": fid,
                    "rule_id": rule_id,
                    "source": " | ".join(sources) if sources else None,
                }
            )

    return problemes


def _find_impossible_values(
    fields: list[dict], normalized_fields: list[dict], rules: list[dict]
) -> list[dict]:
    """Détecte les valeurs physiquement impossibles si une règle ``impossible_value`` est configurée."""
    regles_imp = [
        r for r in (rules or [])
        if isinstance(r, dict) and r.get("category") == "impossible_value"
    ]
    if not regles_imp:
        return []

    problemes: list[dict] = []
    for regle in regles_imp:
        rule_id = regle.get("rule_id")
        bornes = regle.get("bounds") or {}
        if not isinstance(bornes, dict):
            continue

        for idx, champ in enumerate(fields or []):
            if not isinstance(champ, dict):
                continue
            fid = champ.get("field_id")
            if not fid or fid not in bornes:
                continue
            limites = bornes[fid]
            if not isinstance(limites, dict):
                continue

            # Utiliser la valeur normalisée si disponible, sinon le nombre brut.
            val = None
            if idx < len(normalized_fields or []) and isinstance(normalized_fields[idx], dict):
                if normalized_fields[idx].get("status") == "blocked":
                    continue
                val = normalized_fields[idx].get("normalized_value")
            if val is None:
                val = champ.get("number")
            if val is None or isinstance(val, bool):
                continue

            min_val = limites.get("min")
            max_val = limites.get("max")
            if (min_val is not None and float(val) < float(min_val)) or (
                max_val is not None and float(val) > float(max_val)
            ):
                problemes.append(
                    {
                        "code": "IMPOSSIBLE_VALUE",
                        "severity": "error",
                        "message": (
                            f"Valeur physiquement impossible pour '{fid}' : "
                            f"{champ.get('value')} {champ.get('unit') or ''}".strip()
                        ),
                        "field_id": fid,
                        "rule_id": rule_id,
                        "source": champ.get("source"),
                    }
                )

    return problemes


def build_issues(
    fields: list[dict],
    normalized_fields: list[dict],
    rules: list[dict],
    profile_id: str | None = None,
) -> list[dict]:
    """Construit la liste complète des problèmes d'un dossier.

    Args:
        fields: Liste de champs extraits.
        normalized_fields: Liste de champs normalisés.
        rules: Règles activées.
        profile_id: Profil explicite du dossier (facultatif).

    Returns:
        La liste des problèmes, toutes catégories confondues.

    Edge cases:
        Un dossier sans problème renvoie une liste vide.
    """
    problemes: list[dict] = []
    problemes.extend(find_missing_required_fields(fields, rules, profile_id))
    problemes.extend(find_unknown_units(normalized_fields, rules))
    problemes.extend(find_contradictory_values(fields, rules))
    problemes.extend(_find_impossible_values(fields, normalized_fields, rules))
    return problemes


def evaluate_rule(rule: dict, data: dict) -> dict:
    """Évalue une règle unique sur les données d'un dossier.

    Args:
        rule: Une règle issue de la configuration.
        data: Dictionnaire contenant ``fields`` et ``normalized_fields``.

    Returns:
        Une trace de règle (voir module) indiquant si la règle s'est déclenchée.

    Edge cases:
        Une règle dont la catégorie est inconnue renvoie ``triggered = False``.
    """
    rule = rule or {}
    data = data or {}
    rule_id = str(rule.get("rule_id") or "")
    categorie = rule.get("category") or ""
    fields = data.get("fields") or []
    normalized_fields = data.get("normalized_fields") or []

    if categorie == "missing_field":
        problemes = find_missing_required_fields(fields, [rule], data.get("profile_id"))
    elif categorie == "unknown_unit":
        problemes = find_unknown_units(normalized_fields, [rule])
    elif categorie == "contradictory_values":
        problemes = find_contradictory_values(fields, [rule])
    elif categorie == "impossible_value":
        problemes = _find_impossible_values(fields, normalized_fields, [rule])
    else:
        return {
            "rule_id": rule_id,
            "triggered": False,
            "explanation": f"Catégorie de règle non reconnue : '{categorie}'.",
            "field_id": None,
        }

    if problemes:
        messages = "; ".join(p["message"] for p in problemes)
        return {
            "rule_id": rule_id,
            "triggered": True,
            "explanation": messages,
            "field_id": problemes[0].get("field_id"),
        }

    return {
        "rule_id": rule_id,
        "triggered": False,
        "explanation": "Règle vérifiée : aucune anomalie détectée.",
        "field_id": None,
    }


def evaluate_rules(rules: list[dict], data: dict) -> list[dict]:
    """Évalue toutes les règles activées pour un dossier.

    Args:
        rules: Règles activées.
        data: Dictionnaire contenant ``fields`` et ``normalized_fields``.

    Returns:
        La liste des traces de règles évaluées.

    Edge cases:
        Une liste de règles vide renvoie une liste vide.
    """
    return [evaluate_rule(regle, data) for regle in (rules or [])]


def compute_status(issues: list[dict], text_result: dict, rules: list[dict]) -> str:
    """Calcule le statut technique de vérification d'un dossier.

    Args:
        issues: Problèmes détectés.
        text_result: Résultat de texte (voir ``documents.py``).
        rules: Règles activées.

    Returns:
        Un statut parmi ``COHERENT_SELON_REGLES``, ``A_VERIFIER``,
        ``NON_EVALUABLE`` ou ``REJETE``.

    Edge cases:
        Sans texte exploitable, le statut est ``NON_EVALUABLE`` ou ``REJETE`` ;
        un problème déclenché donne ``A_VERIFIER`` ; sinon
        ``COHERENT_SELON_REGLES``.
    """
    text_result = text_result or {}
    texte = (text_result.get("text") or "").strip()
    succes = bool(text_result.get("success"))

    if not succes or not texte:
        messages = " ".join(
            str(e).lower()
            for e in list(text_result.get("errors") or []) + list(text_result.get("warnings") or [])
        )
        if (
            text_result.get("rejected")
            or "corromp" in messages
            or "illisible" in messages
            or "cannot identify image file" in messages
        ):
            return REJETE
        return NON_EVALUABLE

    if issues:
        return A_VERIFIER

    return COHERENT_SELON_REGLES


def validate_case(case_result: dict, rules: list[dict]) -> dict:
    """Enrichit un résultat de dossier avec les problèmes et le statut.

    Args:
        case_result: Résultat partiel d'un dossier (voir ``pipeline.py``).
        rules: Règles activées.

    Returns:
        Le résultat complété des clés ``issues``, ``rule_traces`` et
        ``status``.

    Edge cases:
        Un dossier sans champ produit tout de même un statut, sans exception.
    """
    resultat = dict(case_result or {})
    fields = resultat.get("extracted_fields") or []
    normalized_fields = resultat.get("normalized_fields") or []
    text_result = resultat.get("text_result") or {}

    profile_id = resultat.get("profile_id")
    issues = build_issues(fields, normalized_fields, rules or [], profile_id=profile_id)
    traces = evaluate_rules(
        rules or [],
        {"fields": fields, "normalized_fields": normalized_fields, "profile_id": profile_id},
    )
    statut = compute_status(issues, text_result, rules or [])

    # Si du texte a été lu mais qu'aucun champ n'est reconnu ni numérique (ex. note administrative pure)
    if statut == COHERENT_SELON_REGLES:
        a_mesure = any(
            (isinstance(f, dict) and (f.get("field_id") or f.get("number") is not None))
            for f in fields
        )
        if not a_mesure:
            statut = NON_EVALUABLE

    resultat["issues"] = issues
    resultat["rule_traces"] = traces
    resultat["status"] = statut
    return resultat


def compare_expected_status(case_id: str, actual_status: str, expected_statuses: dict) -> dict:
    """Compare le statut obtenu avec le statut attendu d'un dossier.

    Args:
        case_id: Identifiant du dossier.
        actual_status: Statut calculé par l'application.
        expected_statuses: Dictionnaire ``case_id -> expected_status``.

    Returns:
        Un dictionnaire ``{"case_id", "expected", "actual", "match",
        "explanation"}``.

    Edge cases:
        Un dossier sans statut attendu renvoie ``match = False`` avec une
        explication indiquant l'absence de référence.
    """
    attendu = ""
    if isinstance(expected_statuses, dict):
        attendu = str(expected_statuses.get(case_id) or "").strip()

    obtenu = str(actual_status or "").strip()

    if not attendu:
        return {
            "case_id": case_id,
            "expected": "",
            "actual": obtenu,
            "match": False,
            "explanation": f"Aucun statut attendu de référence pour le dossier '{case_id}'.",
        }

    est_egal = attendu == obtenu
    if est_egal:
        explication = f"Statut conforme à la référence ({obtenu})."
    else:
        explication = f"Écart détecté : attendu '{attendu}', obtenu '{obtenu}'."

    return {
        "case_id": case_id,
        "expected": attendu,
        "actual": obtenu,
        "match": est_egal,
        "explanation": explication,
    }
