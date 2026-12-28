"""Orchestration du traitement d'un ou plusieurs dossiers.

Responsable : fichier partagé. Propriétaire de l'intégration : Développeur A.

Aucune classe n'est utilisée : uniquement des fonctions et des dictionnaires.

Ce module COORDONNE les autres modules sans jamais dupliquer leur logique :
lecture des documents, extraction, normalisation, validation, règles, puis
restitution (rapports, exports, graphiques).

Contrat du dictionnaire « résultat de dossier » (CaseResult) ::

    {
        "case_id": str,
        "text_result": dict,        # voir documents.py
        "extracted_fields": list,   # voir extraction.py
        "normalized_fields": list,  # voir normalization.py
        "issues": list,             # voir validation.py
        "rule_traces": list,        # voir validation.py
        "status": str,              # statut technique de vérification
        "warnings": list,           # avertissements de traitement
    }

Contrat du dictionnaire « synthèse » (summary) ::

    {
        "total": int,               # nombre de dossiers traités
        "by_status": dict,          # statut -> nombre de dossiers
        "issues_by_category": dict, # catégorie -> nombre de problèmes
        "comparisons": list,        # comparaisons attendu/obtenu
    }

Une erreur sur un dossier ne doit JAMAIS interrompre le traitement des autres
dossiers (voir « Edge cases » de :func:`process_all_cases`).
"""

from __future__ import annotations

import os

import documents
import extraction
import normalization
import reporting
import validation
from common import (
    ALL_STATUSES,
    DISCLAIMER,
    PROJECT_DIR,
    REJETE,
    load_config,
    load_csv_rows,
    resolve_path,
)


def process_case(case: dict, config: dict, label_index: dict, rules: list[dict]) -> dict:
    """Traite un seul dossier de bout en bout.

    Args:
        case: Une ligne du manifeste (``case_id``, ``image_path``, ...).
        config: Dictionnaire de configuration.
        label_index: Index ``libellé_normalisé -> field_id`` (catalogue).
        rules: Règles de vérification activées.

    Returns:
        Un dictionnaire « résultat de dossier » (voir module). Le statut,
        ``issues`` et ``rule_traces`` sont produits par ``validation.py``.

    Edge cases:
        Un dossier dont l'image est absente utilise la transcription de secours ;
        un dossier sans texte exploitable n'extrait aucun champ et est marqué
        ``NON_EVALUABLE`` par la validation, sans lever d'exception de lecture.
    """
    case = case or {}
    config = config or {}
    case_id = case.get("case_id") or ""
    image_path = case.get("image_path") or None
    transcription_path = case.get("transcription_path") or None

    text_result = documents.get_text_for_case(
        case_id, image_path, transcription_path, config
    )

    extracted_fields: list[dict] = []
    if text_result.get("success") and (text_result.get("text") or "").strip():
        candidats = extraction.parse_text(text_result["text"])
        extracted_fields = extraction.match_fields(candidats, label_index)

    # Transmettre l'unité cible du catalogue au normaliseur (conversion vers
    # ``target_unit`` et blocage des dimensions incompatibles).
    try:
        catalogue = normalization.load_field_catalog(config)
    except Exception:
        catalogue = {}
    if isinstance(catalogue, dict) and extracted_fields:
        enrichis_cible = []
        for champ in extracted_fields:
            copie = dict(champ)
            definition = catalogue.get(copie.get("field_id") or "")
            if (
                isinstance(definition, dict)
                and definition.get("target_unit")
                and "target_unit" not in copie
            ):
                copie["target_unit"] = definition["target_unit"]
            enrichis_cible.append(copie)
        extracted_fields = enrichis_cible

    units = config.get("units") or []
    conversions = config.get("conversions") or []
    normalized_fields = normalization.normalize_fields(extracted_fields, units, conversions)

    profil_id = case.get("profile_id")
    case_result = {
        "case_id": case_id,
        "profile_id": str(profil_id).strip() if profil_id and str(profil_id).strip() else None,
        "text_result": text_result,
        "extracted_fields": extracted_fields,
        "normalized_fields": normalized_fields,
        "issues": [],
        "rule_traces": [],
        "status": "",
        "warnings": list(text_result.get("warnings") or []),
    }

    valide = validation.validate_case(case_result, rules)
    resultat = dict(case_result)
    if isinstance(valide, dict):
        resultat.update(valide)

    # Garantir la présence de toutes les clés du contrat CaseResult.
    resultat["case_id"] = resultat.get("case_id") or case_id
    for cle in ("issues", "rule_traces", "warnings"):
        if resultat.get(cle) is None:
            resultat[cle] = []
    if resultat.get("normalized_fields") is None:
        resultat["normalized_fields"] = normalized_fields
    if resultat.get("status") is None:
        resultat["status"] = ""
    return resultat


def process_all_cases(manifest_rows: list[dict], config: dict) -> list[dict]:
    """Traite tous les dossiers listés dans le manifeste.

    Args:
        manifest_rows: Lignes du manifeste (voir ``common.load_csv_rows``).
        config: Dictionnaire de configuration.

    Returns:
        La liste des résultats de dossiers, dans l'ordre du manifeste.

    Edge cases:
        Si un dossier échoue, il est marqué ``REJETE`` avec une raison (dans
        ``warnings`` et ``text_result["errors"]``), et le traitement des
        dossiers suivants CONTINUE. Une liste vide renvoie une liste vide.
    """
    config = config or {}
    warnings_globaux: list[str] = []

    try:
        catalogue = normalization.load_field_catalog(config)
        label_index = normalization.build_label_index(catalogue)
    except Exception as exc:
        label_index = {}
        warnings_globaux.append(f"Index du catalogue de champs indisponible : {exc}")

    try:
        rules = validation.load_rules(config)
    except Exception as exc:
        rules = []
        warnings_globaux.append(f"Chargement des règles indisponible : {exc}")

    resultats: list[dict] = []
    for ligne in manifest_rows or []:
        try:
            resultat = process_case(ligne, config, label_index, rules)
        except Exception as exc:
            case_id = (ligne or {}).get("case_id", "") if isinstance(ligne, dict) else ""
            raison = f"Échec du traitement du dossier : {type(exc).__name__} : {exc}"
            resultat = {
                "case_id": case_id,
                "text_result": {
                    "text": "",
                    "success": False,
                    "source": "unknown",
                    "warnings": [],
                    "errors": [raison],
                },
                "extracted_fields": [],
                "normalized_fields": [],
                "issues": [],
                "rule_traces": [],
                "status": REJETE,
                "warnings": [raison],
            }

        for msg in warnings_globaux:
            if msg not in resultat["warnings"]:
                resultat["warnings"].append(msg)
        resultats.append(resultat)

    return resultats


def build_summary(results: list[dict], comparisons: list[dict]) -> dict:
    """Construit la synthèse globale à partir des résultats.

    Args:
        results: Liste de résultats de dossiers.
        comparisons: Liste de comparaisons attendu/obtenu.

    Returns:
        Un dictionnaire « synthèse » (voir module). Les comptes par statut et
        par catégorie de problème ne font qu'agréger les valeurs déjà produites.

    Edge cases:
        Une liste de résultats vide renvoie une synthèse à zéro (``total = 0``,
        compteurs à ``0``), sans erreur.
    """
    results = results or []
    by_status = {statut: 0 for statut in ALL_STATUSES}
    issues_by_category: dict[str, int] = {}

    for res in results:
        res = res or {}
        statut = res.get("status") or ""
        by_status[statut] = by_status.get(statut, 0) + 1
        for pb in res.get("issues") or []:
            pb = pb or {}
            categorie = pb.get("code") or pb.get("category") or "INCONNU"
            issues_by_category[categorie] = issues_by_category.get(categorie, 0) + 1

    return {
        "total": len(results),
        "by_status": by_status,
        "issues_by_category": issues_by_category,
        "comparisons": list(comparisons or []),
    }


def run_pipeline(config_path: str = "config.json") -> dict:
    """Point d'entrée du traitement complet.

    Lit la configuration et le manifeste, traite tous les dossiers, compare
    avec les statuts attendus, construit la synthèse puis écrit les livrables
    dans le dossier ``outputs_dir`` (rapports texte, CSV, JSON, graphiques PNG
    et brouillon d'e-mail).

    Args:
        config_path: Chemin du fichier de configuration.

    Returns:
        Un dictionnaire ``{"results": list, "summary": dict}``.

    Raises:
        FileNotFoundError: Si le fichier de configuration est introuvable.

    Edge cases:
        Un manifeste vide produit des résultats et une synthèse vides, sans
        erreur ; les fichiers de sortie sont tout de même générés.
    """
    config = load_config(config_path)

    manifest_path = resolve_path(config, "manifest")
    manifest_rows = load_csv_rows(manifest_path)

    results = process_all_cases(manifest_rows, config)

    # Détection des images en doublon (même empreinte SHA-256) : signalée en
    # avertissement sans jamais modifier le statut calculé par la validation.
    try:
        chemins_par_cas: dict[str, str] = {}
        for ligne in manifest_rows or []:
            cid = (ligne or {}).get("case_id") or ""
            img = (ligne or {}).get("image_path") or ""
            if not cid or not img:
                continue
            chemin_img = img if os.path.isabs(img) else os.path.join(PROJECT_DIR, img)
            if os.path.isfile(chemin_img):
                chemins_par_cas[cid] = chemin_img
        doublons = documents.find_duplicate_images(list(chemins_par_cas.values()))
        if doublons:
            for res in results:
                cid = res.get("case_id", "")
                img_cas = chemins_par_cas.get(cid)
                if not img_cas:
                    continue
                for chemins in doublons.values():
                    if img_cas in chemins:
                        autres = [
                            autre_cid
                            for autre_cid, autre_img in chemins_par_cas.items()
                            if autre_img in chemins and autre_cid != cid
                        ]
                        if autres:
                            res.setdefault("warnings", []).append(
                                "Image identique (même empreinte SHA-256) au(x) dossier(s) : "
                                + ", ".join(sorted(autres))
                                + "."
                            )
    except Exception:
        pass

    expected_statuses: dict = {}
    try:
        expected_path = resolve_path(config, "expected_status")
        expected_statuses = validation.load_expected_statuses(expected_path)
    except Exception:
        expected_statuses = {}

    comparisons: list[dict] = []
    for res in results:
        cid = res.get("case_id", "")
        statut = res.get("status", "")
        comp = None
        raison_erreur = "Comparaison attendu/obtenu indisponible."
        try:
            comp = validation.compare_expected_status(cid, statut, expected_statuses)
        except Exception as exc:
            comp = None
            raison_erreur = f"Comparaison attendu/obtenu indisponible : {exc}"
        if isinstance(comp, dict):
            comparisons.append(comp)
        else:
            comparisons.append(
                {
                    "case_id": cid,
                    "expected": expected_statuses.get(cid, ""),
                    "actual": statut,
                    "match": False,
                    "explanation": raison_erreur,
                }
            )

    summary = build_summary(results, comparisons)

    # Restitution : rapports, exports CSV/JSON, graphiques et brouillon d'e-mail.
    outputs_dir = resolve_path(config, "outputs_dir")
    os.makedirs(outputs_dir, exist_ok=True)

    global_report_path = os.path.join(outputs_dir, "rapport_global.txt")
    with open(global_report_path, "w", encoding="utf-8") as fichier:
        fichier.write(reporting.build_summary_report(summary))

    rapports_dir = os.path.join(outputs_dir, "rapports")
    os.makedirs(rapports_dir, exist_ok=True)
    csv_rows = []
    tous_les_problemes = []
    for res in results:
        cid = res.get("case_id", "")
        with open(os.path.join(rapports_dir, f"{cid}.txt"), "w", encoding="utf-8") as fichier:
            fichier.write(reporting.build_case_report(res))
        text_res = res.get("text_result") or {}
        csv_rows.append(
            {
                "case_id": cid,
                "status": res.get("status", ""),
                "text_source": text_res.get("source", ""),
                "text_success": text_res.get("success", False),
                "nb_extracted_fields": len(res.get("extracted_fields") or []),
                "nb_issues": len(res.get("issues") or []),
                "warnings": " ; ".join(str(w) for w in (res.get("warnings") or [])),
            }
        )
        tous_les_problemes.extend(res.get("issues") or [])

    reporting.export_results_csv(csv_rows, os.path.join(outputs_dir, "resultats.csv"))
    reporting.export_results_json(
        {"disclaimer": DISCLAIMER, "results": results, "summary": summary},
        os.path.join(outputs_dir, "resultats.json"),
    )
    reporting.make_status_chart(results, os.path.join(outputs_dir, "statuts.png"))
    reporting.make_issue_chart(tous_les_problemes, os.path.join(outputs_dir, "problemes.png"))

    draft = reporting.build_email_draft(summary, global_report_path)
    reporting.save_email_draft(draft, os.path.join(outputs_dir, "brouillon_email.txt"))

    return {"results": results, "summary": summary}
