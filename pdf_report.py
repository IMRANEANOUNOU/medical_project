"""Génération du rapport PDF en LaTeX à partir des résultats OCR.

Aucune classe n'est utilisée : uniquement des fonctions et des dictionnaires.

Le gabarit visuel est le fichier ``doc.tex`` situé à la racine du projet : sa mise
en page (A4, marges, polices, sections 1 à 4, avertissement et pied de page sur
UNE page) est conservée. ``pdf_report.py`` remplace uniquement les jetons
``{{...}}`` par les données réellement issues de l'analyse OCR :

- identifiant, date, moteur OCR, nombre de documents ;
- résumé chiffré par statut technique ;
- tableau de détail (fichier, champs extraits, problèmes détectés, statut
  technique lu tel quel — jamais recalculé ici) ;
- court extrait du texte OCR ;
- conclusion technique factuelle (sans aucune interprétation médicale).

Le PDF est compilé localement (``pdflatex`` s'il est installé, sinon le moteur
autonome ``tectonic`` installé dans ``.local/tectonic``). La phrase
« Simulation pédagogique, sans usage diagnostique » figure dans le rapport.

« simulation pédagogique, sans usage diagnostique ».
"""

from __future__ import annotations

import datetime
import os
import re
import shutil
import subprocess
import tempfile
import unicodedata
import zlib
from typing import Any

from common import DISCLAIMER, PROJECT_DIR

DISCLAIMER_PDF = "Simulation pédagogique, sans usage diagnostique"

_LIBELLÉS_MOTEURS = {
    "tesseract": "Tesseract (local)",
    "rapidocr": "RapidOCR (local)",
    "ocr_space": "OCR.Space (API cloud)",
    "mistral": "Mistral OCR (API cloud)",
    "google_vision": "Google Cloud Vision (API cloud)",
}

# Gabarit de secours utilisé UNIQUEMENT si le fichier doc.tex a été supprimé.
_TEMPLATE_SECOURS = r"""\documentclass[10pt,a4paper]{article}
\usepackage[utf8]{inputenc}
\usepackage[T1]{fontenc}
\usepackage[french]{babel}
\usepackage[margin=1.6cm]{geometry}
\usepackage{tabularx,booktabs,array}
\pagestyle{empty}
\setlength{\parindent}{0pt}
\setlength{\parskip}{6pt}
\renewcommand{\arraystretch}{1.4}
\begin{document}
\begin{center}
{\Large\bfseries RAPPORT DE CONTRÔLE OCR}

{\small Analyse technique de documents -- Extraction OCR et règles de cohérence}
\end{center}
\begin{tabularx}{\linewidth}{@{}X X@{}}
\textbf{Rapport ID :} {{REPORT_ID}} & \textbf{Date :} {{DATE}} \\
\textbf{Moteur OCR :} {{MOTEUR_OCR}} & \textbf{Documents :} {{NB_DOCUMENTS_TXT}} \\
\end{tabularx}

\textbf{1. RÉSUMÉ DU TRAITEMENT}

\begin{tabularx}{\linewidth}{@{}X c@{}}
\toprule
\textbf{Indicateur} & \textbf{Résultat} \\
\midrule
Documents traités & {{NB_DOCUMENTS}} \\
Cohérents selon les règles & {{NB_COHERENTS}} \\
Documents à vérifier & {{NB_A_VERIFIER}} \\
Non évaluables / rejetés & {{NB_NON_EVALUABLES}} \\
\bottomrule
\end{tabularx}

\textbf{2. DÉTAIL DES DOCUMENTS}

\small
\begin{tabularx}{\linewidth}{@{}>{\raggedright\arraybackslash}p{2.3cm} >{\raggedright\arraybackslash}X >{\raggedright\arraybackslash}X >{\raggedright\arraybackslash}p{2.2cm}@{}}
\toprule
\textbf{Fichier} & \textbf{Champs extraits} & \textbf{Contrôle technique} & \textbf{Statut} \\
\midrule
{{ROWS_DOCUMENTS}}
\bottomrule
\end{tabularx}
\normalsize

\textbf{3. EXTRAIT DU TEXTE OCR}
\begin{quote}
\small
{{OCR_EXCERPT}}
\end{quote}

\textbf{4. CONCLUSION TECHNIQUE}

{{CONCLUSIONS}}

\hrule
\textbf{AVERTISSEMENT}

\small
Simulation pédagogique, sans usage diagnostique.

Ce rapport vérifie uniquement la cohérence technique des données extraites par OCR. Il ne fournit aucun diagnostic, avis médical ou interprétation de santé.

\vfill
\begin{center}
{\footnotesize Généré automatiquement par l'application de contrôle OCR}
\end{center}
\end{document}
"""


# ---------------------------------------------------------------------------
# Échappement et formatage LaTeX
# ---------------------------------------------------------------------------

_TABLE_ECHAPPEMENT = {
    "\\": r"\textbackslash{}",
    "{": r"\{",
    "}": r"\}",
    "$": r"\$",
    "&": r"\&",
    "#": r"\#",
    "%": r"\%",
    "_": r"\_",
    "~": r"\textasciitilde{}",
    "^": r"\textasciicircum{}",
    # Sous babel-french, l'apostrophe droite « ' » est un caractère actif
    # (shorthand) qui peut avaler la lettre accentuée suivante : on la neutralise.
    "'": r"\textquotesingle{}",
}

# Correspondance explicite pour les symboles Unicode non décomposables en
# « lettre ASCII + accent ». Sous Tectonic (XeTeX) + fontenc T1, beaucoup de ces
# caractères bruts disparaissent du PDF ; sous pdflatex, certains font échouer la
# compilation. Les commandes LaTeX ci-dessous fonctionnent avec les deux moteurs.
_TABLE_UNICODE_LATEX = {
    "«": r"\og{}",
    "»": r"\fg{}",
    "“": r"\og{}",
    "”": r"\fg{}",
    "„": r"\og{}",
    "’": r"\textquoteright{}",
    "‘": r"\textquoteleft{}",
    "‚": r"\textquoteright{}",
    "–": "--",
    "—": "---",
    "‑": "-",
    "…": r"\dots{}",
    "œ": r"\oe{}",
    "Œ": r"\OE{}",
    "æ": r"\ae{}",
    "Æ": r"\AE{}",
    "ø": r"\o{}",
    "Ø": r"\O{}",
    "ł": r"\l{}",
    "Ł": r"\L{}",
    "ß": r"\ss{}",
    "ẞ": r"\SS{}",
    "đ": r"\dj{}",
    "Đ": r"\DJ{}",
    "€": r"\texteuro{}",
    "£": r"\pounds{}",
    "¥": r"\textyen{}",
    "°": r"\textdegree{}",
    "µ": r"\textmu{}",
    "μ": r"\textmu{}",
    "≥": r"$\geq$",
    "≤": r"$\leq$",
    "≠": r"$\neq$",
    "≈": r"$\approx$",
    "±": r"$\pm$",
    "×": r"$\times$",
    "÷": r"$\div$",
    "∞": r"$\infty$",
    "α": r"$\alpha$",
    "β": r"$\beta$",
    "γ": r"$\gamma$",
    "δ": r"$\delta$",
    "λ": r"$\lambda$",
    "Δ": r"$\Delta$",
    "²": r"\textsuperscript{2}",
    "³": r"\textsuperscript{3}",
    "¹": r"\textsuperscript{1}",
    "½": r"\textonehalf{}",
    "¼": r"\textonequarter{}",
    "¾": r"\textthreequarters{}",
    "•": r"\textbullet{}",
    "·": r"\textperiodcentered{}",
    "‰": r"\textperthousand{}",
    "™": r"\texttrademark{}",
    "©": r"\copyright{}",
    "®": r"\textregistered{}",
    " ": " ",
    " ": " ",
    " ": " ",
    "​": "",
}

_TABLE_ACCENTS_NFD = {
    "\u0300": "`",    # accent grave
    "\u0301": "'",    # accent aigu
    "\u0302": "^",    # accent circonflexe
    "\u0303": "~",    # tilde
    "\u0308": '"',    # tréma
    "\u0304": "=",    # macron
    "\u0306": "u",    # brève
    "\u0307": ".",    # point au-dessus
    "\u030a": "r",    # rond en chef (ring)
    "\u030c": "v",    # caron (háček)
    "\u0327": "c",    # cédille
    "\u0328": "k",    # ogonek
    "\u030b": "H",    # double accent aigu (hongrois)
}


def _unicode_vers_latex(ch: str) -> str:
    """Convertit un caractère non-ASCII en commandes LaTeX pures et sûres."""
    if ch in _TABLE_UNICODE_LATEX:
        return _TABLE_UNICODE_LATEX[ch]
    decomp = unicodedata.normalize("NFD", ch)
    base = decomp[0]
    marques = decomp[1:]
    if ord(base) < 128 and base.isalnum() and marques and all(m in _TABLE_ACCENTS_NFD for m in marques):
        res = _TABLE_ECHAPPEMENT.get(base, base)
        for m in marques:
            res = "\\" + _TABLE_ACCENTS_NFD[m] + "{" + res + "}"
        return res
    # Caractère exotique non représentable en LaTeX standard (CJK, emoji, ...) :
    # on évite à la fois le glyphe invisible (Tectonic) et l'erreur fatale (pdflatex).
    return "?"


def echapper_latex(texte: Any) -> str:
    """Échappe les caractères spéciaux LaTeX et convertit tout caractère non-ASCII.

    Garantit qu'aucun caractère spécial LaTeX n'est interprété (``&``, ``%``,
    ``\\end{document}``…) et qu'aucun accent/symbole (``œ``, ``€``, ``µ``, ``≥``…)
    n'est perdu ou ne provoque une erreur de compilation LaTeX.
    """
    if texte is None:
        return ""
    s = str(texte).replace("\r", " ").replace("\n", " ").replace("\t", " ")
    s = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", "", s)
    morceaux: list[str] = []
    for ch in s:
        if ord(ch) < 128:
            morceaux.append(_TABLE_ECHAPPEMENT.get(ch, ch))
        else:
            morceaux.append(_unicode_vers_latex(ch))
    return "".join(morceaux)


def _tronquer(texte: str, max_chars: int) -> str:
    """Coupe proprement une chaîne à une longueur maximale (points ASCII sûrs)."""
    t = " ".join(str(texte or "").split())
    if max_chars > 0 and len(t) > max_chars:
        return t[: max(1, max_chars - 3)].rstrip(" .") + "..."
    return t


def _tronquer_fin(texte: str, max_chars: int) -> str:
    """Raccourcit un nom de fichier en gardant la fin (extension et numéro)."""
    t = " ".join(str(texte or "").split())
    if max_chars <= 0 or len(t) <= max_chars:
        return t
    if max_chars < 10:
        return _tronquer(t, max_chars)
    garder_fin = max(6, max_chars // 2)
    garder_debut = max(2, max_chars - garder_fin - 3)
    return t[:garder_debut].rstrip(" .") + "..." + t[-garder_fin:].lstrip()


def _nettoyer_message_erreur(message: str) -> str:
    """Retire les chemins temporaires techniques d'un message pour l'affichage PDF."""
    msg = str(message or "")

    def _remplacer_chemin(m: re.Match) -> str:
        chemin = m.group(1).strip("'\"")
        return "'" + os.path.basename(chemin) + "'"

    msg = re.sub(r"['\"](/[^\s'\"]+/[^/\s'\"]+)['\"]", _remplacer_chemin, msg)
    msg = re.sub(r"ocr_uploads_[A-Za-z0-9_]+/", "", msg)
    msg = msg.replace("« simulation pédagogique, sans usage diagnostique »", "").strip()
    return " ".join(msg.split())


def _presets_densite() -> list[dict]:
    """Niveaux de densité de contenu (du plus riche au plus compact) pour tenir en 1 page.

    Ne change JAMAIS la mise en page de ``doc.tex`` (marges, polices, couleurs,
    sections, espacements) : ajuste uniquement le nombre de champs/problèmes
    détaillés par cellule et la longueur d'affichage avant compilation.
    """
    return [
        {
            "max_champs": 4,
            "max_issues": 2,
            "max_chars_champ": 38,
            "max_chars_issue": 54,
            "max_chars_nom": 20,
            "max_lignes_ocr": 4,
            "max_chars_ligne_ocr": 85,
        },
        {
            "max_champs": 3,
            "max_issues": 2,
            "max_chars_champ": 35,
            "max_chars_issue": 46,
            "max_chars_nom": 17,
            "max_lignes_ocr": 3,
            "max_chars_ligne_ocr": 78,
        },
        {
            "max_champs": 2,
            "max_issues": 1,
            "max_chars_champ": 33,
            "max_chars_issue": 42,
            "max_chars_nom": 15,
            "max_lignes_ocr": 2,
            "max_chars_ligne_ocr": 68,
        },
        {
            "max_champs": 1,
            "max_issues": 1,
            "max_chars_champ": 30,
            "max_chars_issue": 36,
            "max_chars_nom": 13,
            "max_lignes_ocr": 2,
            "max_chars_ligne_ocr": 58,
        },
    ]


# ---------------------------------------------------------------------------
# Construction des sections du gabarit
# ---------------------------------------------------------------------------

def _formater_ligne_champ(champ: dict, max_c: int) -> str:
    """Formate ``libellé : valeur unité`` sur une ligne sans jamais couper la valeur."""
    label = " ".join(str(champ.get("label") or "").split())
    valeur = champ.get("value")
    valeur_txt = " ".join(str(valeur).split()) if valeur is not None and str(valeur).strip() else ""
    unite = " ".join(str(champ.get("unit") or "").split())
    if len(unite) > 14:
        unite = _tronquer(unite, 14)
    droite = " ".join(x for x in (valeur_txt, unite) if x)

    if label and droite:
        dispo_label = max(4, max_c - len(droite) - 3)
        lbl = label if len(label) <= dispo_label else _tronquer(label, dispo_label)
        return f"{lbl} : {droite}"
    if droite:
        return droite
    return _tronquer(label, max_c)


def _cellule_champs(doc_res: dict, budget: dict) -> str:
    """Formate les champs extraits (libellé : valeur unité) pour une cellule LaTeX.

    Les valeurs (et unités raisonnables) ne sont jamais coupées en deux : seul le
    libellé est abrégé si nécessaire pour tenir sur une page.
    """
    champs = [c for c in (doc_res.get("extracted_fields") or []) if isinstance(c, dict)]
    max_champs = budget["max_champs"]
    max_c = budget.get("max_chars_champ", 36)
    reste = max(0, len(champs) - max_champs)
    suffixe_reste = f" (+{reste})" if reste > 0 else ""

    brutes = []
    for idx, c in enumerate(champs[:max_champs]):
        # Réserve la place de « (+N) » sur la dernière ligne affichée.
        reserve = len(suffixe_reste) if (idx == min(len(champs), max_champs) - 1 and suffixe_reste) else 0
        ligne = _formater_ligne_champ(c, max(12, max_c - reserve))
        if ligne:
            brutes.append(ligne + (suffixe_reste if reserve else ""))

    if not brutes:
        tr = doc_res.get("text_result") or {}
        brut = (tr.get("text") or "").strip()
        if brut:
            premiere = _tronquer(brut.splitlines()[0].strip(), max_c)
            brutes.append(premiere or "Texte OCR non structuré")
        else:
            brutes.append("Aucun champ extrait.")

    return "\\\\\n".join(echapper_latex(l) for l in brutes)


def _cellule_controle(doc_res: dict, budget: dict) -> str:
    """Affiche les problèmes détectés (issues) ou le résultat du contrôle technique."""
    max_msg = budget.get("max_chars_issue", 34)
    issues = [i for i in (doc_res.get("issues") or []) if isinstance(i, dict)]
    if issues:
        reste = max(0, len(issues) - budget["max_issues"])
        suffixe_reste = f" (+{reste})" if reste > 0 else ""
        brutes = []
        for idx, iss in enumerate(issues[: budget["max_issues"]]):
            msg = iss.get("message") or iss.get("code") or "Problème détecté."
            msg_nettoye = str(msg).replace("« simulation pédagogique, sans usage diagnostique »", "").strip()
            reserve = len(suffixe_reste) if (idx == min(len(issues), budget["max_issues"]) - 1 and suffixe_reste) else 0
            ligne = _tronquer(msg_nettoye, max(10, max_msg - reserve))
            brutes.append(ligne + (suffixe_reste if reserve else ""))
        return "\\\\\n".join(echapper_latex(m) for m in brutes)

    statut = doc_res.get("status") or ""
    tr = doc_res.get("text_result") or {}
    erreurs = tr.get("errors") or []

    if statut == "COHERENT_SELON_REGLES":
        return echapper_latex(_tronquer("Champs et unités conformes aux règles.", max_msg))
    if statut == "REJETE":
        detail = _nettoyer_message_erreur(erreurs[0]) if erreurs else "Image illisible ou corrompue."
        return echapper_latex(_tronquer(detail, max_msg))
    if statut == "NON_EVALUABLE":
        if erreurs:
            return echapper_latex(_tronquer(_nettoyer_message_erreur(erreurs[0]), max_msg))
        return echapper_latex(_tronquer("Texte OCR insuffisant.", max_msg))
    return echapper_latex(_tronquer("Aucune anomalie de règle.", max_msg))


def _cellule_statut(doc_res: dict) -> str:
    """Affiche le statut technique EXACT (lu dans ``doc_res['status']``).

    Police ``\\footnotesize`` pour tenir dans la colonne Statut du gabarit (2,2 cm)
    avec au plus 2 lignes (coupure explicite après le ``_`` le plus central).
    """
    statut = str(doc_res.get("status") or "").strip() or "NON_RENSEIGNE"
    if len(statut) > 13 and "_" in statut:
        positions = [m.start() for m in re.finditer("_", statut)]
        milieu = len(statut) / 2
        coupure = min(positions, key=lambda p: abs(p - milieu))
        gauche = echapper_latex(statut[: coupure + 1])
        droite = echapper_latex(statut[coupure + 1 :])
        # Important : « \\ » doit rester HORS des accolades (sinon tabularx échoue).
        return (
            r"\footnotesize\textbf{" + gauche + "}" + "\\\\\n"
            + r"\footnotesize\textbf{" + droite + "}"
        )
    return r"\footnotesize\textbf{" + echapper_latex(statut) + "}"


def _lignes_tableau_documents(results: list[dict], budget: dict) -> tuple[str, int]:
    """Construit le corps LaTeX du tableau de la section 2 (sans ``\\bottomrule``).

    Affiche ``budget['max_rows']`` documents individuellement. S'il reste des
    documents non listés, ajoute UNE ligne de synthèse compacte (une ligne par
    cellule) renvoyant vers les exports CSV / JSON qui contiennent tout le détail.
    """
    max_rows = max(0, int(budget.get("max_rows", 10)))
    lignes_tex: list[str] = []

    for doc_res in results[:max_rows]:
        nom = str(doc_res.get("image_name") or doc_res.get("case_id") or "document")
        nom_affiche = _tronquer_fin(nom, budget.get("max_chars_nom", 20))
        fichier_ech = echapper_latex(nom_affiche)
        # Points de coupure sûrs après « _ » et « . » pour les noms de fichiers.
        fichier_tex = fichier_ech.replace(r"\_", r"\_\allowbreak ").replace(".", r".\allowbreak ")
        champs_tex = _cellule_champs(doc_res, budget)
        controle_tex = _cellule_controle(doc_res, budget)
        statut_tex = _cellule_statut(doc_res)

        ligne = (
            fichier_tex
            + " &\n"
            + champs_tex
            + " &\n"
            + controle_tex
            + " &\n"
            + statut_tex
            + r" \\"
        )
        lignes_tex.append(ligne)

    non_affiches = max(0, len(results) - len(lignes_tex))
    if non_affiches > 0:
        ligne_synthese = (
            echapper_latex(_tronquer(f"+ {non_affiches} autre(s)", 16))
            + " &\n"
            + echapper_latex("Détail complet dans les CSV / JSON.")
            + " &\n"
            + echapper_latex("Statuts complets dans les exports.")
            + " &\n"
            + r"\footnotesize\textbf{--}"
            + r" \\"
        )
        lignes_tex.append(ligne_synthese)

    if not lignes_tex:
        lignes_tex.append(
            echapper_latex("-")
            + " & "
            + echapper_latex("Aucun document.")
            + " & "
            + echapper_latex("Aucune analyse effectuée.")
            + " & "
            + r"\textbf{-}"
            + r" \\"
        )
    # Séparateur entre chaque ligne de document (le \bottomrule final reste dans doc.tex).
    return "\n\\midrule\n\n".join(lignes_tex), non_affiches


def _extrait_texte_ocr(results: list[dict], budget: dict) -> str:
    """Choisit un court extrait réel du texte OCR pour la section 3."""
    lignes: list[str] = []
    for doc_res in results:
        tr = doc_res.get("text_result") or {}
        texte = (tr.get("text") or "").strip()
        if not texte:
            continue
        non_vides = [l.strip() for l in texte.splitlines() if l.strip()]
        for l in non_vides:
            if len(lignes) >= budget["max_lignes_ocr"]:
                break
            lignes.append(echapper_latex(_tronquer(l, budget["max_chars_ligne_ocr"])))
        break

    if not lignes:
        return echapper_latex("Aucun texte OCR exploitable n'a été extrait.")
    return "\\\\\n".join(lignes)


def _conclusions_techniques(results: list[dict], summary: dict, non_affiches: int, budget: dict) -> str:
    """Rédige des phrases de synthèse purement techniques (jamais médicales)."""
    by_status = summary.get("by_status") if isinstance(summary, dict) else None
    if isinstance(by_status, dict) and by_status:
        nb_coh = int(by_status.get("COHERENT_SELON_REGLES", 0) or 0)
        nb_av = int(by_status.get("A_VERIFIER", 0) or 0)
        nb_ne = int(by_status.get("NON_EVALUABLE", 0) or 0) + int(by_status.get("REJETE", 0) or 0)
    else:
        statuts = [str(r.get("status") or "") for r in results]
        nb_coh = statuts.count("COHERENT_SELON_REGLES")
        nb_av = statuts.count("A_VERIFIER")
        nb_ne = sum(1 for s in statuts if s in ("NON_EVALUABLE", "REJETE"))

    phrases: list[str] = []
    if not results:
        phrases.append("Aucun document n'a été analysé.")
    else:
        phrases.append(
            f"{nb_coh}/{len(results)} document(s) respectent les règles configurées"
            + (f", {nb_av} à vérifier" if nb_av else "")
            + (f", {nb_ne} non évaluable(s) ou rejeté(s)" if nb_ne else "")
            + "."
        )

    if nb_av:
        categories: dict[str, int] = {}
        for r in results:
            for iss in r.get("issues") or []:
                code = str((iss or {}).get("code") or "")
                categories[code] = categories.get(code, 0) + 1
        noms_cat = {
            "MISSING_REQUIRED_FIELD": "champ(s) manquant(s)",
            "UNKNOWN_UNIT": "unité(s) inconnue(s)",
            "CONTRADICTORY_VALUES": "valeur(s) contradictoire(s)",
            "IMPOSSIBLE_VALUE": "valeur(s) impossible(s)",
        }
        details = [
            f"{categories[code]} {lib}"
            for code, lib in noms_cat.items()
            if categories.get(code)
        ]
        autres = sum(nb for code, nb in categories.items() if code not in noms_cat)
        if autres:
            details.append(f"{autres} autre(s) anomalie(s)")
        if details:
            phrases.append("Problèmes relevés : " + ", ".join(details) + ".")

    phrases.append("Aucune interprétation médicale n'est effectuée.")
    return echapper_latex(" ".join(phrases))



def _infos_entete(results: list[dict]) -> dict:
    """Prépare les informations de l'en-tête (ID, date, moteur OCR)."""
    maintenant = datetime.datetime.now()
    rapport_id = f"OCR-{maintenant.strftime('%Y%m%d-%H%M%S')}"
    date_txt = maintenant.strftime("%d/%m/%Y")

    moteurs_vus: list[str] = []
    for r in results:
        p = str(((r.get("text_result") or {}).get("provider")) or "").strip().lower()
        if not p:
            continue
        lib = _LIBELLÉS_MOTEURS.get(p, p)
        if lib not in moteurs_vus:
            moteurs_vus.append(lib)
    moteur_txt = ", ".join(moteurs_vus) if moteurs_vus else "OCR"
    moteur_txt = _tronquer(moteur_txt, 45)

    nb = len(results)
    mot_fichier = "fichier" if nb <= 1 else "fichiers"
    return {
        "report_id": rapport_id,
        "date": date_txt,
        "moteur": echapper_latex(moteur_txt),
        "nb_documents_txt": f"{nb} {mot_fichier}",
    }


# ---------------------------------------------------------------------------
# Lecture et remplissage du gabarit doc.tex
# ---------------------------------------------------------------------------

def resoudre_chemin_template(config: dict | None = None, template_path: str | None = None) -> str:
    """Renvoie le chemin absolu du fichier gabarit ``doc.tex``."""
    cfg = config or {}
    chemin = (
        template_path
        or (cfg.get("pdf") or {}).get("template")
        or "doc.tex"
    )
    if os.path.isabs(chemin):
        return chemin
    if os.path.isfile(chemin):
        return os.path.abspath(chemin)
    return os.path.join(PROJECT_DIR, chemin)


def construire_source_latex(
    analysis: dict,
    config: dict | None = None,
    template_path: str | None = None,
    budget: dict | None = None,
) -> tuple[str, list[str]]:
    """Remplit les jetons de ``doc.tex`` avec les résultats OCR.

    Ne modifie ni ne recalcule jamais ``status`` : lit les statuts produits par le
    pipeline et les statistiques de ``analysis['summary']``.

    Returns:
        ``(source_latex, avertissements)``.
    """
    warnings: list[str] = []
    cfg = config or {}
    chemin_tpl = resoudre_chemin_template(cfg, template_path)
    gabarit = _TEMPLATE_SECOURS
    if os.path.isfile(chemin_tpl):
        try:
            with open(chemin_tpl, "r", encoding="utf-8") as f:
                gabarit = f.read()
        except OSError as exc:
            warnings.append(f"Lecture de {chemin_tpl} impossible ({exc}) : gabarit de secours utilisé.")
    else:
        warnings.append(f"Fichier gabarit introuvable ({chemin_tpl}) : gabarit de secours utilisé.")

    analysis = analysis or {}
    results = [r for r in (analysis.get("results") or []) if isinstance(r, dict)]
    summary = analysis.get("summary") if isinstance(analysis.get("summary"), dict) else {}
    budget_eff = dict(_presets_densite()[0])
    budget_eff["max_rows"] = min(len(results), 10)
    if budget:
        budget_eff.update(budget)

    by_status = summary.get("by_status") if isinstance(summary.get("by_status"), dict) else {}
    nb_coh = int(by_status.get("COHERENT_SELON_REGLES", 0) or 0)
    nb_av = int(by_status.get("A_VERIFIER", 0) or 0)
    nb_ne = int(by_status.get("NON_EVALUABLE", 0) or 0) + int(by_status.get("REJETE", 0) or 0)
    if not by_status:
        statuts = [str(r.get("status") or "") for r in results]
        nb_coh = statuts.count("COHERENT_SELON_REGLES")
        nb_av = statuts.count("A_VERIFIER")
        nb_ne = sum(1 for s in statuts if s in ("NON_EVALUABLE", "REJETE"))

    infos = _infos_entete(results)
    rows_tex, non_affiches = _lignes_tableau_documents(results, budget_eff)

    remplacements = {
        "{{REPORT_ID}}": echapper_latex(infos["report_id"]),
        "{{DATE}}": infos["date"],
        "{{MOTEUR_OCR}}": infos["moteur"],
        "{{NB_DOCUMENTS_TXT}}": infos["nb_documents_txt"],
        "{{NB_DOCUMENTS}}": str(len(results)),
        "{{NB_COHERENTS}}": str(nb_coh),
        "{{NB_A_VERIFIER}}": str(nb_av),
        "{{NB_NON_EVALUABLES}}": str(nb_ne),
        "{{ROWS_DOCUMENTS}}": rows_tex,
        "{{OCR_EXCERPT}}": _extrait_texte_ocr(results, budget_eff),
        "{{CONCLUSIONS}}": _conclusions_techniques(results, summary, non_affiches, budget_eff),
    }
    # Remplacement en UNE seule passe : le texte OCR inséré ne peut pas déclencher
    # le remplacement d'un autre jeton (et inversement).
    gabarit = re.sub(
        r"\{\{[A-Z_]+\}\}",
        lambda m: remplacements.get(m.group(0), m.group(0)),
        gabarit,
    )

    # Filet de sécurité : la mention obligatoire doit figurer dans le PDF même si
    # l'utilisateur a supprimé le bloc d'avertissement du gabarit doc.tex.
    if "sans usage diagnostique" not in gabarit.lower():
        bloc_avis = (
            "\n\\vspace{6pt}\n\\hrule\n\\textbf{AVERTISSEMENT}\n\n"
            + echapper_latex(DISCLAIMER_PDF)
            + " -- "
            + echapper_latex(DISCLAIMER)
            + "\n\n"
        )
        if "\\end{document}" in gabarit:
            gabarit = gabarit.replace("\\end{document}", bloc_avis + "\\end{document}", 1)
        else:
            gabarit += bloc_avis
        warnings.append(
            "Le bloc d'avertissement était absent de doc.tex : la mention pédagogique a été ajoutée automatiquement."
        )

    return gabarit, warnings


# ---------------------------------------------------------------------------
# Compilation LaTeX locale (pdflatex ou tectonic)
# ---------------------------------------------------------------------------

def trouver_compilateur_latex(config: dict | None = None) -> dict | None:
    """Localise un moteur LaTeX disponible (``pdflatex`` système ou ``tectonic``).

    Priorité : ``config['pdf']['latex_engine']`` (ou env ``LATEX_ENGINE``) si défini,
    sinon ``pdflatex`` dans le ``PATH``, sinon ``.local/tectonic/tectonic``, sinon
    ``tectonic`` / ``xelatex`` / ``lualatex`` dans le ``PATH``.
    """
    cfg = config or {}
    pdf_cfg = cfg.get("pdf") or {}
    demande = (
        os.environ.get("LATEX_ENGINE")
        or pdf_cfg.get("latex_engine")
        or ""
    ).strip()

    def _resoudre(nom_ou_chemin: str) -> str | None:
        if not nom_ou_chemin:
            return None
        if os.path.isfile(nom_ou_chemin) and os.access(nom_ou_chemin, os.X_OK):
            return os.path.abspath(nom_ou_chemin)
        trouve = shutil.which(nom_ou_chemin)
        if trouve:
            return trouve
        local_cand = os.path.join(PROJECT_DIR, ".local", "tectonic", nom_ou_chemin)
        if os.path.isfile(local_cand) and os.access(local_cand, os.X_OK):
            return local_cand
        return None

    if demande:
        chemin = _resoudre(demande)
        if not chemin:
            return None
        nom = os.path.basename(chemin).lower()
        kind = "tectonic" if "tectonic" in nom else ("pdflatex" if "pdflatex" in nom else "latex")
        return {"cmd": chemin, "kind": kind}

    # 1) pdflatex système (installation classique TeX Live / MiKTeX)
    pdflatex_sys = shutil.which("pdflatex")
    if pdflatex_sys:
        return {"cmd": pdflatex_sys, "kind": "pdflatex"}

    # 2) tectonic local au projet (.local/tectonic/tectonic)
    tect_local = os.path.join(PROJECT_DIR, ".local", "tectonic", "tectonic")
    if os.path.isfile(tect_local) and os.access(tect_local, os.X_OK):
        return {"cmd": tect_local, "kind": "tectonic"}

    # 3) autres binaires dans le PATH
    for nom, kind in (("tectonic", "tectonic"), ("xelatex", "latex"), ("lualatex", "latex")):
        chemin = shutil.which(nom)
        if chemin:
            return {"cmd": chemin, "kind": kind}
    return None


def _compter_pages_pdf(chemin_pdf: str) -> int | None:
    """Compte le nombre de pages d'un PDF (via ``pdfinfo`` ou lecture directe)."""
    if not os.path.isfile(chemin_pdf):
        return None

    pdfinfo = shutil.which("pdfinfo")
    if pdfinfo:
        try:
            cp = subprocess.run(
                [pdfinfo, chemin_pdf],
                capture_output=True,
                text=True,
                timeout=15,
            )
            m = re.search(r"^Pages:\s*(\d+)", cp.stdout or "", re.MULTILINE)
            if m:
                return int(m.group(1))
        except Exception:
            pass

    try:
        brut = open(chemin_pdf, "rb").read()
        compte = len(re.findall(rb"/Type\s*/Page\b", brut))
        for flux in re.findall(rb"stream\r?\n(.*?)\r?\nendstream", brut, re.DOTALL):
            try:
                decomp = zlib.decompress(flux)
            except Exception:
                continue
            compte += len(re.findall(rb"/Type\s*/Page\b", decomp))
        if compte > 0:
            return compte
    except Exception:
        pass
    return None


def _extraire_surcharges_log(contenu_log: str) -> list[float]:
    """Extrait les largeurs de dépassement ``Overfull \\hbox`` en points."""
    valeurs = []
    for m in re.finditer(r"Overfull \\hbox \(([0-9.]+)pt\)", contenu_log or ""):
        try:
            valeurs.append(float(m.group(1)))
        except ValueError:
            pass
    return valeurs


def _compiler_une_fois(
    compilateur: dict, source_latex: str, timeout: int
) -> dict:
    """Compile un source LaTeX dans un dossier temporaire isolé.

    Renvoie un dictionnaire décrivant le résultat (``pdf_bytes``, ``pages``,
    ``max_overfull_pt``, ``log_tail``, ``errors``).
    """
    resultat = {
        "ok": False,
        "pdf_bytes": None,
        "pages": None,
        "max_overfull_pt": 0.0,
        "log_tail": "",
        "errors": [],
    }
    with tempfile.TemporaryDirectory(prefix="ocr_latex_") as dossier:
        chemin_tex = os.path.join(dossier, "rapport.tex")
        chemin_pdf = os.path.join(dossier, "rapport.pdf")
        chemin_log = os.path.join(dossier, "rapport.log")
        with open(chemin_tex, "w", encoding="utf-8") as f:
            f.write(source_latex)

        if compilateur["kind"] == "tectonic":
            cmd = [compilateur["cmd"], "--outdir", dossier, "--keep-logs", chemin_tex]
            passes = 1
        else:
            cmd = [
                compilateur["cmd"],
                "-interaction=nonstopmode",
                "-halt-on-error",
                f"-output-directory={dossier}",
                chemin_tex,
            ]
            passes = 2  # nécessaire pour stabiliser la largeur des colonnes tabularx

        try:
            for num_pass in range(passes):
                cp = subprocess.run(
                    cmd,
                    cwd=dossier,
                    capture_output=True,
                    text=True,
                    timeout=timeout,
                )
                if cp.returncode != 0 or not os.path.isfile(chemin_pdf):
                    log_txt = ""
                    if os.path.isfile(chemin_log):
                        try:
                            log_txt = open(chemin_log, "r", encoding="utf-8", errors="replace").read()
                        except OSError:
                            log_txt = ""
                    if not log_txt:
                        log_txt = (cp.stdout or "") + "\n" + (cp.stderr or "")
                    erreurs_tex = [
                        ligne.strip()
                        for ligne in log_txt.splitlines()
                        if ligne.startswith("!") or "Error" in ligne
                    ][:4]
                    detail = " | ".join(erreurs_tex) if erreurs_tex else (cp.stderr or cp.stdout or "")[-400:]
                    resultat["errors"].append(
                        f"Échec de compilation LaTeX ({os.path.basename(compilateur['cmd'])}) : {detail.strip()}"
                    )
                    resultat["log_tail"] = log_txt[-2500:]
                    return resultat

                if num_pass == 0 and passes > 1 and "Rerun" not in (cp.stdout or ""):
                    # Pas besoin d'une seconde passe si LaTeX ne le demande pas.
                    break

            log_txt = ""
            if os.path.isfile(chemin_log):
                try:
                    log_txt = open(chemin_log, "r", encoding="utf-8", errors="replace").read()
                except OSError:
                    log_txt = ""

            with open(chemin_pdf, "rb") as f:
                resultat["pdf_bytes"] = f.read()
            resultat["pages"] = _compter_pages_pdf(chemin_pdf)
            surcharges = _extraire_surcharges_log(log_txt)
            resultat["max_overfull_pt"] = max(surcharges) if surcharges else 0.0
            resultat["ok"] = True
        except subprocess.TimeoutExpired:
            resultat["errors"].append(
                f"La compilation LaTeX a dépassé le délai de {timeout} secondes "
                "(si c'est le premier lancement de Tectonic, un téléchargement de paquets est peut-être en cours ; réessayez)."
            )
        except Exception as exc:
            resultat["errors"].append(f"Erreur lors de l'appel au moteur LaTeX : {type(exc).__name__}: {exc}")

    return resultat


def generer_pdf_rapport(
    analysis: dict,
    chemin_pdf_sortie: str,
    config: dict | None = None,
    template_path: str | None = None,
) -> dict:
    """Génère automatiquement le rapport PDF LaTeX à partir des résultats OCR.

    Args:
        analysis: Dictionnaire contenant ``results`` et ``summary`` (renvoyé par
            ``pipeline.analyze_images``).
        chemin_pdf_sortie: Chemin du fichier ``.pdf`` à écrire.
        config: Configuration du projet (section optionnelle ``"pdf"``).
        template_path: Chemin du gabarit ``.tex`` (par défaut ``doc.tex``).

    Returns:
        Un dictionnaire ``{"success": bool, "pdf_path": str|None, "pages": int|None,
        "engine": str|None, "warnings": list[str], "errors": list[str]}``.
        Ne lève jamais d'exception : une panne LaTeX n'empêche pas la remise des
        autres formats (TXT, CSV, JSON, PNG).
    """
    cfg = config or {}
    sortie = {
        "success": False,
        "pdf_path": None,
        "pages": None,
        "engine": None,
        "warnings": [],
        "errors": [],
    }

    if (cfg.get("pdf") or {}).get("enabled", True) is False:
        sortie["errors"].append("La génération PDF est désactivée dans config.json (pdf.enabled = false).")
        return sortie

    timeout = float((cfg.get("pdf") or {}).get("timeout_seconds") or 180)
    compilateur = trouver_compilateur_latex(cfg)
    if not compilateur:
        sortie["errors"].append(
            "Aucun moteur LaTeX trouvé (ni pdflatex, ni tectonic). "
            "Sans sudo, installez Tectonic localement avec : bash scripts/install_latex_local.sh "
            "ou installez TeX Live (sudo apt install texlive-latex-base texlive-latex-extra "
            "texlive-lang-french texlive-fonts-recommended). "
            "Vérifiez aussi config['pdf']['latex_engine'] ou LATEX_ENGINE."
        )
        return sortie

    sortie["engine"] = os.path.basename(compilateur["cmd"])

    # Recherche du meilleur remplissage qui tient sur UNE page avec le design
    # exact de doc.tex : pour chaque preset (du plus riche au plus compact), on
    # cherche par dichotomie le plus grand nombre de documents individuels dans
    # le tableau. Cache par budget pour ne jamais compiler deux fois la même source.
    results = [r for r in ((analysis or {}).get("results") or []) if isinstance(r, dict)]
    nb_total = len(results)
    cache: dict[tuple, tuple[bool, dict, list[str]]] = {}

    def _essayer(budget_cible: dict) -> tuple[bool, dict, list[str]]:
        cle = tuple(sorted(budget_cible.items()))
        if cle in cache:
            return cache[cle]
        try:
            source_tex, w = construire_source_latex(
                analysis or {},
                config=cfg,
                template_path=template_path,
                budget=budget_cible,
            )
        except Exception as exc:
            faux = {"ok": False, "pages": None, "max_overfull_pt": 0.0, "pdf_bytes": None, "errors": [str(exc)]}
            res = (False, faux, [f"Erreur lors de la préparation du LaTeX : {exc}"])
            cache[cle] = res
            return res

        essai = _compiler_une_fois(compilateur, source_tex, int(timeout))
        tient = (
            essai["ok"]
            and (essai["pages"] is None or essai["pages"] <= 1)
            and essai["max_overfull_pt"] <= 15.0
        )
        res = (tient, essai, w)
        cache[cle] = res
        return res

    presets = _presets_densite()
    meilleur_choix = None  # (nb_lignes_individuelles, -indice_preset, budget, essai, warnings)

    for idx_preset, preset in enumerate(presets):
        # Pour battre le meilleur choix déjà trouvé (preset plus riche), il faut
        # afficher STRICTEMENT plus de documents individuels : inutile de tester
        # en dessous, ce qui réduit fortement le nombre de compilations.
        deja_mieux = meilleur_choix[0] if meilleur_choix is not None else -1
        borne_basse = deja_mieux + 1
        borne_haute = min(nb_total, 24)
        if borne_basse > borne_haute:
            break

        # Cas rapide : toutes les lignes (ou le plafond) tiennent dès le premier essai.
        ok_haut, essai_haut, w_haut = _essayer({**preset, "max_rows": borne_haute})
        if ok_haut:
            k_trouve, essai_retenu, w_ret = borne_haute, essai_haut, w_haut
        else:
            # Un seul test à « borne_basse » : s'il échoue, aucun k > borne_basse
            # ne passera non plus (hauteur monotone croissante) -> preset suivant.
            ok_bas, essai_bas, w_bas = _essayer({**preset, "max_rows": borne_basse})
            if not ok_bas:
                continue

            k_trouve, essai_retenu, w_ret = borne_basse, essai_bas, w_bas
            lo, hi = borne_basse + 1, borne_haute - 1
            while lo <= hi:
                milieu = (lo + hi) // 2
                ok_m, essai_m, w_m = _essayer({**preset, "max_rows": milieu})
                if ok_m:
                    k_trouve, essai_retenu, w_ret = milieu, essai_m, w_m
                    lo = milieu + 1
                else:
                    hi = milieu - 1

        if k_trouve >= 0 and essai_retenu is not None:
            candidat = (k_trouve, -idx_preset, {**preset, "max_rows": k_trouve}, essai_retenu, w_ret)
            if meilleur_choix is None or candidat[:2] > meilleur_choix[:2]:
                meilleur_choix = candidat
            # Tous les documents sont déjà affichés individuellement avec ce preset :
            # impossible de faire mieux avec les presets suivants (moins riches).
            if k_trouve >= nb_total:
                break

    if meilleur_choix is not None:
        _, _, budget_retenu, meilleur, w_retenus = meilleur_choix
        for msg in w_retenus:
            if msg not in sortie["warnings"]:
                sortie["warnings"].append(msg)
        nb_indiv = min(nb_total, int(budget_retenu.get("max_rows", 0)))
        if nb_indiv < nb_total:
            sortie["warnings"].append(
                f"Pour tenir sur une page, {nb_indiv} document(s) sont détaillés ligne par ligne "
                f"et {nb_total - nb_indiv} sont synthétisés dans le tableau ; "
                "l'intégralité des champs et statuts reste dans les exports CSV/JSON et TXT."
            )
    else:
        # Aucun budget n'a tenu sur 1 page (par ex. gabarit doc.tex modifié avec des
        # marges ou une police très grandes) : on livre quand même le PDF compact.
        budget_secours = {**presets[-1], "max_rows": min(nb_total, 3), "max_lignes_ocr": 1}
        _, meilleur, w_sec = _essayer(budget_secours)
        for msg in w_sec:
            if msg not in sortie["warnings"]:
                sortie["warnings"].append(msg)

    if not meilleur or not meilleur.get("ok"):
        sortie["errors"].extend((meilleur or {}).get("errors") or ["Échec inconnu de la compilation LaTeX."])
        return sortie

    sortie["pages"] = meilleur["pages"] if meilleur else None
    sortie["engine"] = os.path.basename(compilateur["cmd"])

    if sortie["pages"] is not None and sortie["pages"] > 1:
        sortie["warnings"].append(
            f"Le PDF généré comporte {sortie['pages']} pages (le gabarit doc.tex a peut-être des marges/polices agrandies)."
        )
    if meilleur and meilleur["max_overfull_pt"] > 15.0:
        sortie["warnings"].append(
            "Certains textes OCR très longs dépassent légèrement la largeur d'une colonne ; les libellés complets restent disponibles dans les exports JSON/TXT."
        )

    try:
        chemin_abs = os.path.abspath(chemin_pdf_sortie)
        os.makedirs(os.path.dirname(chemin_abs), exist_ok=True)
        with open(chemin_abs, "wb") as f:
            f.write(meilleur["pdf_bytes"])
        # Vérifie que le fichier PDF est bien lisible et non vide.
        if os.path.getsize(chemin_abs) < 500 or not meilleur["pdf_bytes"].startswith(b"%PDF"):
            sortie["errors"].append("Le fichier PDF produit semble invalide.")
            return sortie
        sortie["success"] = True
        sortie["pdf_path"] = chemin_abs
    except Exception as exc:
        sortie["errors"].append(f"Impossible d'enregistrer le fichier PDF : {exc}")

    return sortie
