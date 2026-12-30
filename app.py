"""Interface web Streamlit — Thème natif Light/Dark sans doublon, barre haute
épurée, graphiques sans rognage, scanner animé et e-mail HTML automatisé.

Ne modifie aucun module métier du projet (common, documents, extraction,
normalization, validation, reporting, pipeline, main).

ATTENTION : « simulation pédagogique, sans usage diagnostique ».
Ce programme ne produit aucun diagnostic médical.
"""

from __future__ import annotations

import base64
import datetime
import json
import os
import re
import subprocess
import sys
import tempfile
import time

import altair as alt
import pandas as pd
import streamlit as st

import common
import normalization
import pipeline
import reporting
import validation
from common import (
    A_VERIFIER,
    COHERENT_SELON_REGLES,
    DISCLAIMER,
    NON_EVALUABLE,
    PROJECT_DIR,
    REJETE,
)

# ---------------------------------------------------------------------------
# Configuration de la page
# ---------------------------------------------------------------------------

st.set_page_config(
    page_title="Medical Demo — Scanner & Vérificateur",
    page_icon=":material/document_scanner:",
    layout="wide",
    initial_sidebar_state="collapsed",
)

_PROFIL_RE = re.compile(r"profil\s*:\s*([A-Za-z0-9_-]+)", re.IGNORECASE)

# Ligne tabulaire de laboratoire : "Libellé   [▲] 159   130 - 170   g/L"
_LIGNE_TABLEAU_RE = re.compile(
    r"^([A-Za-zÀ-ÿ][A-Za-zÀ-ÿ\s\(\)/-]{1,48}?)\s+"
    r"(?:[▲▼A]\s+)?"
    r"([+-]?(?:\d+(?:[.,]\d+)?|\.\d+))\s+"
    r"(?:\d+(?:[.,]\d+)?\s*[-–]\s*\d+(?:[.,]\d+)?)\s+"
    r"(\S+)\s*$"
)

_FREQUENCES_CRON = {
    "Chaque jour (08:00)": "0 8 * * *",
    "Chaque semaine (Lundi 08:00)": "0 8 * * 1",
    "Chaque mois (1er du mois à 08:00)": "0 8 1 * *",
}

_LABELS_PROBLEMES = {
    "UNKNOWN_UNIT": "Unité inconnue",
    "CONTRADICTORY_VALUES": "Contradictions",
    "MISSING_REQUIRED_FIELD": "Champs manquants",
    "IMPOSSIBLE_VALUE": "Valeurs impossibles",
}

_COULEURS_STATUTS = {
    COHERENT_SELON_REGLES: "#2da44e",
    A_VERIFIER: "#bf8700",
    NON_EVALUABLE: "#6e7781",
    REJETE: "#cf222e",
}


# ---------------------------------------------------------------------------
# CSS adaptatif utilisant les variables natives Streamlit (Light & Dark auto)
# ---------------------------------------------------------------------------


def _injecter_css(mode_theme: str = "Auto", wide_mode: bool = True) -> None:
    """Injecte le CSS : masque les trois points/Deploy, applique Auto/Clair/Sombre et Wide mode."""
    max_w = "100%" if wide_mode else "980px"

    theme_css = ""
    if mode_theme == "Sombre":
        theme_css = """
        .stApp, [data-testid="stAppViewContainer"] {
            background-color: #0d1117 !important;
            color: #e6edf3 !important;
        }
        [data-testid="stSidebar"] {
            background-color: #010409 !important;
            border-right: 1px solid #30363d !important;
        }
        [data-testid="stSidebar"] *, .stApp label, .stApp p, .stApp h1, .stApp h2, .stApp h3, .stApp h4 {
            color: #e6edf3;
        }
        div[data-baseweb="select"] > div, div[data-baseweb="input"] > div, textarea {
            background-color: #161b22 !important;
            border-color: #30363d !important;
            color: #e6edf3 !important;
        }
        .top-bar, .kpi-card, .scanner-box {
            background-color: #161b22 !important;
            border-color: #30363d !important;
            color: #e6edf3 !important;
        }
        """
    elif mode_theme == "Clair":
        theme_css = """
        .stApp, [data-testid="stAppViewContainer"] {
            background-color: #f6f8fa !important;
            color: #1f2328 !important;
        }
        [data-testid="stSidebar"] {
            background-color: #ffffff !important;
            border-right: 1px solid #d0d7de !important;
        }
        [data-testid="stSidebar"] *, .stApp label, .stApp p, .stApp h1, .stApp h2, .stApp h3, .stApp h4 {
            color: #1f2328;
        }
        div[data-baseweb="select"] > div, div[data-baseweb="input"] > div, textarea {
            background-color: #ffffff !important;
            border-color: #d0d7de !important;
            color: #1f2328 !important;
        }
        .top-bar, .kpi-card, .scanner-box {
            background-color: #ffffff !important;
            border-color: #d0d7de !important;
            color: #1f2328 !important;
        }
        """

    st.markdown(
        f"""
        <style>
        /* Masquer Deploy ET le menu trois points (⋮) en haut à droite */
        [data-testid="stAppDeployButton"],
        .stDeployButton,
        [data-testid="stMainMenu"],
        #MainMenu {{
            display: none !important;
        }}
        [data-testid="stHeader"] {{
            background: transparent !important;
            border-bottom: none !important;
            height: 2.2rem !important;
        }}
        .block-container {{
            padding-top: 1.1rem !important;
            padding-bottom: 0.75rem !important;
            padding-left: clamp(0.75rem, 2vw, 1.5rem) !important;
            padding-right: clamp(0.75rem, 2vw, 1.5rem) !important;
            max-width: {max_w} !important;
        }}
        {theme_css}
        div[data-testid="stVerticalBlock"] > div {{
            gap: 0.5rem !important;
        }}

        /* En-tête compact adaptatif */
        .top-bar {{
            background-color: var(--secondary-background-color);
            border: 1px solid rgba(128, 128, 128, 0.25);
            border-radius: 8px;
            padding: 0.45rem 0.95rem;
            display: flex;
            justify-content: space-between;
            align-items: center;
            flex-wrap: wrap;
            gap: 0.5rem;
            margin-bottom: 0.25rem;
        }}
        .top-title {{
            font-size: clamp(0.92rem, 1.2vw, 1.05rem);
            font-weight: 700;
        }}
        .top-disclaimer {{
            font-size: 0.76rem;
            font-weight: 600;
            color: #9a6700 !important;
            background: rgba(212, 167, 44, 0.16);
            border: 1px solid rgba(212, 167, 44, 0.45);
            border-radius: 999px;
            padding: 0.15rem 0.65rem;
        }}

        /* Onglets */
        .stTabs [data-baseweb="tab-list"] {{
            gap: 6px;
            border-bottom: 1px solid rgba(128, 128, 128, 0.25);
            margin-bottom: 0.4rem;
            flex-wrap: wrap;
        }}
        .stTabs [data-baseweb="tab"] {{
            padding: 0.35rem 0.85rem !important;
            font-size: 0.87rem !important;
            font-weight: 600 !important;
        }}

        /* Bouton principal toujours bien contrasté (texte blanc) */
        .stButton > button[kind="primary"] {{
            background-color: #238636 !important;
            color: #ffffff !important;
            border: 1px solid rgba(27, 31, 36, 0.15) !important;
            border-radius: 6px !important;
            font-weight: 600 !important;
        }}
        .stButton > button[kind="primary"] *,
        .stButton > button[kind="primary"] p,
        .stButton > button[kind="primary"] span {{
            color: #ffffff !important;
        }}
        .stButton > button[kind="primary"]:hover {{
            background-color: #2ea043 !important;
        }}

        /* Titres de panneaux */
        .panel-head {{
            font-size: 0.76rem;
            font-weight: 700;
            opacity: 0.72;
            text-transform: uppercase;
            letter-spacing: 0.05em;
            border-bottom: 1px solid rgba(128, 128, 128, 0.22);
            padding-bottom: 0.22rem;
            margin-top: 0.15rem;
            margin-bottom: 0.35rem;
        }}

        /* Grille KPI fluide */
        .kpi-grid {{
            display: grid;
            grid-template-columns: repeat(auto-fit, minmax(130px, 1fr));
            gap: 0.6rem;
            margin: 0.2rem 0 0.45rem 0;
        }}
        .kpi-card {{
            background: var(--secondary-background-color);
            border: 1px solid rgba(128, 128, 128, 0.25);
            border-radius: 8px;
            padding: 0.6rem 0.75rem;
            text-align: center;
        }}
        .kpi-lbl {{
            font-size: 0.7rem;
            opacity: 0.72;
            text-transform: uppercase;
            font-weight: 600;
            letter-spacing: 0.04em;
        }}
        .kpi-val {{
            font-size: clamp(1.15rem, 1.7vw, 1.5rem);
            font-weight: 700;
            margin-top: 0.12rem;
        }}

        /* Cadre scanner responsive */
        .scanner-box {{
            position: relative;
            background-color: var(--secondary-background-color);
            border: 1px solid rgba(128, 128, 128, 0.3);
            border-radius: 8px;
            overflow: hidden;
            height: clamp(320px, 58vh, 620px);
            display: flex;
            align-items: center;
            justify-content: center;
            padding: 10px;
        }}
        .scanner-box img {{
            max-height: 100%;
            max-width: 100%;
            object-fit: contain;
            border-radius: 4px;
        }}
        .scanner-box.scanning {{
            border-color: #0969da;
            box-shadow: 0 0 18px rgba(9, 105, 218, 0.28);
        }}
        .scan-line {{
            position: absolute;
            left: 0;
            right: 0;
            height: 3px;
            background: linear-gradient(90deg, transparent, #0969da, #58a6ff, #0969da, transparent);
            box-shadow: 0 0 14px 3px rgba(88, 166, 255, 0.75);
            animation: laserSweep 1.3s ease-in-out infinite alternate;
            z-index: 10;
        }}
        .scan-tint {{
            position: absolute;
            inset: 0;
            background: rgba(9, 105, 218, 0.06);
            pointer-events: none;
            z-index: 5;
        }}
        .scan-tag {{
            position: absolute;
            bottom: 10px;
            left: 50%;
            transform: translateX(-50%);
            background: var(--background-color);
            border: 1px solid #0969da;
            color: #0969da;
            font-family: monospace;
            font-size: 0.78rem;
            font-weight: 700;
            padding: 0.2rem 0.75rem;
            border-radius: 999px;
            z-index: 15;
        }}
        @keyframes laserSweep {{
            0%   {{ top: 4%; }}
            100% {{ top: 94%; }}
        }}

        /* Boîtes d'erreurs & statut adaptatives */
        .err-scroll {{
            max-height: clamp(90px, 16vh, 180px);
            overflow-y: auto;
            padding-right: 4px;
        }}
        .err-row {{
            background: rgba(207, 34, 46, 0.1);
            border: 1px solid rgba(207, 34, 46, 0.35);
            border-left: 4px solid #cf222e;
            border-radius: 6px;
            padding: 0.4rem 0.75rem;
            margin-bottom: 0.35rem;
            font-size: 0.84rem;
        }}
        .ok-row {{
            background: rgba(45, 164, 78, 0.12);
            border: 1px solid rgba(45, 164, 78, 0.38);
            border-left: 4px solid #2da44e;
            border-radius: 6px;
            padding: 0.45rem 0.75rem;
            font-size: 0.84rem;
            font-weight: 600;
        }}
        .conv-inline {{
            display: inline-block;
            background: rgba(9, 105, 218, 0.12);
            border: 1px solid rgba(9, 105, 218, 0.35);
            border-radius: 5px;
            padding: 0.18rem 0.55rem;
            margin: 0.15rem 0.35rem 0.25rem 0;
            font-family: monospace;
            font-size: 0.8rem;
        }}
        .status-tag {{
            display: inline-block;
            padding: 0.18rem 0.65rem;
            border-radius: 999px;
            font-size: 0.8rem;
            font-weight: 700;
        }}
        </style>
        """,
        unsafe_allow_html=True,
    )


# ---------------------------------------------------------------------------
# Utilitaires
# ---------------------------------------------------------------------------


def _html_statut(statut: str) -> str:
    c = _COULEURS_STATUTS.get(statut, "#6e7781")
    return f'<span class="status-tag" style="color:{c}; border:1px solid {c};">{statut}</span>'


def _configs_disponibles() -> list[str]:
    candidats = ["config_proposed.json", "config.json"]
    trouves = [c for c in candidats if os.path.isfile(os.path.join(PROJECT_DIR, c))]
    return trouves or ["config.json"]


def _extraire_profil_resultat(case_result: dict) -> str:
    texte = (case_result.get("text_result") or {}).get("text") or ""
    m = _PROFIL_RE.search(texte)
    if m:
        val = m.group(1).strip().lower()
        if val and val != "aucun":
            return val
    return "sans_profil"


def _image_vers_base64(chemin_image: str) -> str | None:
    if not chemin_image or not os.path.isfile(chemin_image):
        return None
    try:
        from PIL import Image

        with Image.open(chemin_image) as im:
            im.verify()
        with open(chemin_image, "rb") as f:
            b64 = base64.b64encode(f.read()).decode("ascii")
        ext = os.path.splitext(chemin_image)[1].lower().lstrip(".")
        mime = "jpeg" if ext in ("jpg", "jpeg") else (ext or "png")
        return f"data:image/{mime};base64,{b64}"
    except Exception:
        return None


def _rendre_cadre_scanner(img_data_uri: str | None, scanning: bool, legende: str) -> str:
    classe = "scanner-box scanning" if scanning else "scanner-box"
    effet = (
        '<div class="scan-tint"></div>'
        '<div class="scan-line"></div>'
        '<div class="scan-tag">SCAN EN COURS...</div>'
        if scanning
        else ""
    )
    if img_data_uri:
        contenu = f'<img src="{img_data_uri}" alt="{legende}" />'
    else:
        contenu = (
            '<div style="opacity:0.7; text-align:center; font-family:monospace; font-size:0.85rem;">'
            f"Aperçu image indisponible ({legende})<br/>"
            "<span style='font-size:0.76rem;'>Utilisation de la transcription .txt si disponible.</span>"
            "</div>"
        )
    return f'<div class="{classe}">{effet}{contenu}</div>'


def _ocr_tableau_ameliore(chemin_image: str) -> str:
    """Exécute un OCR agrandi (2x niveaux de gris, --psm 6) utile pour les bilans en tableau."""
    if not chemin_image or not os.path.isfile(chemin_image):
        return ""
    try:
        import pytesseract
        from PIL import Image, ImageOps

        with Image.open(chemin_image) as im:
            gris = im.convert("L")
            agrandi = gris.resize((gris.width * 2, gris.height * 2), Image.Resampling.LANCZOS)
            contraste = ImageOps.autocontrast(agrandi)
            return pytesseract.image_to_string(contraste, lang="eng+fra", config="--psm 6") or ""
    except Exception:
        return ""


def _extraire_champs_tableau(texte: str, label_index: dict) -> list[dict]:
    """Extrait les lignes de type tableau (Libellé  Valeur  Min-Max  Unité) sans modifier extraction.py."""
    import extraction

    candidats: list[dict] = []
    for ligne_origine in (texte or "").splitlines():
        ligne = ligne_origine.strip()
        if not ligne:
            continue
        m = _LIGNE_TABLEAU_RE.match(ligne)
        if not m:
            continue
        label = m.group(1).strip()
        val_str = m.group(2).strip()
        unit_str = m.group(3).strip()
        try:
            nombre = float(val_str.replace(",", "."))
        except ValueError:
            nombre = None
        candidats.append(
            {
                "label": label,
                "field_id": None,
                "value": val_str,
                "unit": unit_str,
                "number": nombre,
                "status": "unknown",
                "source": ligne_origine,
            }
        )
    if not candidats:
        return []
    return extraction.match_fields(candidats, label_index)


def _charger_resultats_existants(outputs_dir: str) -> dict | None:
    chemin_json = os.path.join(outputs_dir, "resultats.json")
    if not os.path.isfile(chemin_json):
        return None
    try:
        with open(chemin_json, "r", encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict) and "results" in data and "summary" in data:
            return data
    except (OSError, json.JSONDecodeError):
        return None
    return None


def _construire_email_html(summary: dict, rapport_path: str) -> tuple[str, str]:
    by_status = summary.get("by_status") or {}
    issues_by_cat = summary.get("issues_by_category") or {}
    comparisons = summary.get("comparisons") or []
    total = summary.get("total", 0)
    nb_ok = sum(1 for c in comparisons if c.get("match"))
    taux = f"{(nb_ok / total * 100):.1f} %" if total > 0 else "N/A"

    sujet = f"[Simulation pédagogique] Synthèse de vérification ({total} dossiers)"
    lignes_pb = "".join(
        f"<tr><td style='padding:6px 10px;border-bottom:1px solid #e2e8f0;'>{_LABELS_PROBLEMES.get(cat, cat)}</td>"
        f"<td style='padding:6px 10px;border-bottom:1px solid #e2e8f0;text-align:right;font-weight:700;'>{cnt}</td></tr>"
        for cat, cnt in issues_by_cat.items()
    ) or "<tr><td colspan='2' style='padding:8px;color:#64748b;'>Aucun problème détecté.</td></tr>"

    html = f"""<!DOCTYPE html>
<html lang="fr">
<head><meta charset="UTF-8"><title>{sujet}</title></head>
<body style="margin:0;padding:16px;background:#f6f8fa;font-family:Segoe UI,Arial,sans-serif;color:#1f2328;">
  <div style="max-width:640px;margin:0 auto;background:#ffffff;border:1px solid #d0d7de;border-radius:8px;overflow:hidden;">
    <div style="background:#0d1117;color:#e6edf3;padding:16px 20px;border-bottom:3px solid #238636;">
      <h2 style="margin:0;font-size:18px;">Synthèse de vérification des dossiers fictifs</h2>
      <p style="margin:6px 0 0 0;font-size:12px;color:#d29922;">{DISCLAIMER}</p>
    </div>
    <div style="padding:18px 20px;">
      <p style="margin-top:0;font-size:14px;">Bonjour,<br/>Voici le récapitulatif du lot traité (<strong>{total} dossiers</strong>, conformité : <strong>{taux}</strong>).</p>
      <table style="width:100%;border-collapse:collapse;margin:12px 0;font-size:13px;">
        <tr style="background:#f6f8fa;">
          <th style="text-align:left;padding:7px 10px;border-bottom:1px solid #d0d7de;">Statut technique</th>
          <th style="text-align:right;padding:7px 10px;border-bottom:1px solid #d0d7de;">Dossiers</th>
        </tr>
        <tr><td style="padding:6px 10px;border-bottom:1px solid #e5e9ef;color:#1a7f37;font-weight:600;">{COHERENT_SELON_REGLES}</td><td style="padding:6px 10px;border-bottom:1px solid #e5e9ef;text-align:right;font-weight:700;">{by_status.get(COHERENT_SELON_REGLES, 0)}</td></tr>
        <tr><td style="padding:6px 10px;border-bottom:1px solid #e5e9ef;color:#9a6700;font-weight:600;">{A_VERIFIER}</td><td style="padding:6px 10px;border-bottom:1px solid #e5e9ef;text-align:right;font-weight:700;">{by_status.get(A_VERIFIER, 0)}</td></tr>
        <tr><td style="padding:6px 10px;border-bottom:1px solid #e5e9ef;color:#59636e;font-weight:600;">{NON_EVALUABLE}</td><td style="padding:6px 10px;border-bottom:1px solid #e5e9ef;text-align:right;font-weight:700;">{by_status.get(NON_EVALUABLE, 0)}</td></tr>
        <tr><td style="padding:6px 10px;color:#cf222e;font-weight:600;">{REJETE}</td><td style="padding:6px 10px;text-align:right;font-weight:700;">{by_status.get(REJETE, 0)}</td></tr>
      </table>
      <h4 style="margin:14px 0 6px 0;font-size:13px;color:#59636e;">Problèmes par catégorie</h4>
      <table style="width:100%;border-collapse:collapse;font-size:13px;">{lignes_pb}</table>
      <p style="margin:14px 0 0 0;font-size:12px;color:#59636e;">Rapport complet : <code>{rapport_path}</code></p>
    </div>
    <div style="background:#f6f8fa;padding:10px 20px;border-top:1px solid #e5e9ef;font-size:11px;color:#59636e;">
      Mention obligatoire : {DISCLAIMER} — Aucune conclusion médicale n'est produite.
    </div>
  </div>
</body>
</html>"""
    return sujet, html


# ---------------------------------------------------------------------------
# Onglet 1 : Scanner interactif
# ---------------------------------------------------------------------------


def _onglet_scanner(config: dict) -> None:
    manifest_path = common.resolve_path(config, "manifest") if config else os.path.join(PROJECT_DIR, "data", "manifest.csv")
    manifest_rows = common.load_csv_rows(manifest_path) if os.path.isfile(manifest_path) else []

    expected_path = common.resolve_path(config, "expected_status") if config else ""
    expected_map = validation.load_expected_statuses(expected_path) if expected_path and os.path.isfile(expected_path) else {}

    col_gauche, col_droite = st.columns([0.95, 1.45], gap="large")

    selected_row = None
    uploaded_file = None

    with col_gauche:
        s1, s2 = st.columns([1.05, 1.95])
        with s1:
            source_mode = st.selectbox(
                "Source",
                options=["Dossiers existants", "Importer fichier"],
                label_visibility="collapsed",
            )
        with s2:
            if source_mode == "Dossiers existants" and manifest_rows:
                row_map = {r.get("case_id", ""): r for r in manifest_rows}
                cid_choisi = st.selectbox(
                    "Dossier",
                    options=list(row_map.keys()),
                    format_func=lambda k: f"{k} ({row_map[k].get('profile_id') or 'générique'})",
                    label_visibility="collapsed",
                )
                selected_row = row_map[cid_choisi]
            else:
                uploaded_file = st.file_uploader(
                    "Fichier",
                    type=["jpg", "jpeg", "png", "txt"],
                    label_visibility="collapsed",
                )

        img_data_uri = None
        legende_doc = ""
        if selected_row is not None:
            img_rel = selected_row.get("image_path") or ""
            img_abs = img_rel if os.path.isabs(img_rel) else os.path.join(PROJECT_DIR, img_rel)
            img_data_uri = _image_vers_base64(img_abs)
            legende_doc = os.path.basename(img_rel) or selected_row.get("case_id", "")
        elif uploaded_file is not None and not uploaded_file.name.lower().endswith(".txt"):
            b64 = base64.b64encode(uploaded_file.getvalue()).decode("ascii")
            ext = os.path.splitext(uploaded_file.name)[1].lower().lstrip(".")
            mime = "jpeg" if ext in ("jpg", "jpeg") else (ext or "png")
            img_data_uri = f"data:image/{mime};base64,{b64}"
            legende_doc = uploaded_file.name
        elif uploaded_file is not None:
            legende_doc = uploaded_file.name

        scanner_slot = st.empty()
        scanner_slot.markdown(
            _rendre_cadre_scanner(img_data_uri, scanning=False, legende=legende_doc),
            unsafe_allow_html=True,
        )

    with col_droite:
        # 1) Sélection obligatoire du type d'examen (profil) AVANT de scanner
        profiles_list = [p for p in (config.get("profiles") or []) if isinstance(p, dict) and p.get("profile_id")]
        profiles_req_map = {p["profile_id"]: list(p.get("required_fields") or []) for p in profiles_list}
        profile_options = [""] + list(profiles_req_map.keys())

        default_prof = ""
        if selected_row is not None:
            cand_prof = (selected_row.get("profile_id") or "").strip()
            if cand_prof in profile_options:
                default_prof = cand_prof

        p1, p2 = st.columns([1.2, 1.8])
        with p1:
            profil_choisi = st.selectbox(
                "Type d'examen (avant scan)",
                options=profile_options,
                index=profile_options.index(default_prof),
                format_func=lambda p: "Aucun profil (sans champs obligatoires)" if not p else p,
                key=f"prof_sel_{selected_row.get('case_id') if selected_row else 'upload'}",
            )
        with p2:
            if profil_choisi and profiles_req_map.get(profil_choisi):
                requis_txt = ", ".join(f"`{f}`" for f in profiles_req_map[profil_choisi])
                st.caption(f"**Champs obligatoires vérifiés pour `{profil_choisi}` :** {requis_txt}")
            else:
                st.caption("**Aucun champ obligatoire** (seules les unités, contradictions et bornes sont vérifiées).")

        c1, c2, c3 = st.columns([1.45, 1.15, 0.9])
        with c1:
            methode = st.selectbox(
                "Méthode",
                options=["OCR Image + secours .txt", "Transcription .txt uniquement"],
                label_visibility="collapsed",
            )
        with c2:
            sauvegarder = st.toggle(
                "Sauvegarder rapport",
                value=False,
                help="Enregistre le rapport texte dans outputs/rapports/ (fonction existante du projet).",
            )
        with c3:
            lancer_scan = st.button(
                "Scanner",
                icon=":material/document_scanner:",
                type="primary",
                width="stretch",
            )

        if lancer_scan:
            scanner_slot.markdown(
                _rendre_cadre_scanner(img_data_uri, scanning=True, legende=legende_doc),
                unsafe_allow_html=True,
            )

            cfg_scan = dict(config)
            cfg_scan["ocr"] = dict(config.get("ocr") or {})
            cfg_scan["ocr"]["enabled"] = methode == "OCR Image + secours .txt"

            catalogue = normalization.load_field_catalog(cfg_scan)
            label_index = normalization.build_label_index(catalogue)
            rules = validation.load_rules(cfg_scan)

            t0 = time.monotonic()
            if selected_row is not None:
                row_to_run = dict(selected_row)
                row_to_run["profile_id"] = profil_choisi
                res = pipeline.process_case(row_to_run, cfg_scan, label_index, rules)
            elif uploaded_file is not None:
                with tempfile.TemporaryDirectory() as tmp_dir:
                    cid_up = os.path.splitext(uploaded_file.name)[0] or "CASE_UPLOAD"
                    img_p, txt_p = "", ""
                    if uploaded_file.name.lower().endswith(".txt"):
                        txt_p = os.path.join(tmp_dir, f"{cid_up}.txt")
                        with open(txt_p, "wb") as f:
                            f.write(uploaded_file.getvalue())
                    else:
                        ext = os.path.splitext(uploaded_file.name)[1].lower() or ".jpg"
                        img_p = os.path.join(tmp_dir, f"{cid_up}{ext}")
                        with open(img_p, "wb") as f:
                            f.write(uploaded_file.getvalue())
                    cfg_scan["paths"] = dict(config.get("paths") or {})
                    cfg_scan["paths"]["images_dir"] = tmp_dir
                    cfg_scan["paths"]["transcriptions_dir"] = tmp_dir
                    res = pipeline.process_case(
                        {"case_id": cid_up, "image_path": img_p, "transcription_path": txt_p, "profile_id": profil_choisi},
                        cfg_scan,
                        label_index,
                        rules,
                    )
                    # Si c'est un bilan en tableau (4 colonnes sans « : ») et que l'extraction standard
                    # n'a reconnu aucun champ, tenter une lecture tabulaire agrandie (2x).
                    nb_reconnus = sum(1 for f in (res.get("extracted_fields") or []) if f.get("field_id"))
                    if img_p and nb_reconnus == 0:
                        texte_tab = _ocr_tableau_ameliore(img_p)
                        champs_tab = _extraire_champs_tableau(texte_tab, label_index)
                        if champs_tab:
                            res["text_result"] = {
                                "text": texte_tab,
                                "success": True,
                                "source": "image_ocr_tableau",
                                "warnings": list((res.get("text_result") or {}).get("warnings") or []),
                                "errors": [],
                            }
                            res["extracted_fields"] = champs_tab
                            res["normalized_fields"] = normalization.normalize_fields(
                                champs_tab,
                                cfg_scan.get("units") or [],
                                cfg_scan.get("conversions") or [],
                            )
                            res = validation.validate_case(res, rules)
            else:
                scanner_slot.markdown(
                    _rendre_cadre_scanner(img_data_uri, scanning=False, legende=legende_doc),
                    unsafe_allow_html=True,
                )
                st.warning("Sélectionnez un dossier ou importez un fichier.")
                return

            # Appliquer explicitement le profil choisi par l'utilisateur pour vérifier les champs obligatoires
            if profil_choisi:
                champs_actuels = [
                    f for f in (res.get("extracted_fields") or [])
                    if not (isinstance(f, dict) and f.get("label") == "__profil_selectionne__")
                ]
                champs_actuels.insert(
                    0,
                    {
                        "label": "__profil_selectionne__",
                        "field_id": None,
                        "value": profil_choisi,
                        "unit": None,
                        "number": None,
                        "status": "unknown",
                        "source": f"Profil : {profil_choisi}",
                    },
                )
                res["extracted_fields"] = champs_actuels
                res = validation.validate_case(res, rules)
                res["extracted_fields"] = [
                    f for f in (res.get("extracted_fields") or [])
                    if not (isinstance(f, dict) and f.get("label") == "__profil_selectionne__")
                ]

            ecoule = time.monotonic() - t0
            if ecoule < 0.65:
                time.sleep(0.65 - ecoule)

            scanner_slot.markdown(
                _rendre_cadre_scanner(img_data_uri, scanning=False, legende=legende_doc),
                unsafe_allow_html=True,
            )

            saved_path = None
            if sauvegarder:
                outputs_dir = common.resolve_path(config, "outputs_dir")
                rapports_dir = os.path.join(outputs_dir, "rapports")
                os.makedirs(rapports_dir, exist_ok=True)
                cid_out = res.get("case_id") or "CASE_SCAN"
                saved_path = os.path.join(rapports_dir, f"{cid_out}.txt")
                with open(saved_path, "w", encoding="utf-8") as f:
                    f.write(reporting.build_case_report(res))

            st.session_state["last_scan_result"] = res
            st.session_state["last_scan_saved"] = saved_path

        res = st.session_state.get("last_scan_result")
        saved_path = st.session_state.get("last_scan_saved")

        st.markdown('<div class="panel-head">Erreurs et anomalies détectées</div>', unsafe_allow_html=True)
        if res is None:
            st.caption("Cliquez sur **Scanner** pour analyser le document.")
        else:
            issues = res.get("issues") or []
            errors_tr = (res.get("text_result") or {}).get("errors") or []
            if not issues and not errors_tr:
                st.markdown('<div class="ok-row">Aucune erreur de validation détectée.</div>', unsafe_allow_html=True)
            else:
                blocs = [
                    f'<div class="err-row"><strong>[{pb.get("code")}]</strong> {pb.get("message")}</div>'
                    for pb in issues
                ] + [
                    f'<div class="err-row"><strong>[LECTURE]</strong> {err}</div>'
                    for err in errors_tr
                ]
                st.markdown(f'<div class="err-scroll">{"".join(blocs)}</div>', unsafe_allow_html=True)

        st.markdown('<div class="panel-head">Résultat et informations extraites</div>', unsafe_allow_html=True)
        if res is not None:
            cid_res = res.get("case_id") or ""
            statut = res.get("status") or ""
            tr = res.get("text_result") or {}
            comp = validation.compare_expected_status(cid_res, statut, expected_map) if cid_res in expected_map else None

            info_meta = f"Dossier `{cid_res}` | Source `{tr.get('source', 'unknown')}`"
            if comp and comp.get("expected"):
                info_meta += f" | Attendu `{comp['expected']}` ({'Conforme' if comp['match'] else 'Écart'})"
            if saved_path:
                info_meta += f" | Sauvegardé : `{os.path.basename(saved_path)}`"

            st.markdown(
                f"{_html_statut(statut)} &nbsp; "
                f"<span style='font-size:0.82rem;opacity:0.75;'>{info_meta}</span>",
                unsafe_allow_html=True,
            )

            convertis = [n for n in (res.get("normalized_fields") or []) if n.get("status") == "converted"]
            if convertis:
                chips = "".join(
                    f'<span class="conv-inline">{n.get("label")}: {n.get("value")} {n.get("unit")} → {n.get("normalized_value")} {n.get("normalized_unit")}</span>'
                    for n in convertis
                )
                st.markdown(chips, unsafe_allow_html=True)

            extraits = res.get("extracted_fields") or []
            normalises = res.get("normalized_fields") or []
            if extraits:
                lignes = []
                for idx, ch in enumerate(extraits):
                    nf = normalises[idx] if idx < len(normalises) else {}
                    lignes.append(
                        {
                            "Libellé": ch.get("label") or "",
                            "field_id": ch.get("field_id") or "—",
                            "Origine": f"{ch.get('value') or ''} {ch.get('unit') or ''}".strip() or "—",
                            "Normalisé": (
                                f"{nf.get('normalized_value')} {nf.get('normalized_unit') or ''}".strip()
                                if nf.get("normalized_value") is not None
                                else "—"
                            ),
                            "État": nf.get("status") or "—",
                        }
                    )
                st.dataframe(lignes, width="stretch", hide_index=True, height=240)
            else:
                st.caption("Aucun champ extrait sur ce document.")


# ---------------------------------------------------------------------------
# Onglet 2 : Lot complet (Graphiques sans rognage + tableau pleine largeur)
# ---------------------------------------------------------------------------


def _onglet_lot(config_path: str, config: dict) -> None:
    outputs_dir = common.resolve_path(config, "outputs_dir") if config else os.path.join(PROJECT_DIR, "outputs")

    b1, b2, b3, b4 = st.columns([1.4, 0.9, 0.9, 0.9])
    lancer = b1.button("Traiter tous les dossiers", icon=":material/play_arrow:", type="primary", width="stretch")

    if lancer:
        with st.spinner("Exécution du pipeline sur le lot..."):
            st.session_state["pipeline_output"] = pipeline.run_pipeline(config_path)

    sortie = st.session_state.get("pipeline_output") or _charger_resultats_existants(outputs_dir)
    for col, nom, mime in [
        (b2, "resultats.csv", "text/csv"),
        (b3, "resultats.json", "application/json"),
        (b4, "rapport_global.txt", "text/plain"),
    ]:
        p = os.path.join(outputs_dir, nom)
        if os.path.isfile(p):
            with open(p, "rb") as f:
                col.download_button(nom, data=f.read(), file_name=nom, mime=mime, icon=":material/download:", width="stretch")

    if not sortie:
        st.caption("Cliquez sur **Traiter tous les dossiers** pour générer la synthèse.")
        return

    summary = sortie.get("summary") or {}
    results = sortie.get("results") or []
    by_status = summary.get("by_status") or {}
    issues_by_cat = summary.get("issues_by_category") or {}
    comparisons = summary.get("comparisons") or []

    total = summary.get("total", len(results))
    nb_ok = sum(1 for c in comparisons if c.get("match"))
    taux = f"{(nb_ok / total * 100):.1f} %" if total > 0 else "N/A"

    st.markdown(
        f"""
        <div class="kpi-grid">
            <div class="kpi-card"><div class="kpi-lbl">Total</div><div class="kpi-val" style="color:#0969da;">{total}</div></div>
            <div class="kpi-card"><div class="kpi-lbl">Cohérents</div><div class="kpi-val" style="color:{_COULEURS_STATUTS[COHERENT_SELON_REGLES]};">{by_status.get(COHERENT_SELON_REGLES, 0)}</div></div>
            <div class="kpi-card"><div class="kpi-lbl">À vérifier</div><div class="kpi-val" style="color:{_COULEURS_STATUTS[A_VERIFIER]};">{by_status.get(A_VERIFIER, 0)}</div></div>
            <div class="kpi-card"><div class="kpi-lbl">Non évaluables</div><div class="kpi-val" style="color:{_COULEURS_STATUTS[NON_EVALUABLE]};">{by_status.get(NON_EVALUABLE, 0)}</div></div>
            <div class="kpi-card"><div class="kpi-lbl">Rejetés</div><div class="kpi-val" style="color:{_COULEURS_STATUTS[REJETE]};">{by_status.get(REJETE, 0)}</div></div>
            <div class="kpi-card"><div class="kpi-lbl">Conformité</div><div class="kpi-val" style="color:#0969da;">{taux}</div></div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    g1, g2 = st.columns([1, 1], gap="medium")

    with g1:
        st.markdown('<div class="panel-head">Répartition par statut de vérification</div>', unsafe_allow_html=True)
        df_s = pd.DataFrame([{"Statut": s, "Dossiers": by_status.get(s, 0)} for s in _COULEURS_STATUTS])
        ch_s = (
            alt.Chart(df_s)
            .mark_arc(innerRadius=36, outerRadius=70)
            .encode(
                theta=alt.Theta("Dossiers:Q"),
                color=alt.Color(
                    "Statut:N",
                    scale=alt.Scale(domain=list(_COULEURS_STATUTS.keys()), range=list(_COULEURS_STATUTS.values())),
                    legend=alt.Legend(orient="bottom", columns=2, title=None, labelLimit=220),
                ),
                tooltip=["Statut", "Dossiers"],
            )
            .properties(height=245, padding={"top": 14, "bottom": 6, "left": 8, "right": 8})
            .configure_view(strokeWidth=0)
        )
        st.altair_chart(ch_s, width="stretch", theme="streamlit")

    with g2:
        st.markdown('<div class="panel-head">Problèmes détectés par catégorie</div>', unsafe_allow_html=True)
        if issues_by_cat:
            df_i = pd.DataFrame(
                [{"Catégorie": _LABELS_PROBLEMES.get(k, k), "Nombre": v} for k, v in issues_by_cat.items()]
            )
            ch_i = (
                alt.Chart(df_i)
                .mark_bar(color="#0969da", cornerRadiusTopRight=5, cornerRadiusBottomRight=5)
                .encode(
                    x=alt.X("Nombre:Q", title="Nombre de problèmes", axis=alt.Axis(tickMinStep=1, format="d")),
                    y=alt.Y("Catégorie:N", sort="-x", title=None, axis=alt.Axis(labelLimit=200)),
                    tooltip=["Catégorie", "Nombre"],
                )
                .properties(height=245, padding={"top": 14, "bottom": 6, "left": 8, "right": 14})
                .configure_view(strokeWidth=0)
            )
            st.altair_chart(ch_i, width="stretch", theme="streamlit")
        else:
            st.caption("Aucun problème détecté.")

    st.markdown('<div class="panel-head">Tableau complet des dossiers traités</div>', unsafe_allow_html=True)
    comp_map = {c.get("case_id"): c for c in comparisons}
    st.dataframe(
        [
            {
                "Dossier": r.get("case_id"),
                "Profil": _extraire_profil_resultat(r),
                "Statut obtenu": r.get("status"),
                "Statut attendu": comp_map.get(r.get("case_id"), {}).get("expected", "—"),
                "Conforme": "Oui" if comp_map.get(r.get("case_id"), {}).get("match") else "Non",
                "Source": (r.get("text_result") or {}).get("source", ""),
                "Erreurs": len(r.get("issues") or []),
            }
            for r in results
        ],
        width="stretch",
        hide_index=True,
        height=240,
    )


# ---------------------------------------------------------------------------
# Onglet 3 : E-mail HTML & Automatisation planifiée
# ---------------------------------------------------------------------------


def _onglet_email_html(config: dict) -> None:
    outputs_dir = common.resolve_path(config, "outputs_dir") if config else os.path.join(PROJECT_DIR, "outputs")
    sortie = st.session_state.get("pipeline_output") or _charger_resultats_existants(outputs_dir)
    summary = (sortie or {}).get("summary") or {"total": 0, "by_status": {}, "issues_by_category": {}, "comparisons": []}
    rapport_path = os.path.join(outputs_dir, "rapport_global.txt")
    auto_path = os.path.join(outputs_dir, "email_automation.json")

    sujet_defaut, html_defaut = _construire_email_html(summary, rapport_path)

    if "email_html_content" not in st.session_state:
        st.session_state["email_html_content"] = html_defaut

    e1, e2, e3, e4 = st.columns([1.2, 1.0, 1.3, 1.0])
    with e1:
        mode_vue = st.selectbox(
            "Format",
            options=["Aperçu HTML (par défaut)", "Modifier le code HTML"],
            label_visibility="collapsed",
        )
    with e2:
        if st.button("Regénérer HTML", icon=":material/refresh:", width="stretch"):
            st.session_state["email_html_content"] = html_defaut
    with e3:
        if st.button("Automatisation périodique", icon=":material/schedule:", type="primary", width="stretch"):
            st.session_state["show_automation"] = not st.session_state.get("show_automation", False)
    with e4:
        st.download_button(
            "Exporter .html",
            data=st.session_state["email_html_content"].encode("utf-8"),
            file_name="rapport_email.html",
            mime="text/html",
            icon=":material/download:",
            width="stretch",
        )

    if st.session_state.get("show_automation"):
        st.markdown('<div class="panel-head">Configuration de l\'envoi automatisé (HTML)</div>', unsafe_allow_html=True)
        a1, a2, a3, a4 = st.columns([1.3, 1.3, 0.9, 0.9])
        with a1:
            freq = st.selectbox("Fréquence d'envoi", options=list(_FREQUENCES_CRON.keys()), label_visibility="collapsed")
        with a2:
            destinataire = st.text_input(
                "Destinataire",
                value="rapport-pedagogique@exemple.local",
                label_visibility="collapsed",
                placeholder="destinataire@exemple.local",
            )
        with a3:
            if st.button("Activer", icon=":material/check_circle:", type="primary", width="stretch"):
                os.makedirs(outputs_dir, exist_ok=True)
                html_out = os.path.join(outputs_dir, "rapport_email.html")
                with open(html_out, "w", encoding="utf-8") as f:
                    f.write(st.session_state["email_html_content"])
                regle_auto = {
                    "enabled": True,
                    "format": "html",
                    "frequency_label": freq,
                    "cron": _FREQUENCES_CRON[freq],
                    "recipient": destinataire,
                    "subject": sujet_defaut,
                    "html_file": html_out,
                    "updated_at": datetime.datetime.now().isoformat(timespec="seconds"),
                    "disclaimer": DISCLAIMER,
                }
                with open(auto_path, "w", encoding="utf-8") as f:
                    json.dump(regle_auto, f, ensure_ascii=False, indent=2)
                st.toast(f"Automatisation enregistrée : {freq}", icon=":material/schedule:")
        with a4:
            if st.button("Désactiver", icon=":material/cancel:", width="stretch"):
                if os.path.isfile(auto_path):
                    os.remove(auto_path)
                    st.toast("Automatisation désactivée.", icon=":material/cancel:")

        if os.path.isfile(auto_path):
            with open(auto_path, "r", encoding="utf-8") as f:
                cfg_auto = json.load(f)
            st.caption(
                f"Planification active : **{cfg_auto.get('frequency_label')}** (`{cfg_auto.get('cron')}`) "
                f"→ `{cfg_auto.get('recipient')}` | Fichier prêt : `outputs/rapport_email.html`"
            )

    st.caption(f"Objet : **{sujet_defaut}**")
    if mode_vue == "Modifier le code HTML":
        st.session_state["email_html_content"] = st.text_area(
            "Code HTML",
            value=st.session_state["email_html_content"],
            height=360,
            label_visibility="collapsed",
        )
    else:
        st.iframe(st.session_state["email_html_content"], height=400)


# ---------------------------------------------------------------------------
# Onglet 4 : Tests & Configuration
# ---------------------------------------------------------------------------


def _onglet_tests(config: dict) -> None:
    t1, t2 = st.columns([1.0, 1.3], gap="medium")
    with t1:
        b1, b2 = st.columns(2)
        run_b = b1.button("Tests Dev B", icon=":material/science:", type="primary", width="stretch")
        run_all = b2.button("Tous les tests", icon=":material/checklist:", width="stretch")

        if run_b or run_all:
            cmd = [sys.executable, "-m", "pytest", "-v"]
            if run_b:
                cmd.append("tests/test_normalization_validation.py")
            with st.spinner("Exécution de pytest..."):
                proc = subprocess.run(cmd, cwd=PROJECT_DIR, capture_output=True, text=True)
            st.session_state["pytest_out"] = (proc.returncode, (proc.stdout or "") + "\n" + (proc.stderr or ""))

        if "pytest_out" in st.session_state:
            code, texte = st.session_state["pytest_out"]
            if code == 0:
                st.markdown('<div class="ok-row">Tests exécutés avec succès (PASSED).</div>', unsafe_allow_html=True)
            else:
                st.markdown(f'<div class="err-row">pytest terminé avec le code {code}.</div>', unsafe_allow_html=True)
            st.code(texte, language="text")
        else:
            st.caption("Lancez pytest pour vérifier les modules.")

    with t2:
        st.markdown('<div class="panel-head">Règles actives de la configuration</div>', unsafe_allow_html=True)
        regles = config.get("rules") or []
        if regles:
            st.dataframe(
                [
                    {
                        "rule_id": r.get("rule_id"),
                        "Catégorie": r.get("category"),
                        "Active": "Oui" if r.get("enabled") else "Non",
                        "Action": r.get("action"),
                    }
                    for r in regles
                ],
                width="stretch",
                hide_index=True,
                height=175,
            )
        champs = config.get("fields") or []
        if champs:
            st.markdown('<div class="panel-head">Catalogue de champs configurés</div>', unsafe_allow_html=True)
            st.dataframe(
                [
                    {
                        "field_id": f.get("field_id"),
                        "Dimension": f.get("dimension"),
                        "Unités": ", ".join(f.get("accepted_units") or []) or "—",
                    }
                    for f in champs
                ],
                width="stretch",
                hide_index=True,
                height=190,
            )


# ---------------------------------------------------------------------------
# Point d'entrée principal
# ---------------------------------------------------------------------------


def run_app() -> None:
    # Barre latérale regroupant tous les paramètres (anciennement dans le menu ⋮)
    with st.sidebar:
        st.markdown("#### Paramètres d'affichage")
        mode_theme = st.selectbox(
            "Thème de l'application",
            options=["Auto", "Clair", "Sombre"],
            index=0,
            help="Auto suit les préférences de votre navigateur / système.",
        )
        wide_mode = st.toggle("Mode large (Wide mode)", value=True)

        st.markdown("---")
        st.markdown("#### Configuration")
        configs = _configs_disponibles()
        config_choisie = st.selectbox("Fichier JSON", options=configs, index=0)
        config_path = os.path.join(PROJECT_DIR, config_choisie)
        config = common.load_config(config_path) if os.path.isfile(config_path) else {}

        st.caption(
            f"Champs : **{len(config.get('fields') or [])}** • "
            f"Unités : **{len(config.get('units') or [])}** • "
            f"Profils : **{len(config.get('profiles') or [])}** • "
            f"Règles : **{len(validation.load_rules(config))}**"
        )

        st.markdown("---")
        st.markdown("#### Actions")
        if st.button("Réexécuter (Rerun)", icon=":material/refresh:", width="stretch"):
            st.rerun()
        if st.button("Vider le cache (Clear cache)", icon=":material/delete_sweep:", width="stretch"):
            st.cache_data.clear()
            st.cache_resource.clear()
            for cle in ("pipeline_output", "last_scan_result", "last_scan_saved", "pytest_out", "email_html_content"):
                st.session_state.pop(cle, None)
            st.rerun()

        st.markdown("---")
        with st.expander("À propos (About)", expanded=False):
            st.markdown(
                "**Projet n° 9 — ENSET Mohammedia**\n\n"
                "Outil pédagogique de vérification de dossiers fictifs (OCR, normalisation, règles).\n\n"
                f"Mention obligatoire : *{DISCLAIMER}*"
            )

    _injecter_css(mode_theme=mode_theme, wide_mode=wide_mode)

    st.markdown(
        f'<div class="top-bar">'
        f'<span class="top-title">medical_diagnostic_demo — Scanner & Vérificateur</span>'
        f'<span class="top-disclaimer">{DISCLAIMER}</span>'
        f"</div>",
        unsafe_allow_html=True,
    )

    tab1, tab2, tab3, tab4 = st.tabs(
        [
            ":material/document_scanner: Scanner",
            ":material/dashboard: Lot complet",
            ":material/mail: E-mail HTML",
            ":material/science: Tests & Config",
        ]
    )

    with tab1:
        _onglet_scanner(config)
    with tab2:
        _onglet_lot(config_path, config)
    with tab3:
        _onglet_email_html(config)
    with tab4:
        _onglet_tests(config)


if __name__ == "__main__":
    run_app()
