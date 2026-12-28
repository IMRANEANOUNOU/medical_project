"""Génération des rapports, des exports et des graphiques.

Responsable : Développeur A (traitement des documents et restitution).

Aucune classe n'est utilisée : uniquement des fonctions et des dictionnaires.

Règle importante : ce module NE CALCULE JAMAIS le statut de vérification d'un
dossier. Il se contente d'afficher le statut déjà présent dans le résultat
renvoyé par le moteur de règles (``validation.py``).

Chaque rapport doit contenir l'avertissement obligatoire :
« simulation pédagogique, sans usage diagnostique ».
"""

from __future__ import annotations

import csv
import json
import os

from common import ALL_STATUSES, DISCLAIMER


def _assurer_dossier_parent(path: str) -> None:
    """Crée le dossier parent du fichier cible s'il n'existe pas encore."""
    parent = os.path.dirname(os.path.abspath(path))
    if parent:
        os.makedirs(parent, exist_ok=True)


def _fmt(valeur: object) -> str:
    """Formate une valeur pour l'affichage texte sans planter sur ``None``."""
    return "" if valeur is None else str(valeur)


def _lignes_synthese(summary: dict) -> list[str]:
    """Construit les lignes de synthèse (lit ``summary`` sans recalculer)."""
    summary = summary or {}
    total = summary.get("total", 0)
    by_status = summary.get("by_status") or {}
    issues_by_category = summary.get("issues_by_category") or {}
    comparisons = summary.get("comparisons") or []

    lignes = [f"Nombre total de dossiers traités : {total}", "", "Décompte par statut :"]
    if by_status:
        for statut, compte in by_status.items():
            lignes.append(f"  - {statut} : {compte}")
    else:
        lignes.append("  - Aucun décompte disponible.")

    lignes.append("")
    lignes.append("Problèmes par catégorie :")
    if issues_by_category:
        for categorie, compte in issues_by_category.items():
            lignes.append(f"  - {categorie} : {compte}")
    else:
        lignes.append("  - Aucun problème recensé.")

    lignes.append("")
    lignes.append("Comparaison avec les statuts attendus :")
    if comparisons:
        for comp in comparisons:
            comp = comp or {}
            accord = "OK" if comp.get("match") else "NON CONFORME"
            lignes.append(
                f"  - {comp.get('case_id', '')} : attendu={_fmt(comp.get('expected')) or '(vide)'}, "
                f"obtenu={_fmt(comp.get('actual'))}, {accord} — {_fmt(comp.get('explanation'))}"
            )
    else:
        lignes.append("  - Aucune comparaison disponible.")
    return lignes


def build_case_report(case_result: dict) -> str:
    """Construit le rapport texte d'un dossier.

    Args:
        case_result: Dictionnaire de résultat d'un dossier (voir
            ``pipeline.py``).

    Returns:
        Le texte du rapport, incluant les champs extraits, les valeurs
        d'origine et normalisées, les problèmes, les règles déclenchées et
        l'avertissement obligatoire. Le statut affiché est celui fourni par
        ``case_result["status"]``, jamais recalculé.

    Edge cases:
        Un dossier sans champ ni problème produit tout de même un rapport
        contenant l'avertissement et les mentions « Aucun... ».
    """
    case_result = case_result or {}
    text_result = case_result.get("text_result") or {}
    extracted = case_result.get("extracted_fields") or []
    normalized = case_result.get("normalized_fields") or []
    issues = case_result.get("issues") or []
    traces = case_result.get("rule_traces") or []

    lignes = [
        "=" * 72,
        f"RAPPORT DE VÉRIFICATION DU DOSSIER : {_fmt(case_result.get('case_id'))}",
        DISCLAIMER,
        "=" * 72,
        f"Statut de vérification (produit par le moteur de règles) : {_fmt(case_result.get('status'))}",
        f"Source du texte : {_fmt(text_result.get('source'))} (exploitable : {_fmt(text_result.get('success'))})",
        "",
        "Champs extraits (libellé, valeur et unité d'origine) :",
    ]

    if extracted:
        for champ in extracted:
            champ = champ or {}
            lignes.append(
                f"  - Libellé : {champ.get('label')} | field_id : {_fmt(champ.get('field_id')) or '(non reconnu)'}"
                f" | valeur d'origine : {_fmt(champ.get('value'))} | unité d'origine : {_fmt(champ.get('unit'))}"
                f" | reconnaissance : {_fmt(champ.get('status'))}"
            )
            if champ.get("source"):
                lignes.append(f"      ligne d'origine : {champ.get('source')}")
    else:
        lignes.append("  - Aucun champ extrait.")

    lignes.extend(["", "Champs normalisés (valeurs d'origine et normalisées) :"])
    if normalized:
        for champ in normalized:
            champ = champ or {}
            unite_orig = f" {champ.get('unit')}" if champ.get("unit") else ""
            unite_norm = f" {champ.get('normalized_unit')}" if champ.get("normalized_unit") else ""
            raison = f" | raison : {champ.get('reason')}" if champ.get("reason") else ""
            lignes.append(
                f"  - {champ.get('label')} : origine = {_fmt(champ.get('value'))}{unite_orig}"
                f" | normalisé = {_fmt(champ.get('normalized_value'))}{unite_norm}"
                f" | état normalisation : {_fmt(champ.get('status'))}{raison}"
            )
    else:
        lignes.append("  - Aucun champ normalisé.")

    lignes.extend(["", "Problèmes détectés :"])
    if issues:
        for pb in issues:
            pb = pb or {}
            lignes.append(
                f"  - [{_fmt(pb.get('code'))}] ({_fmt(pb.get('severity'))}) {_fmt(pb.get('message'))}"
                f" (field_id={_fmt(pb.get('field_id'))}, rule_id={_fmt(pb.get('rule_id'))})"
            )
    else:
        lignes.append("  - Aucun problème détecté.")

    lignes.extend(["", "Règles déclenchées :"])
    declenchees = [t for t in traces if (t or {}).get("triggered")]
    if declenchees:
        for trace in declenchees:
            lignes.append(f"  - {trace.get('rule_id')} : {_fmt(trace.get('explanation'))}")
    else:
        lignes.append("  - Aucune règle déclenchée.")
    lignes.append(f"  (Nombre total de règles évaluées : {len(traces)})")

    avertissements = list(case_result.get("warnings") or [])
    avertissements.extend(text_result.get("warnings") or [])
    erreurs = list(text_result.get("errors") or [])
    lignes.extend(["", "Avertissements et erreurs de traitement :"])
    if avertissements or erreurs:
        for msg in avertissements:
            lignes.append(f"  - Avertissement : {msg}")
        for msg in erreurs:
            lignes.append(f"  - Erreur : {msg}")
    else:
        lignes.append("  - Aucun avertissement ni erreur.")

    lignes.extend(["", DISCLAIMER, ""])
    return "\n".join(lignes)


def build_summary_report(summary: dict) -> str:
    """Construit le rapport texte global (synthèse de tous les dossiers).

    Args:
        summary: Dictionnaire de synthèse (voir ``pipeline.py``).

    Returns:
        Le texte du rapport global, incluant le décompte par statut et
        l'avertissement obligatoire.

    Edge cases:
        Une synthèse vide (ou sans dossier traité) produit un rapport indiquant
        qu'aucun dossier n'a été traité, avec l'avertissement obligatoire.
    """
    summary = summary or {}
    lignes = [
        "=" * 72,
        "SYNTHÈSE GLOBALE DE VÉRIFICATION DES DOSSIERS FICTIFS",
        DISCLAIMER,
        "=" * 72,
    ]
    if not summary or not summary.get("total"):
        lignes.append("Aucun dossier n'a été traité (synthèse vide ou total nul).")
        lignes.append("")

    lignes.extend(_lignes_synthese(summary))
    lignes.extend(["", DISCLAIMER, ""])
    return "\n".join(lignes)


def export_results_csv(rows: list[dict], path: str) -> str:
    """Exporte les résultats en fichier CSV.

    Args:
        rows: Liste de dictionnaires à exporter.
        path: Chemin du fichier CSV à écrire.

    Returns:
        Le chemin du fichier écrit.

    Raises:
        OSError: Si l'écriture échoue.

    Edge cases:
        Une liste vide écrit un fichier ne contenant que la ligne d'en-tête
        (aucune ligne de données), lisible sans erreur par ``csv.DictReader``.
        Les colonnes sont l'union des clés rencontrées dans ``rows``.
    """
    _assurer_dossier_parent(path)
    fieldnames: list[str] = []
    for row in rows or []:
        for cle in (row or {}).keys():
            if cle not in fieldnames:
                fieldnames.append(cle)

    with open(path, "w", encoding="utf-8", newline="") as fichier:
        if fieldnames:
            writer = csv.DictWriter(fichier, fieldnames=fieldnames, extrasaction="ignore")
            writer.writeheader()
            for row in rows:
                writer.writerow({k: ("" if v is None else v) for k, v in (row or {}).items()})
        else:
            writer = csv.DictWriter(fichier, fieldnames=["case_id"], extrasaction="ignore")
            writer.writeheader()
    return path


def export_results_json(data: dict, path: str) -> str:
    """Exporte les résultats en fichier JSON.

    Args:
        data: Données à exporter.

    Returns:
        Le chemin du fichier écrit.

    Raises:
        OSError: Si l'écriture échoue.

    Edge cases:
        Un dictionnaire vide écrit un fichier JSON valide (``{}``).
    """
    _assurer_dossier_parent(path)
    with open(path, "w", encoding="utf-8") as fichier:
        json.dump(data if data is not None else {}, fichier, ensure_ascii=False, indent=2)
        fichier.write("\n")
    return path


def _nouvelle_figure(titre: str, label_x: str, label_y: str):
    """Crée une figure matplotlib (backend non interactif Agg) avec titre/axes."""
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig, ax = plt.subplots(figsize=(9, 5.5))
    ax.set_title(titre)
    ax.set_xlabel(label_x)
    ax.set_ylabel(label_y)
    fig.text(0.5, 0.01, DISCLAIMER, ha="center", va="bottom", fontsize=8)
    return plt, fig, ax


def make_status_chart(results: list[dict], path: str) -> str:
    """Crée un graphique de répartition des dossiers par statut de vérification.

    Args:
        results: Liste des résultats de dossiers (on lit uniquement la clé
            ``status`` déjà calculée, jamais recalculée).

    Returns:
        Le chemin de l'image écrite.

    Raises:
        OSError: Si l'écriture de l'image échoue.

    Edge cases:
        Une liste vide produit un graphique vide portant le message
        « Aucune donnée à afficher ». Le graphique a un titre et des axes
        labellisés (unité : nombre de dossiers).
    """
    comptes: dict[str, int] = {}
    for res in results or []:
        statut = (res or {}).get("status") or "INCONNU"
        comptes[statut] = comptes.get(statut, 0) + 1

    statuts_ordonnes = [s for s in ALL_STATUSES if s in comptes]
    statuts_ordonnes += sorted(s for s in comptes if s not in ALL_STATUSES)

    plt, fig, ax = _nouvelle_figure(
        "Répartition des dossiers par statut de vérification",
        "Statut de vérification",
        "Nombre de dossiers",
    )
    try:
        if not comptes:
            ax.text(
                0.5, 0.5, "Aucune donnée à afficher",
                ha="center", va="center", transform=ax.transAxes, fontsize=13,
            )
            ax.set_xticks([])
            ax.set_yticks([])
        else:
            valeurs = [comptes[s] for s in statuts_ordonnes]
            positions = range(len(statuts_ordonnes))
            ax.bar(positions, valeurs, color="#4C72B0")
            ax.set_xticks(list(positions))
            ax.set_xticklabels(statuts_ordonnes, rotation=15, ha="right")
            ax.yaxis.get_major_locator().set_params(integer=True)
        fig.tight_layout(rect=[0, 0.05, 1, 1])
        _assurer_dossier_parent(path)
        fig.savefig(path)
    finally:
        plt.close(fig)
    return path


def make_issue_chart(issues: list[dict], path: str) -> str:
    """Crée un graphique de répartition des problèmes par catégorie.

    Args:
        issues: Liste des problèmes de validation (catégorie lue depuis ``code``
            ou ``category``).

    Returns:
        Le chemin de l'image écrite.

    Raises:
        OSError: Si l'écriture de l'image échoue.

    Edge cases:
        Une liste vide produit un graphique vide portant le message
        « Aucune donnée à afficher ». Le graphique a un titre et des axes
        labellisés (unité : nombre de problèmes).
    """
    comptes: dict[str, int] = {}
    for issue in issues or []:
        issue = issue or {}
        categorie = issue.get("code") or issue.get("category") or "INCONNU"
        comptes[categorie] = comptes.get(categorie, 0) + 1

    categories = sorted(comptes)

    plt, fig, ax = _nouvelle_figure(
        "Répartition des problèmes par catégorie",
        "Catégorie de problème",
        "Nombre de problèmes",
    )
    try:
        if not comptes:
            ax.text(
                0.5, 0.5, "Aucune donnée à afficher",
                ha="center", va="center", transform=ax.transAxes, fontsize=13,
            )
            ax.set_xticks([])
            ax.set_yticks([])
        else:
            valeurs = [comptes[c] for c in categories]
            positions = range(len(categories))
            ax.bar(positions, valeurs, color="#DD8452")
            ax.set_xticks(list(positions))
            ax.set_xticklabels(categories, rotation=15, ha="right")
            ax.yaxis.get_major_locator().set_params(integer=True)
        fig.tight_layout(rect=[0, 0.05, 1, 1])
        _assurer_dossier_parent(path)
        fig.savefig(path)
    finally:
        plt.close(fig)
    return path


def build_email_draft(summary: dict, report_path: str) -> dict:
    """Prépare un brouillon d'e-mail prêt à envoyer (sans envoi réel).

    Args:
        summary: Dictionnaire de synthèse (voir ``pipeline.py``).
        report_path: Emplacement du rapport à mentionner dans le message.

    Returns:
        Un dictionnaire ``{"subject": str, "body": str}``. Le corps contient la
        synthèse, l'emplacement du rapport et l'avertissement obligatoire.

    Edge cases:
        Une synthèse vide produit tout de même un brouillon valide. Aucun envoi
        SMTP n'est effectué.
    """
    summary = summary or {}
    subject = "Brouillon — Synthèse de vérification des données fictives (simulation pédagogique)"

    corps_lignes = [
        "Bonjour,",
        "",
        "Veuillez trouver ci-dessous la synthèse de la vérification des données fictives.",
        DISCLAIMER,
        "",
    ]
    if not summary or not summary.get("total"):
        corps_lignes.append("Aucun dossier n'a été traité.")
        corps_lignes.append("")
    corps_lignes.extend(_lignes_synthese(summary))
    corps_lignes.extend(
        [
            "",
            f"Le rapport complet est disponible à l'emplacement suivant : {report_path}",
            "",
            "Brouillon généré automatiquement — aucun e-mail n'a été envoyé.",
            DISCLAIMER,
        ]
    )
    return {"subject": subject, "body": "\n".join(corps_lignes)}


def save_email_draft(draft: dict, path: str) -> str:
    """Écrit un brouillon d'e-mail dans un fichier texte.

    Args:
        draft: Dictionnaire renvoyé par :func:`build_email_draft`.
        path: Chemin du fichier ``.txt`` à écrire.

    Returns:
        Le chemin du fichier écrit.

    Raises:
        OSError: Si l'écriture échoue.

    Edge cases:
        Écrire un fichier déjà existant remplace son contenu.
    """
    draft = draft or {}
    _assurer_dossier_parent(path)
    contenu = f"Sujet : {draft.get('subject', '')}\n\n{draft.get('body', '')}\n"
    with open(path, "w", encoding="utf-8") as fichier:
        fichier.write(contenu)
    return path
