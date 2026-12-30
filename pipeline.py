"""Orchestration de l'analyse OCR d'images uploadées.

Aucune classe n'est utilisée : uniquement des fonctions et des dictionnaires.

Ce module COORDONNE les autres modules sans dupliquer leur logique :
extraction OCR de l'image (``documents.py``), parsing du texte (``extraction.py``),
normalisation des unités (``normalization.py``), validation et règles
(``validation.py``), puis restitution (``reporting.py``).

Il ne lit NI manifeste CSV, NI statuts attendus, NI transcription ``.txt`` :
seules les images fournies par l'utilisateur sont analysées.

Contrat du dictionnaire « résultat d'image » (CaseResult) ::

    {
        "case_id": str,             # identifiant interne unique du lot
        "image_name": str,          # nom original du fichier uploadé
        "profile_id": str|None,     # profil explicite ou détecté (« Profil : ... »)
        "text_result": dict,        # voir documents.py (contient provider)
        "extracted_fields": list,   # voir extraction.py
        "normalized_fields": list,  # voir normalization.py
        "issues": list,             # voir validation.py
        "rule_traces": list,        # voir validation.py
        "status": str,              # statut technique calculé par validation.py
        "warnings": list,           # avertissements de traitement
    }

Une erreur sur une image ne doit JAMAIS interrompre l'analyse des autres images.

« simulation pédagogique, sans usage diagnostique ».
"""

from __future__ import annotations

import os
import re

import documents
import extraction
import normalization
import pdf_report
import reporting
import validation
from common import (
    ALL_STATUSES,
    DISCLAIMER,
    NON_EVALUABLE,
    REJETE,
    resolve_path,
)


def _construire_unites_connues(config: dict) -> list[str]:
    """Réunit les symboles d'unités, alias et unités acceptées du catalogue."""
    trouvees: set[str] = set()
    for entree in config.get("units") or []:
        if isinstance(entree, dict):
            sym = str(entree.get("symbol") or "").strip()
            if sym:
                trouvees.add(sym)
            for alias in entree.get("aliases") or []:
                if str(alias).strip():
                    trouvees.add(str(alias).strip())
        elif isinstance(entree, str) and entree.strip():
            trouvees.add(entree.strip())
    for champ in config.get("fields") or []:
        if isinstance(champ, dict):
            for u in champ.get("accepted_units") or []:
                if str(u).strip():
                    trouvees.add(str(u).strip())
            if champ.get("target_unit"):
                trouvees.add(str(champ["target_unit"]).strip())
    return sorted(trouvees)


def _nettoyer_case_id(nom_base: str) -> str:
    """Nettoie un nom de fichier en identifiant sûr pour les noms de rapports."""
    base = os.path.splitext(os.path.basename(nom_base or "image"))[0]
    base = re.sub(r"[^A-Za-z0-9_.-]+", "_", base).strip("._")
    return base or "image"


def _preparer_items(
    items: list,
    profile_id: str | None,
    ocr_provider: str | None,
    api_key: str | None,
) -> list[dict]:
    """Uniformise la liste d'entrées (chemins str ou dictionnaires) en items dicts."""
    prepares: list[dict] = []
    ids_utilises: set[str] = set()

    for idx, brut in enumerate(items or []):
        if isinstance(brut, str):
            entree = {"image_path": brut}
        elif isinstance(brut, dict):
            entree = dict(brut)
        else:
            entree = {"image_path": "", "image_name": f"entree_{idx + 1}"}

        chemin = entree.get("image_path") or ""
        nom_original = entree.get("image_name") or (os.path.basename(chemin) if chemin else f"image_{idx + 1}")
        base_id = _nettoyer_case_id(nom_original)
        case_id = base_id
        compteur = 2
        while case_id in ids_utilises:
            case_id = f"{base_id}_{compteur}"
            compteur += 1
        ids_utilises.add(case_id)

        pid_item = entree.get("profile_id")
        pid_effectif = pid_item if pid_item is not None else profile_id
        if isinstance(pid_effectif, str):
            pid_effectif = pid_effectif.strip() or None
        else:
            pid_effectif = None

        prov_item = entree.get("ocr_provider")
        prov_effectif = prov_item if prov_item is not None else ocr_provider
        if isinstance(prov_effectif, str):
            prov_effectif = prov_effectif.strip().lower() or None
        else:
            prov_effectif = None

        prepares.append(
            {
                "case_id": case_id,
                "image_name": str(nom_original),
                "image_path": str(chemin) if chemin else "",
                "profile_id": pid_effectif,
                "ocr_provider": prov_effectif,
                "api_key": entree.get("api_key") if entree.get("api_key") is not None else api_key,
            }
        )
    return prepares


def process_case(case: dict, config: dict, label_index: dict, rules: list[dict]) -> dict:
    """Analyse une seule image de bout en bout via OCR (sans secours .txt).

    Args:
        case: Dictionnaire décrivant l'image (``case_id``, ``image_path``,
            ``image_name``, ``profile_id`` optionnel, ``ocr_provider`` optionnel).
        config: Dictionnaire de configuration.
        label_index: Index ``libellé_normalisé -> field_id``.
        rules: Règles de vérification activées.

    Returns:
        Un dictionnaire « résultat d'image » (voir module). ``status``, ``issues``
        et ``rule_traces`` proviennent de ``validation.py``.
    """
    case = case or {}
    config = config or {}
    case_id = case.get("case_id") or _nettoyer_case_id(case.get("image_name") or "image")
    image_name = case.get("image_name") or (os.path.basename(case.get("image_path") or "") or case_id)
    image_path = case.get("image_path") or ""
    profile_id_explicite = case.get("profile_id")
    ocr_provider = case.get("ocr_provider")

    text_result = documents.extract_text_from_image(
        image_path,
        config=config,
        provider=ocr_provider,
        api_key=case.get("api_key"),
    )

    extracted_fields: list[dict] = []
    if text_result.get("success") and (text_result.get("text") or "").strip():
        unites_connues = _construire_unites_connues(config)
        candidats = extraction.parse_text(text_result["text"], known_units=unites_connues)
        extracted_fields = extraction.match_fields(candidats, label_index)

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

    profil_effectif = None
    if profile_id_explicite and str(profile_id_explicite).strip():
        profil_effectif = str(profile_id_explicite).strip()
    else:
        profil_effectif = validation.extraire_profil_du_texte(text_result.get("text") or "")

    case_result = {
        "case_id": case_id,
        "image_name": str(image_name),
        "profile_id": profil_effectif,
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

    resultat["case_id"] = resultat.get("case_id") or case_id
    resultat["image_name"] = resultat.get("image_name") or str(image_name)
    for cle in ("issues", "rule_traces", "warnings"):
        if resultat.get(cle) is None:
            resultat[cle] = []
    if resultat.get("normalized_fields") is None:
        resultat["normalized_fields"] = normalized_fields
    if resultat.get("status") is None:
        resultat["status"] = NON_EVALUABLE
    return resultat


def build_summary(results: list[dict]) -> dict:
    """Construit la synthèse globale (comptes par statut et par type de problème).

    Aucune comparaison à des statuts attendus n'est effectuée : il n'y a plus de
    tests virtuels de référence.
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
    }


def _signaler_doublons(items_preparés: list[dict], results: list[dict]) -> None:
    """Ajoute un avertissement de doublon SHA-256 sans modifier les statuts."""
    par_empreinte: dict[str, list[tuple[str, str]]] = {}
    for item, res in zip(items_preparés, results):
        chemin = item.get("image_path") or ""
        if chemin and os.path.isfile(chemin):
            try:
                empreinte = documents.compute_file_hash(chemin)
            except OSError:
                continue
            par_empreinte.setdefault(empreinte, []).append(
                (res.get("case_id", ""), item.get("image_name") or "")
            )

    for groupe in par_empreinte.values():
        if len(groupe) < 2:
            continue
        for cid, _ in groupe:
            autres = [nom for autre_cid, nom in groupe if autre_cid != cid]
            for res in results:
                if res.get("case_id") == cid:
                    res.setdefault("warnings", []).append(
                        "Image identique (même empreinte SHA-256) à d'autres images du lot : "
                        + ", ".join(sorted(set(autres)))
                        + "."
                    )


def analyze_images(
    items: list,
    config: dict,
    profile_id: str | None = None,
    ocr_provider: str | None = None,
    api_key: str | None = None,
) -> dict:
    """Analyse une liste d'images uploadées (chemins ou descripteurs dict).

    Args:
        items: Liste de chemins d'images (``str``) ou de dictionnaires
            ``{"image_path": ..., "image_name": ..., "profile_id"?: ...,
            "ocr_provider"?: ...}``.
        config: Configuration du projet (dictionnaire ``config.json``).
        profile_id: Profil facultatif appliqué aux images qui n'en précisent pas
            (ex. ``"bilan_sanguin"``). Si ``None``, auto-détection éventuelle
            via une ligne « Profil : ... » dans l'image.
        ocr_provider: Moteur OCR forcé pour ce lot (sinon ``config["ocr"]["provider"]``).
        api_key: Clé API optionnelle utilisée uniquement en mémoire pour ce lot.

    Returns:
        ``{"disclaimer": DISCLAIMER, "results": [...], "summary": {...}}``.

    Edge cases:
        Une liste vide renvoie des résultats vides et une synthèse à zéro. Toute
        exception sur une image est isolée dans son résultat (statut ``REJETE``)
        et n'interrompt pas les images suivantes.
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

    items_preparés = _preparer_items(items, profile_id, ocr_provider, api_key)
    resultats: list[dict] = []

    for item in items_preparés:
        try:
            resultat = process_case(item, config, label_index, rules)
        except Exception as exc:
            raison = f"Échec du traitement de l'image : {type(exc).__name__} : {exc}"
            resultat = {
                "case_id": item["case_id"],
                "image_name": item["image_name"],
                "profile_id": item.get("profile_id"),
                "text_result": {
                    "text": "",
                    "success": False,
                    "source": "unknown",
                    "provider": item.get("ocr_provider") or "",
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

    try:
        _signaler_doublons(items_preparés, resultats)
    except Exception:
        pass

    return {
        "disclaimer": DISCLAIMER,
        "results": resultats,
        "summary": build_summary(resultats),
    }


def save_results(analysis: dict, config: dict) -> dict:
    """Écrit les rapports, le PDF LaTeX, les exports CSV/JSON et les graphiques.

    Génère automatiquement ``rapport.pdf`` à partir de ``doc.tex`` (sauf si
    ``pdf.enabled`` vaut ``false``). Une panne LaTeX n'empêche jamais l'écriture
    des autres formats (TXT, CSV, JSON, PNG, brouillon d'e-mail).

    Args:
        analysis: Dictionnaire renvoyé par :func:`analyze_images` (ou contenant
            au moins ``results`` et ``summary``).
        config: Configuration du projet (clés ``paths.outputs_dir`` et ``pdf``).

    Returns:
        Un dictionnaire ``{"outputs_dir": str, "files": list[str]}`` listant les
        fichiers écrits. Tous les rapports contiennent ``DISCLAIMER``.
    """
    analysis = analysis or {}
    results = analysis.get("results") or []
    summary = analysis.get("summary") or build_summary(results)

    if (config.get("paths") or {}).get("outputs_dir"):
        outputs_dir = resolve_path(config, "outputs_dir")
    else:
        from common import PROJECT_DIR

        outputs_dir = os.path.join(PROJECT_DIR, "outputs")
    os.makedirs(outputs_dir, exist_ok=True)
    fichiers: list[str] = []

    global_report_path = os.path.join(outputs_dir, "rapport_global.txt")
    with open(global_report_path, "w", encoding="utf-8") as fichier:
        fichier.write(reporting.build_summary_report(summary))
    fichiers.append(global_report_path)

    rapports_dir = os.path.join(outputs_dir, "rapports")
    os.makedirs(rapports_dir, exist_ok=True)
    tous_les_problemes = []
    for res in results:
        cid = _nettoyer_case_id(res.get("case_id") or "image")
        chemin_rapport = os.path.join(rapports_dir, f"{cid}.txt")
        with open(chemin_rapport, "w", encoding="utf-8") as fichier:
            fichier.write(reporting.build_case_report(res))
        fichiers.append(chemin_rapport)
        tous_les_problemes.extend(res.get("issues") or [])

    csv_path = os.path.join(outputs_dir, "resultats.csv")
    reporting.export_results_csv(reporting.build_results_csv_rows(results), csv_path)
    fichiers.append(csv_path)

    json_path = os.path.join(outputs_dir, "resultats.json")
    reporting.export_results_json(
        {"disclaimer": DISCLAIMER, "results": results, "summary": summary},
        json_path,
    )
    fichiers.append(json_path)

    statuts_png = os.path.join(outputs_dir, "statuts.png")
    reporting.make_status_chart(results, statuts_png)
    fichiers.append(statuts_png)

    problemes_png = os.path.join(outputs_dir, "problemes.png")
    reporting.make_issue_chart(tous_les_problemes, problemes_png)
    fichiers.append(problemes_png)

    brouillon_path = os.path.join(outputs_dir, "brouillon_email.txt")
    draft = reporting.build_email_draft(summary, global_report_path)
    reporting.save_email_draft(draft, brouillon_path)
    fichiers.append(brouillon_path)

    if (config.get("pdf") or {}).get("enabled", True):
        pdf_path = os.path.join(outputs_dir, "rapport.pdf")
        try:
            pdf_info = pdf_report.generer_pdf_rapport(
                {"results": results, "summary": summary},
                pdf_path,
                config=config,
            )
            if pdf_info.get("success"):
                fichiers.append(pdf_path)
            else:
                detail = "; ".join(pdf_info.get("errors") or []) or "raison inconnue"
                print(f"Avertissement : rapport PDF non généré ({detail}). Les autres exports sont disponibles.")
        except Exception as exc:
            print(
                f"Avertissement : échec de la génération PDF ({type(exc).__name__} : {exc}). "
                "Les autres exports sont disponibles."
            )

    return {"outputs_dir": outputs_dir, "files": fichiers}
