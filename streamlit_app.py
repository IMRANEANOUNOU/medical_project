"""Interface web Streamlit — Scanner animé, 5 moteurs OCR, e-mail HTML automatisé,
paramètres regroupés dans la sidebar (Auto/Clair/Sombre, Wide mode, Rerun, Cache).

Fonctionne en parallèle avec le serveur FastAPI ``app.py`` et s'appuie sur le
pipeline unifié (``pipeline.analyze_images`` / ``pipeline.save_results``).

ATTENTION : « simulation pédagogique, sans usage diagnostique ».
Ce programme ne produit aucun diagnostic médical.
"""

from __future__ import annotations

import base64
import datetime
import json
import os
import re
import tempfile
import time

import altair as alt
import pandas as pd
import streamlit as st

import common
import documents
import extraction
import normalization
import pdf_report
import pipeline
import reporting
import storage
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


_THEMES_UI = {
    "Sombre": {
        "bg": "#121417",
        "sidebar": "#0d0f12",
        "card": "#1b1f24",
        "border": "#2d333b",
        "text": "#e6edf3",
        "muted": "#9aa4b2",
        "accent": "#58a6ff",
        "btn_primary": "#238636",
        "btn_primary_hover": "#2ea043",
        "btn_sec_bg": "#252a32",
        "btn_sec_hover": "#313844",
        "btn_sec_text": "#e6edf3",
        "tab_active": "#f78166",
        "input_bg": "#16191e",
    },
    "Clair": {
        "bg": "#f6f8fa",
        "sidebar": "#ffffff",
        "card": "#ffffff",
        "border": "#d0d7de",
        "text": "#1f2328",
        "muted": "#59636e",
        "accent": "#0969da",
        "btn_primary": "#1f883d",
        "btn_primary_hover": "#1a7f37",
        "btn_sec_bg": "#ffffff",
        "btn_sec_hover": "#eaeef2",
        "btn_sec_text": "#1f2328",
        "tab_active": "#fd8c73",
        "input_bg": "#ffffff",
    },
    "Bleu": {
        "bg": "#0b1320",
        "sidebar": "#070d17",
        "card": "#121d2f",
        "border": "#243652",
        "text": "#e6edf3",
        "muted": "#8da4c4",
        "accent": "#58a6ff",
        "btn_primary": "#1f6feb",
        "btn_primary_hover": "#388bfd",
        "btn_sec_bg": "#182740",
        "btn_sec_hover": "#213557",
        "btn_sec_text": "#dce8f8",
        "tab_active": "#58a6ff",
        "input_bg": "#0f1929",
    },
}


# ---------------------------------------------------------------------------
# CSS : 3 thèmes homogènes (Sombre / Clair / Bleu), sidebar compacte, 0 ⋮/Deploy
# ---------------------------------------------------------------------------


def _injecter_css(mode_theme: str = "Bleu", wide_mode: bool = True) -> None:
    max_w = "100%" if wide_mode else "980px"
    t = _THEMES_UI.get(mode_theme, _THEMES_UI["Bleu"])

    st.markdown(
        f"""
        <style>
        [data-testid="stAppDeployButton"],
        .stDeployButton,
        [data-testid="stMainMenu"],
        #MainMenu {{
            display: none !important;
        }}
        [data-testid="stHeader"] {{
            background: transparent !important;
            border-bottom: none !important;
            height: 2.1rem !important;
        }}
        .stApp, [data-testid="stAppViewContainer"] {{
            background-color: {t['bg']} !important;
            color: {t['text']} !important;
        }}
        .block-container {{
            padding-top: 1.0rem !important;
            padding-bottom: 0.75rem !important;
            padding-left: clamp(0.75rem, 2vw, 1.5rem) !important;
            padding-right: clamp(0.75rem, 2vw, 1.5rem) !important;
            max-width: {max_w} !important;
        }}

        /* Sidebar compacte et sans aucun chevauchement */
        [data-testid="stSidebar"] {{
            background-color: {t['sidebar']} !important;
            border-right: 1px solid {t['border']} !important;
        }}
        [data-testid="stSidebar"] > div:first-child {{
            padding-top: 0.75rem !important;
        }}
        [data-testid="stSidebar"] [data-testid="stVerticalBlock"] {{
            gap: 0.65rem !important;
        }}
        [data-testid="stSidebar"] [data-testid="stMarkdownContainer"],
        [data-testid="stSidebar"] [data-testid="stElementContainer"] {{
            margin-bottom: 0 !important;
            padding-bottom: 0 !important;
        }}
        .sb-section {{
            display: block;
            font-size: 0.72rem;
            font-weight: 700;
            text-transform: uppercase;
            letter-spacing: 0.05em;
            color: {t['muted']} !important;
            border-top: 1px solid {t['border']};
            padding: 0.55rem 0 0.25rem 0;
            margin: 0.15rem 0 0.25rem 0;
            line-height: 1.4;
        }}

        /* Texte global cohérent */
        .stApp p, .stApp label, .stApp h1, .stApp h2, .stApp h3, .stApp h4,
        [data-testid="stSidebar"] p, [data-testid="stSidebar"] label, [data-testid="stSidebar"] span {{
            color: {t['text']};
        }}

        /* Selectbox, popovers, inputs, uploader, expander 100% homogènes en Streamlit 1.69 */
        [data-testid="stSelectbox"] [data-baseweb="select"] > div,
        .stSelectbox [data-baseweb="select"] > div,
        [data-baseweb="popover"] > div,
        [role="listbox"],
        [role="option"],
        [data-baseweb="input"] > div,
        [data-baseweb="base-input"],
        textarea,
        [data-testid="stFileUploaderDropzone"] {{
            background-color: {t['input_bg']} !important;
            background: {t['input_bg']} !important;
            color: {t['text']} !important;
            border-color: {t['border']} !important;
        }}
        [data-testid="stSelectbox"] [data-baseweb="select"] > div > div {{
            background-color: transparent !important;
            background: transparent !important;
        }}
        [data-testid="stSelectbox"] [data-baseweb="select"] > div,
        [data-baseweb="input"] > div,
        textarea,
        [data-testid="stFileUploaderDropzone"] {{
            border: 1px solid {t['border']} !important;
            border-radius: 6px !important;
        }}
        [data-baseweb="select"] *,
        [role="option"] *,
        [data-baseweb="input"] input,
        textarea,
        [data-testid="stFileUploaderDropzone"] small,
        [data-testid="stFileUploaderDropzone"] span {{
            color: {t['text']} !important;
        }}
        [data-baseweb="select"] svg {{
            fill: {t['text']} !important;
            color: {t['text']} !important;
        }}

        /* Expander (À propos, etc.) */
        [data-testid="stExpander"],
        [data-testid="stExpander"] details,
        [data-testid="stExpander"] summary {{
            background-color: {t['card']} !important;
            color: {t['text']} !important;
            border-color: {t['border']} !important;
            border-radius: 6px !important;
        }}
        [data-testid="stExpander"] summary *,
        [data-testid="stExpander"] summary svg {{
            color: {t['text']} !important;
            fill: {t['text']} !important;
        }}

        /* Boutons (Streamlit 1.69 : stBaseButton-primary / secondary + Upload) */
        button[data-testid="stBaseButton-primary"],
        .stButton > button[kind="primary"] {{
            background-color: {t['btn_primary']} !important;
            color: #ffffff !important;
            border: 1px solid rgba(27, 31, 36, 0.15) !important;
            border-radius: 6px !important;
            font-weight: 600 !important;
        }}
        button[data-testid="stBaseButton-primary"] *,
        .stButton > button[kind="primary"] * {{
            color: #ffffff !important;
            fill: #ffffff !important;
        }}
        button[data-testid="stBaseButton-primary"]:hover,
        .stButton > button[kind="primary"]:hover {{
            background-color: {t['btn_primary_hover']} !important;
        }}

        button[data-testid="stBaseButton-secondary"],
        .stButton > button[kind="secondary"],
        .stDownloadButton > button,
        [data-testid="stFileUploaderDropzone"] button {{
            background-color: {t['btn_sec_bg']} !important;
            color: {t['btn_sec_text']} !important;
            border: 1px solid {t['border']} !important;
            border-radius: 6px !important;
            font-weight: 500 !important;
        }}
        button[data-testid="stBaseButton-secondary"] *,
        .stButton > button[kind="secondary"] *,
        .stDownloadButton > button *,
        [data-testid="stFileUploaderDropzone"] button * {{
            color: {t['btn_sec_text']} !important;
            fill: {t['btn_sec_text']} !important;
        }}
        button[data-testid="stBaseButton-secondary"]:hover,
        .stButton > button[kind="secondary"]:hover,
        .stDownloadButton > button:hover,
        [data-testid="stFileUploaderDropzone"] button:hover {{
            background-color: {t['btn_sec_hover']} !important;
        }}

        div[data-testid="stVerticalBlock"] > div {{
            gap: 0.45rem !important;
        }}
        .top-bar {{
            background-color: {t['card']};
            border: 1px solid {t['border']};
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
            color: {t['text']};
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
        .stTabs [data-baseweb="tab-list"] {{
            gap: 6px;
            border-bottom: 1px solid {t['border']};
            margin-bottom: 0.4rem;
            flex-wrap: wrap;
        }}
        .stTabs [data-baseweb="tab"] {{
            color: {t['muted']} !important;
            padding: 0.35rem 0.85rem !important;
            font-size: 0.87rem !important;
            font-weight: 600 !important;
        }}
        .stTabs [aria-selected="true"] {{
            color: {t['text']} !important;
            border-bottom: 2px solid {t['tab_active']} !important;
        }}
        .panel-head {{
            font-size: 0.76rem;
            font-weight: 700;
            color: {t['muted']};
            text-transform: uppercase;
            letter-spacing: 0.05em;
            border-bottom: 1px solid {t['border']};
            padding-bottom: 0.22rem;
            margin-top: 0.15rem;
            margin-bottom: 0.35rem;
        }}
        .kpi-grid {{
            display: grid;
            grid-template-columns: repeat(auto-fit, minmax(130px, 1fr));
            gap: 0.6rem;
            margin: 0.2rem 0 0.45rem 0;
        }}
        .kpi-card {{
            background: {t['card']};
            border: 1px solid {t['border']};
            border-radius: 8px;
            padding: 0.6rem 0.75rem;
            text-align: center;
        }}
        .kpi-lbl {{
            font-size: 0.7rem;
            color: {t['muted']};
            text-transform: uppercase;
            font-weight: 600;
            letter-spacing: 0.04em;
        }}
        .kpi-val {{
            font-size: clamp(1.15rem, 1.7vw, 1.5rem);
            font-weight: 700;
            margin-top: 0.12rem;
        }}
        .scanner-box {{
            position: relative;
            background-color: {t['card']};
            border: 1px solid {t['border']};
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
            border-color: {t['accent']};
            box-shadow: 0 0 18px rgba(88, 166, 255, 0.28);
        }}
        .scan-line {{
            position: absolute;
            left: 0;
            right: 0;
            height: 3px;
            background: linear-gradient(90deg, transparent, {t['accent']}, {t['accent']}, transparent);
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
            background: {t['bg']};
            border: 1px solid {t['accent']};
            color: {t['accent']};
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
        .err-scroll {{
            max-height: clamp(90px, 16vh, 180px);
            overflow-y: auto;
            padding-right: 4px;
        }}
        .err-row {{
            background: rgba(207, 34, 46, 0.12);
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
        .zoom-frame {{
            background-color: {t['card']};
            border: 1px solid {t['border']};
            border-radius: 8px;
            height: clamp(340px, 60vh, 650px);
            overflow: auto;
            padding: 8px;
            text-align: center;
        }}
        .field-err-banner {{
            background: rgba(207, 34, 46, 0.12);
            border-left: 4px solid #cf222e;
            border-radius: 4px;
            padding: 0.2rem 0.55rem;
            margin-bottom: 0.2rem;
            color: #cf222e !important;
            font-size: 0.78rem;
            font-weight: 600;
        }}
        .field-ok-label {{
            font-size: 0.78rem;
            font-weight: 600;
            color: {t['muted']};
            margin-bottom: 0.15rem;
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


def _extraire_profil_resultat(case_result: dict) -> str:
    if case_result.get("profile_id"):
        return str(case_result["profile_id"])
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
            f"Aperçu image indisponible ({legende})"
            "</div>"
        )
    return f'<div class="{classe}">{effet}{contenu}</div>'


def _ocr_tableau_ameliore(chemin_image: str) -> str:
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
    return extraction.match_fields(candidats, label_index) if candidats else []


def _lister_images_locales(config: dict) -> list[str]:
    inbox = os.path.join(PROJECT_DIR, "data", "images", "inbox")
    exts = (config.get("images") or {}).get("extensions") or [".jpg", ".jpeg", ".png"]
    if not os.path.isdir(inbox):
        return []
    return documents.list_image_files(inbox, exts)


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


def _generer_pdf_temporaire(analysis: dict, config: dict, prefixe_nom: str = "rapport_OCR") -> dict:
    """Compile le rapport LaTeX dans un dossier temporaire puis le supprime du disque.

    Retourne ``{"bytes": bytes|None, "filename": str, "info": dict}`` et ne lève
    jamais d'exception : un échec LaTeX n'empêche pas l'affichage de l'OCR.
    """
    horodatage = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    nom_fichier = f"{prefixe_nom}_{horodatage}.pdf"
    info = {"generated": False, "pages": None, "engine": None, "errors": [], "warnings": []}
    pdf_bytes = None
    try:
        with tempfile.TemporaryDirectory(prefix="ocr_pdf_streamlit_") as dossier_pdf:
            chemin_pdf = os.path.join(dossier_pdf, "rapport.pdf")
            res_pdf = pdf_report.generer_pdf_rapport(analysis, chemin_pdf, config=config)
            info["warnings"] = list(res_pdf.get("warnings") or [])
            info["errors"] = list(res_pdf.get("errors") or [])
            info["pages"] = res_pdf.get("pages")
            info["engine"] = res_pdf.get("engine")
            if res_pdf.get("success") and os.path.isfile(chemin_pdf):
                with open(chemin_pdf, "rb") as f_pdf:
                    pdf_bytes = f_pdf.read()
                info["generated"] = True
    except Exception as exc:  # pragma: no cover - garde-fou interface
        info["errors"].append(f"Erreur inattendue PDF : {type(exc).__name__} : {exc}")
    return {"bytes": pdf_bytes, "filename": nom_fichier, "info": info}


def _construire_email_html(summary: dict, rapport_path: str) -> tuple[str, str]:
    by_status = summary.get("by_status") or {}
    issues_by_cat = summary.get("issues_by_category") or {}
    total = summary.get("total", 0)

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
      <p style="margin-top:0;font-size:14px;">Bonjour,<br/>Voici le récapitulatif du lot traité (<strong>{total} dossiers</strong>).</p>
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
# Onglet 1 : Scanner interactif (Images locales ou upload + 5 moteurs OCR)
# ---------------------------------------------------------------------------


def _onglet_scanner(config: dict) -> None:
    images_locales = _lister_images_locales(config)
    col_gauche, col_droite = st.columns([0.95, 1.45], gap="large")

    selected_path = None
    uploaded_file = None

    with col_gauche:
        s1, s2 = st.columns([1.05, 1.95])
        with s1:
            opts_src = ["Importer image", "Images locales"] if images_locales else ["Importer image"]
            source_mode = st.selectbox("Source", options=opts_src, label_visibility="collapsed")
        with s2:
            if source_mode == "Images locales" and images_locales:
                img_map = {os.path.basename(p): p for p in images_locales}
                nom_choisi = st.selectbox("Image locale", options=list(img_map.keys()), label_visibility="collapsed")
                selected_path = img_map[nom_choisi]
            else:
                uploaded_file = st.file_uploader(
                    "Image",
                    type=["jpg", "jpeg", "png", "webp"],
                    label_visibility="collapsed",
                )

        img_data_uri = None
        legende_doc = ""
        if selected_path is not None:
            img_data_uri = _image_vers_base64(selected_path)
            legende_doc = os.path.basename(selected_path)
        elif uploaded_file is not None:
            b64 = base64.b64encode(uploaded_file.getvalue()).decode("ascii")
            ext = os.path.splitext(uploaded_file.name)[1].lower().lstrip(".")
            mime = "jpeg" if ext in ("jpg", "jpeg") else (ext or "png")
            img_data_uri = f"data:image/{mime};base64,{b64}"
            legende_doc = uploaded_file.name

        scanner_slot = st.empty()
        scanner_slot.markdown(
            _rendre_cadre_scanner(img_data_uri, scanning=False, legende=legende_doc),
            unsafe_allow_html=True,
        )

    with col_droite:
        profiles_list = [p for p in (config.get("profiles") or []) if isinstance(p, dict) and p.get("profile_id")]
        profiles_req_map = {p["profile_id"]: list(p.get("required_fields") or []) for p in profiles_list}
        profile_options = [""] + list(profiles_req_map.keys())

        p1, p2 = st.columns([1.2, 1.8])
        with p1:
            profil_choisi = st.selectbox(
                "Type d'examen (avant scan)",
                options=profile_options,
                index=0,
                format_func=lambda p: "Auto / Aucun profil" if not p else p,
            )
        with p2:
            if profil_choisi and profiles_req_map.get(profil_choisi):
                requis_txt = ", ".join(f"`{f}`" for f in profiles_req_map[profil_choisi])
                st.caption(f"**Champs obligatoires vérifiés pour `{profil_choisi}` :** {requis_txt}")
            else:
                st.caption("**Auto-détection** (ou aucun champ obligatoire si le document n'indique pas de profil).")

        providers = ["tesseract", "ocr_space", "gemini", "mistral", "openai"]
        default_prov = (config.get("ocr") or {}).get("provider", "tesseract")
        idx_prov = providers.index(default_prov) if default_prov in providers else 0

        c1, c2 = st.columns([1.8, 1.0])
        with c1:
            provider = st.selectbox("Moteur OCR", options=providers, index=idx_prov, label_visibility="collapsed")
        with c2:
            lancer_scan = st.button("Scanner", icon=":material/document_scanner:", type="primary", width="stretch")

        if lancer_scan:
            scanner_slot.markdown(
                _rendre_cadre_scanner(img_data_uri, scanning=True, legende=legende_doc),
                unsafe_allow_html=True,
            )

            t0 = time.monotonic()
            res = None
            img_bytes_scan = None
            img_name_scan = None
            img_path_scan = None

            if selected_path is not None:
                img_path_scan = selected_path
                analysis = pipeline.analyze_images(
                    [selected_path],
                    config,
                    profile_id=profil_choisi or None,
                    ocr_provider=provider,
                )
                res = (analysis.get("results") or [None])[0]
            elif uploaded_file is not None:
                img_bytes_scan = uploaded_file.getvalue()
                img_name_scan = uploaded_file.name
                with tempfile.TemporaryDirectory() as tmp_dir:
                    ext = os.path.splitext(uploaded_file.name)[1].lower() or ".jpg"
                    img_p = os.path.join(tmp_dir, f"{os.path.splitext(uploaded_file.name)[0]}{ext}")
                    with open(img_p, "wb") as f:
                        f.write(img_bytes_scan)
                    analysis = pipeline.analyze_images(
                        [{"image_path": img_p, "image_name": uploaded_file.name}],
                        config,
                        profile_id=profil_choisi or None,
                        ocr_provider=provider,
                    )
                    res = (analysis.get("results") or [None])[0]

                    # Repli lecture tabulaire agrandie (2x) pour les bilans en 4 colonnes sans ":"
                    if res is not None:
                        nb_reconnus = sum(1 for f in (res.get("extracted_fields") or []) if f.get("field_id"))
                        if nb_reconnus == 0 and provider == "tesseract":
                            catalogue = normalization.load_field_catalog(config)
                            label_index = normalization.build_label_index(catalogue)
                            rules = validation.load_rules(config)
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
                                    config.get("units") or [],
                                    config.get("conversions") or [],
                                )
                                res["profile_id"] = profil_choisi or res.get("profile_id")
                                res = validation.validate_case(res, rules)
            else:
                scanner_slot.markdown(
                    _rendre_cadre_scanner(img_data_uri, scanning=False, legende=legende_doc),
                    unsafe_allow_html=True,
                )
                st.warning("Sélectionnez une image locale ou importez un fichier.")
                return

            ecoule = time.monotonic() - t0
            if ecoule < 0.6:
                time.sleep(0.6 - ecoule)

            scanner_slot.markdown(
                _rendre_cadre_scanner(img_data_uri, scanning=False, legende=legende_doc),
                unsafe_allow_html=True,
            )

            # Aucune sauvegarde automatique : l'utilisateur choisira ensuite de sauvegarder ou non
            st.session_state["last_scan_result"] = res
            st.session_state["last_scan_meta"] = {
                "image_path": img_path_scan,
                "image_bytes": img_bytes_scan,
                "image_filename": img_name_scan,
                "profile_id": profil_choisi or (res.get("profile_id") if res else ""),
            }
            st.session_state["last_scan_saved"] = None
            if res is not None:
                pack_pdf = _generer_pdf_temporaire(
                    {"results": [res], "summary": pipeline.build_summary([res])},
                    config,
                    prefixe_nom="rapport_OCR",
                )
            else:
                pack_pdf = {"bytes": None, "filename": "rapport_OCR.pdf", "info": {"errors": []}}
            st.session_state["last_scan_pdf"] = pack_pdf

        res = st.session_state.get("last_scan_result")
        saved_entry = st.session_state.get("last_scan_saved")
        scan_meta = st.session_state.get("last_scan_meta") or {}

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

            res_col1, res_col2 = st.columns([1.7, 1.1])
            with res_col1:
                info_meta = f"Dossier `{cid_res}` | Source `{tr.get('source', 'unknown')}`"
                st.markdown(
                    f"{_html_statut(statut)} &nbsp; "
                    f"<span style='font-size:0.82rem;opacity:0.75;'>{info_meta}</span>",
                    unsafe_allow_html=True,
                )
            with res_col2:
                if saved_entry is None:
                    dest_label = "Vérifiés" if statut == COHERENT_SELON_REGLES else "À vérifier"
                    if st.button(
                        f"Sauvegarder ({dest_label})",
                        icon=":material/save:",
                        type="primary",
                        width="stretch",
                        key="btn_save_after_scan",
                    ):
                        saved_entry = storage.save_complete_case(
                            res,
                            config=config,
                            image_path=scan_meta.get("image_path"),
                            image_bytes=scan_meta.get("image_bytes"),
                            image_filename=scan_meta.get("image_filename"),
                            profile_id=scan_meta.get("profile_id"),
                        )
                        st.session_state["last_scan_saved"] = saved_entry
                        st.rerun()
                else:
                    dest = "Vérifiés" if saved_entry.get("bucket") == storage.BUCKET_VERIFIES else "À vérifier"
                    st.markdown(
                        f'<div class="ok-row">Sauvegardé dans « {dest} » (`{saved_entry.get("save_id")}`)</div>',
                        unsafe_allow_html=True,
                    )

            pack_pdf = st.session_state.get("last_scan_pdf") or {}
            pdf_bytes_scan = pack_pdf.get("bytes")
            pdf_info_scan = pack_pdf.get("info") or {}
            if pdf_bytes_scan:
                col_dl_pdf, col_info_pdf = st.columns([1.15, 1.65])
                with col_dl_pdf:
                    st.download_button(
                        "Rapport PDF (LaTeX)",
                        data=pdf_bytes_scan,
                        file_name=pack_pdf.get("filename") or "rapport_OCR.pdf",
                        mime="application/pdf",
                        icon=":material/picture_as_pdf:",
                        width="stretch",
                        key="dl_pdf_after_scan",
                    )
                with col_info_pdf:
                    st.caption(
                        f"PDF d'une page ({pdf_info_scan.get('pages') or 1} p., moteur `{pdf_info_scan.get('engine')}`) "
                        "généré depuis `doc.tex` — simulation pédagogique, sans usage diagnostique."
                    )
            elif pdf_info_scan.get("errors"):
                st.caption(f"PDF LaTeX non généré : {pdf_info_scan['errors'][0]}")
                for avert in pdf_info_scan.get("warnings") or []:
                    st.caption(f"Avertissement LaTeX : {avert}")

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
# Onglet 2 : Lot complet (Images locales dans data/images/inbox/)
# ---------------------------------------------------------------------------


def _peupler_sauvegardes_depuis_analysis(analysis: dict, config: dict, images_map: dict[str, str] | None = None) -> int:
    """Remplit les sections ``verifies/`` et ``a_verifier/`` à partir d'un lot analysé (sans doublon)."""
    deja_ids = {s.get("case_id") for s in storage.list_saved_cases(config)}
    images_map = images_map or {}
    ajoutes = 0
    for res in analysis.get("results") or []:
        cid = res.get("case_id") or ""
        if not cid or cid in deja_ids:
            continue
        img_p = images_map.get(cid)
        storage.save_complete_case(
            res,
            config=config,
            image_path=img_p,
            profile_id=_extraire_profil_resultat(res) if _extraire_profil_resultat(res) != "sans_profil" else "",
        )
        deja_ids.add(cid)
        ajoutes += 1
    return ajoutes


def _executer_data_test(config: dict, peupler_archives: bool = True) -> dict:
    """Exécute le scanner sur toutes les images de test et remplit Dashboard + Vérification + Vérifiés."""
    images_locales = _lister_images_locales(config)
    if images_locales:
        analysis = pipeline.analyze_images(images_locales, config)
        pipeline.save_results(analysis, config)
        if peupler_archives:
            img_map = {
                os.path.splitext(os.path.basename(p))[0]: p
                for p in images_locales
            }
            _peupler_sauvegardes_depuis_analysis(analysis, config, img_map)
        return analysis

    # Repli intégré (8 cas couvrant les 4 statuts) si data/images/inbox est vide
    cas_secours = [
        ("TEST_01_OK", "bilan_general", "Profil : bilan_general\nTempérature : 98.6 F\nPoids : 72000 g\nTaille : 1.76 m\nFréquence cardiaque : 74 bpm\n"),
        ("TEST_02_OK", "bilan_sanguin", "Profil : bilan_sanguin\nGlycémie : 105 mg/dL\nHémoglobine : 14.2 g/dL\nCholestérol : 185 mg/dL\nÀ jeun : Oui\n"),
        ("TEST_03_MANQUANT", "bilan_general", "Profil : bilan_general\nTempérature : 37.2 C\nTaille : 170 cm\nFréquence cardiaque : 76 bpm\n"),
        ("TEST_04_UNITE", "bilan_sanguin", "Profil : bilan_sanguin\nGlycémie : 1.15 xyz\nHémoglobine : 14.0 g/dL\nCholestérol : 1.80 g/L\n"),
        ("TEST_05_CONTRA", "bilan_general", "Profil : bilan_general\nTempérature : 37.0 C\nTempérature : 39.8 C\nPoids : 70 kg\nTaille : 175 cm\nFréquence cardiaque : 78 bpm\n"),
        ("TEST_06_IMPOSSIBLE", "bilan_cardio", "Profil : bilan_cardio\nPression systolique : 120 mmHg\nPression diastolique : 78 mmHg\nFréquence cardiaque : 72 bpm\nSpO2 : 145 %\n"),
        ("TEST_07_VIDE", "", ""),
    ]
    catalogue = normalization.load_field_catalog(config)
    label_index = normalization.build_label_index(catalogue)
    units = config.get("units") or []
    conversions = config.get("conversions") or []
    rules = validation.load_rules(config)

    results = []
    for cid, prof, texte in cas_secours:
        tr = {"text": texte, "success": bool(texte.strip()), "source": "data_test", "warnings": [], "errors": []}
        extraits = extraction.match_fields(extraction.parse_text(texte), label_index) if texte.strip() else []
        normalises = normalization.normalize_fields(extraits, units, conversions)
        res = validation.validate_case(
            {
                "case_id": cid,
                "profile_id": prof,
                "text_result": tr,
                "extracted_fields": extraits,
                "normalized_fields": normalises,
                "issues": [],
                "rule_traces": [],
                "status": "",
                "warnings": [],
            },
            rules,
        )
        results.append(res)

    results.append(
        {
            "case_id": "TEST_08_CORROMPU",
            "profile_id": "fiche_traumatisme",
            "text_result": {"text": "", "success": False, "source": "data_test", "warnings": [], "errors": ["Image corrompue ou illisible"]},
            "extracted_fields": [],
            "normalized_fields": [],
            "issues": [],
            "rule_traces": [],
            "status": REJETE,
            "warnings": ["Image corrompue ou illisible"],
        }
    )

    analysis = {"results": results, "summary": pipeline.build_summary(results)}
    pipeline.save_results(analysis, config)
    if peupler_archives:
        _peupler_sauvegardes_depuis_analysis(analysis, config)
    return analysis


def _onglet_lot(config: dict) -> None:
    outputs_dir = common.resolve_path(config, "outputs_dir") if config else os.path.join(PROJECT_DIR, "outputs")
    images_locales = _lister_images_locales(config)

    b0, b1, b2, b3, b4 = st.columns([1.15, 1.25, 0.85, 0.85, 0.95])
    lancer_test = b0.button(
        "Data Test",
        icon=":material/science:",
        type="primary",
        width="stretch",
        help="Lance le test sur les données existantes et extrait toutes les métriques du tableau de bord.",
    )
    lancer_lot = b1.button(
        f"Lot local ({len(images_locales)})",
        icon=":material/play_arrow:",
        width="stretch",
        disabled=not images_locales,
    )

    if lancer_test:
        with st.spinner("Exécution de Data Test et extraction du tableau de bord..."):
            st.session_state["pipeline_output"] = _executer_data_test(config)
            st.toast("Data Test terminé — tableau de bord mis à jour !", icon=":material/check_circle:")
        st.session_state.pop("lot_pdf_cache", None)
    elif lancer_lot and images_locales:
        with st.spinner("Analyse complète du lot en cours..."):
            analysis = pipeline.analyze_images(images_locales, config)
            pipeline.save_results(analysis, config)
            st.session_state["pipeline_output"] = analysis
        st.session_state.pop("lot_pdf_cache", None)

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

    if sortie:
        pdf_cache = st.session_state.get("lot_pdf_cache")
        if pdf_cache is None:
            chemin_rapport_pdf = os.path.join(outputs_dir, "rapport.pdf")
            if os.path.isfile(chemin_rapport_pdf):
                with open(chemin_rapport_pdf, "rb") as f_pdf:
                    pdf_cache = {"bytes": f_pdf.read(), "filename": "rapport.pdf", "info": {}}
            else:
                pdf_cache = _generer_pdf_temporaire(sortie, config, prefixe_nom="rapport")
            st.session_state["lot_pdf_cache"] = pdf_cache
        if pdf_cache.get("bytes"):
            st.download_button(
                "Télécharger rapport.pdf (LaTeX, 1 page)",
                data=pdf_cache["bytes"],
                file_name=pdf_cache.get("filename") or "rapport.pdf",
                mime="application/pdf",
                icon=":material/picture_as_pdf:",
                key="dl_pdf_lot",
            )

    if not sortie:
        st.caption("Cliquez sur **Traiter le lot** pour analyser les images locales et générer la synthèse.")
        return

    summary = sortie.get("summary") or {}
    results = sortie.get("results") or []
    by_status = summary.get("by_status") or {}
    issues_by_cat = summary.get("issues_by_category") or {}
    total = summary.get("total", len(results))

    st.markdown(
        f"""
        <div class="kpi-grid">
            <div class="kpi-card"><div class="kpi-lbl">Total</div><div class="kpi-val" style="color:#0969da;">{total}</div></div>
            <div class="kpi-card"><div class="kpi-lbl">Cohérents</div><div class="kpi-val" style="color:{_COULEURS_STATUTS[COHERENT_SELON_REGLES]};">{by_status.get(COHERENT_SELON_REGLES, 0)}</div></div>
            <div class="kpi-card"><div class="kpi-lbl">À vérifier</div><div class="kpi-val" style="color:{_COULEURS_STATUTS[A_VERIFIER]};">{by_status.get(A_VERIFIER, 0)}</div></div>
            <div class="kpi-card"><div class="kpi-lbl">Non évaluables</div><div class="kpi-val" style="color:{_COULEURS_STATUTS[NON_EVALUABLE]};">{by_status.get(NON_EVALUABLE, 0)}</div></div>
            <div class="kpi-card"><div class="kpi-lbl">Rejetés</div><div class="kpi-val" style="color:{_COULEURS_STATUTS[REJETE]};">{by_status.get(REJETE, 0)}</div></div>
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
    st.dataframe(
        [
            {
                "Dossier": r.get("case_id"),
                "Profil": _extraire_profil_resultat(r),
                "Statut obtenu": r.get("status"),
                "Source": (r.get("text_result") or {}).get("source", ""),
                "Champs": len(r.get("extracted_fields") or []),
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
    summary = (sortie or {}).get("summary") or {"total": 0, "by_status": {}, "issues_by_category": {}}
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
# Onglet 4 : Configuration (Catalogue, Unités, Règles)
# ---------------------------------------------------------------------------


def _onglet_config(config: dict) -> None:
    t1, t2 = st.columns([1.0, 1.3], gap="medium")
    with t1:
        st.markdown('<div class="panel-head">Règles actives</div>', unsafe_allow_html=True)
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
        st.markdown('<div class="panel-head">Profils d\'examen</div>', unsafe_allow_html=True)
        profs = config.get("profiles") or []
        if profs:
            st.dataframe(
                [
                    {
                        "Profil": p.get("profile_id"),
                        "Champs obligatoires": ", ".join(p.get("required_fields") or []),
                    }
                    for p in profs
                ],
                width="stretch",
                hide_index=True,
                height=190,
            )

    with t2:
        st.markdown('<div class="panel-head">Catalogue de champs (FR / EN)</div>', unsafe_allow_html=True)
        champs = config.get("fields") or []
        if champs:
            st.dataframe(
                [
                    {
                        "field_id": f.get("field_id"),
                        "Dimension": f.get("dimension"),
                        "Unités": ", ".join(f.get("accepted_units") or []) or "—",
                        "Synonymes": ", ".join((f.get("labels") or [])[:2] + (f.get("synonyms") or [])[:2]),
                    }
                    for f in champs
                ],
                width="stretch",
                hide_index=True,
                height=395,
            )


# ---------------------------------------------------------------------------
# Onglet 2 : Vérification (À vérifier) — Tableau cliquable, Zoom, Inputs en rouge
# ---------------------------------------------------------------------------


def _initialiser_brouillon_champs(paquet: dict, config: dict) -> list[dict]:
    """Prépare la liste éditable des champs : champs extraits + champs obligatoires manquants."""
    champs_init: list[dict] = []
    presents: set[str] = set()

    for ch in paquet.get("extracted_fields") or []:
        fid = ch.get("field_id") or ""
        if fid:
            presents.add(fid)
        champs_init.append(
            {
                "label": ch.get("label") or fid or "Champ",
                "field_id": fid,
                "value": str(ch.get("value")) if ch.get("value") is not None else "",
                "unit": str(ch.get("unit") or ""),
                "source": ch.get("source") or "",
            }
        )

    # Ajouter automatiquement des lignes vides pour les champs obligatoires manquants
    profil = (paquet.get("profile_id") or "").strip()
    champs_cfg_map = {f.get("field_id"): f for f in (config.get("fields") or []) if isinstance(f, dict)}
    for p in config.get("profiles") or []:
        if isinstance(p, dict) and p.get("profile_id") == profil:
            for req_fid in p.get("required_fields") or []:
                if req_fid not in presents:
                    fdef = champs_cfg_map.get(req_fid) or {}
                    label_def = (fdef.get("labels") or [req_fid])[0]
                    unite_def = fdef.get("target_unit") or ((fdef.get("accepted_units") or [""])[0])
                    champs_init.append(
                        {
                            "label": label_def,
                            "field_id": req_fid,
                            "value": "",
                            "unit": unite_def,
                            "source": "",
                        }
                    )
            break

    return champs_init


def _onglet_verification(config: dict) -> None:
    a_verifier = storage.list_saved_cases(config, bucket=storage.BUCKET_A_VERIFIER)
    active_id = st.session_state.get("verif_selected_id")

    # Si l'élément sélectionné a été supprimé ou déplacé, revenir au tableau
    if active_id and not any(s.get("save_id") == active_id for s in a_verifier):
        st.session_state.pop("verif_selected_id", None)
        active_id = None

    # Vue 1 : Tableau des éléments à vérifier (clic sur une ligne pour entrer)
    if not active_id:
        st.markdown('<div class="panel-head">Dossiers à vérifier — cliquez sur une ligne pour ouvrir</div>', unsafe_allow_html=True)
        if not a_verifier:
            st.markdown('<div class="ok-row">Aucun dossier en attente de vérification.</div>', unsafe_allow_html=True)
            return

        df_av = pd.DataFrame(
            [
                {
                    "Dossier": s.get("case_id"),
                    "Date d'ajout": s.get("added_at") or s.get("saved_at") or "",
                    "Profil": s.get("profile_id") or "auto",
                    "Statut": s.get("status"),
                    "Erreurs": s.get("nb_issues", 0),
                    "Source": s.get("ocr_source") or "",
                }
                for s in a_verifier
            ]
        )
        selection = st.dataframe(
            df_av,
            width="stretch",
            hide_index=True,
            on_select="rerun",
            selection_mode="single-row",
            height=340,
            key="table_a_verifier",
        )
        lignes_sel = selection.selection.rows if selection and selection.selection else []
        if lignes_sel:
            st.session_state["verif_selected_id"] = a_verifier[lignes_sel[0]]["save_id"]
            st.rerun()
        return

    # Vue 2 : Détail d'un élément à vérifier (Gauche: Image + Zoom | Droite: Inputs en rouge + Vérifier -> Sauvegarder)
    paquet = storage.load_saved_case(active_id, config)
    if not paquet:
        st.session_state.pop("verif_selected_id", None)
        st.rerun()
        return

    bar1, bar2, bar3 = st.columns([0.9, 2.2, 0.9])
    with bar1:
        if st.button("Retour au tableau", icon=":material/arrow_back:", width="stretch"):
            st.session_state.pop("verif_selected_id", None)
            st.session_state.pop(f"verif_preview_{active_id}", None)
            st.rerun()
    with bar2:
        st.caption(
            f"Dossier : **`{paquet.get('case_id')}`** | Ajouté le `{paquet.get('added_at')}` | "
            f"Profil : `{paquet.get('profile_id') or 'auto'}`"
        )
    with bar3:
        if st.button("Supprimer", icon=":material/delete:", width="stretch", key=f"del_verif_{active_id}"):
            storage.delete_saved_case(active_id, config)
            st.session_state.pop("verif_selected_id", None)
            st.rerun()

    draft_key = f"verif_draft_{active_id}"
    preview_key = f"verif_preview_{active_id}"
    if draft_key not in st.session_state:
        st.session_state[draft_key] = _initialiser_brouillon_champs(paquet, config)
    if preview_key not in st.session_state:
        st.session_state[preview_key] = storage.preview_verification(paquet, st.session_state[draft_key], config)

    preview = st.session_state[preview_key]
    issues = preview.get("issues") or []

    # Associer les erreurs par field_id pour colorer les champs en rouge
    erreurs_par_fid: dict[str, list[str]] = {}
    erreurs_generales: list[str] = []
    for pb in issues:
        fid_pb = pb.get("field_id")
        msg_pb = f"[{pb.get('code')}] {pb.get('message')}"
        if fid_pb:
            erreurs_par_fid.setdefault(fid_pb, []).append(msg_pb)
        else:
            erreurs_generales.append(msg_pb)

    col_g, col_d = st.columns([1.0, 1.4], gap="large")

    # Côté gauche : Image + Zoom
    with col_g:
        zoom_pct = st.slider("Zoom sur l'image (%)", min_value=100, max_value=250, value=100, step=25, key=f"zoom_{active_id}")
        dossier_abs = storage.get_save_folder(active_id, config) or ""
        img_name = paquet.get("image_file")
        img_uri = _image_vers_base64(os.path.join(dossier_abs, img_name)) if img_name else None
        if img_uri:
            st.markdown(
                f'<div class="zoom-frame">'
                f'<img src="{img_uri}" style="width:{zoom_pct}%; max-width:none; border-radius:4px;" />'
                f"</div>",
                unsafe_allow_html=True,
            )
        else:
            st.info("Aucune image associée à ce dossier.")

    # Côté droit : Inputs éditables (champs en erreur mis en rouge) + Ajouter un champ + Vérifier -> Sauvegarder
    with col_d:
        st.markdown('<div class="panel-head">Champs extraits et obligatoires (modifiables)</div>', unsafe_allow_html=True)

        for err_g in erreurs_generales:
            st.markdown(f'<div class="err-row">{err_g}</div>', unsafe_allow_html=True)

        draft = st.session_state[draft_key]
        nouveaux_champs: list[dict] = []

        for idx, ch in enumerate(draft):
            fid = ch.get("field_id") or ""
            label = ch.get("label") or fid or f"Champ {idx + 1}"
            errs_champ = erreurs_par_fid.get(fid, [])

            if errs_champ:
                st.markdown(
                    f'<div class="field-err-banner">{label} (`{fid}`) — {" | ".join(errs_champ)}</div>',
                    unsafe_allow_html=True,
                )
            else:
                st.markdown(
                    f'<div class="field-ok-label">{label} {f"({fid})" if fid else ""}</div>',
                    unsafe_allow_html=True,
                )

            ic1, ic2 = st.columns([1.4, 0.9])
            with ic1:
                v_new = st.text_input(
                    f"Valeur {idx}",
                    value=ch.get("value") or "",
                    placeholder="Saisir la valeur...",
                    label_visibility="collapsed",
                    key=f"v_{active_id}_{idx}",
                )
            with ic2:
                u_new = st.text_input(
                    f"Unité {idx}",
                    value=ch.get("unit") or "",
                    placeholder="Unité",
                    label_visibility="collapsed",
                    key=f"u_{active_id}_{idx}",
                )
            nouveaux_champs.append(
                {
                    "label": label,
                    "field_id": fid,
                    "value": v_new,
                    "unit": u_new,
                    "source": ch.get("source") or "",
                }
            )

        # Ajouter un nouveau champ manuellement
        with st.expander("Ajouter un champ supplémentaire", expanded=False):
            champs_cfg = config.get("fields") or []
            fids_cfg = [f.get("field_id") for f in champs_cfg if isinstance(f, dict) and f.get("field_id")]
            a1, a2, a3, a4 = st.columns([1.2, 0.9, 0.8, 0.8])
            with a1:
                add_fid = st.selectbox("Champ", options=fids_cfg, label_visibility="collapsed", key=f"add_fid_{active_id}")
            with a2:
                add_val = st.text_input("Valeur", placeholder="Valeur", label_visibility="collapsed", key=f"add_val_{active_id}")
            with a3:
                add_unit = st.text_input("Unité", placeholder="Unité", label_visibility="collapsed", key=f"add_unit_{active_id}")
            with a4:
                if st.button("Ajouter", icon=":material/add:", width="stretch", key=f"add_btn_{active_id}"):
                    nouveaux_champs.append(
                        {"label": add_fid, "field_id": add_fid, "value": add_val, "unit": add_unit, "source": ""}
                    )
                    st.session_state[draft_key] = nouveaux_champs
                    st.rerun()

        # Bouton Vérifier d'abord -> si OK, afficher Sauvegarder vers Vérifiés
        act1, act2 = st.columns([1.0, 1.3])
        with act1:
            if st.button("Vérifier les règles", icon=":material/rule:", type="secondary", width="stretch", key=f"btn_check_{active_id}"):
                st.session_state[draft_key] = nouveaux_champs
                st.session_state[preview_key] = storage.preview_verification(paquet, nouveaux_champs, config)
                st.rerun()

        with act2:
            if preview.get("is_valid"):
                if st.button(
                    "Sauvegarder vers Vérifiés",
                    icon=":material/check_circle:",
                    type="primary",
                    width="stretch",
                    key=f"btn_promote_{active_id}",
                ):
                    storage.promote_to_verified(active_id, nouveaux_champs, config)
                    st.session_state.pop("verif_selected_id", None)
                    st.session_state.pop(draft_key, None)
                    st.session_state.pop(preview_key, None)
                    st.rerun()
            else:
                st.markdown(
                    f"{_html_statut(preview.get('status', A_VERIFIER))} "
                    f"<span style='font-size:0.78rem;opacity:0.75;'>Corrigez les champs rouges puis cliquez sur Vérifier.</span>",
                    unsafe_allow_html=True,
                )


# ---------------------------------------------------------------------------
# Onglet 3 : Archives vérifiées (verifies/)
# ---------------------------------------------------------------------------


def _onglet_verifies(config: dict) -> None:
    verifies = storage.list_saved_cases(config, bucket=storage.BUCKET_VERIFIES)
    outputs_dir = common.resolve_path(config, "outputs_dir") if config else os.path.join(PROJECT_DIR, "outputs")
    hist_csv = os.path.join(outputs_dir, "sauvegardes", "historique.csv")

    h1, h2 = st.columns([2.2, 0.9])
    with h1:
        st.markdown(
            f'<div class="panel-head">Dossiers vérifiés et conformes ({len(verifies)})</div>',
            unsafe_allow_html=True,
        )
    with h2:
        if os.path.isfile(hist_csv):
            with open(hist_csv, "rb") as f:
                st.download_button(
                    "historique.csv",
                    data=f.read(),
                    file_name="historique.csv",
                    mime="text/csv",
                    icon=":material/download:",
                    width="stretch",
                )

    if not verifies:
        st.caption("Aucun dossier vérifié pour le moment.")
        return

    df_v = pd.DataFrame(
        [
            {
                "Dossier": s.get("case_id"),
                "Date d'ajout": s.get("added_at") or "",
                "Profil": s.get("profile_id") or "auto",
                "Statut": s.get("status"),
                "Champs": s.get("nb_fields", 0),
                "Corrections": s.get("nb_corrections", 0),
            }
            for s in verifies
        ]
    )
    sel = st.dataframe(
        df_v,
        width="stretch",
        hide_index=True,
        on_select="rerun",
        selection_mode="single-row",
        height=200,
        key="table_verifies",
    )
    rows_sel = sel.selection.rows if (sel and sel.selection and sel.selection.rows) else [0]
    save_id = verifies[rows_sel[0]]["save_id"]
    paquet = storage.load_saved_case(save_id, config)
    if not paquet:
        return

    vg, vd = st.columns([0.9, 1.5], gap="medium")
    with vg:
        dossier_abs = storage.get_save_folder(save_id, config) or ""
        img_name = paquet.get("image_file")
        img_uri = _image_vers_base64(os.path.join(dossier_abs, img_name)) if img_name else None
        st.markdown(
            _rendre_cadre_scanner(img_uri, scanning=False, legende=img_name or save_id),
            unsafe_allow_html=True,
        )
        b1, b2 = st.columns(2)
        with b1:
            st.download_button(
                "Archive .zip",
                data=storage.build_save_zip_bytes(save_id, config),
                file_name=f"{save_id}.zip",
                mime="application/zip",
                icon=":material/folder_zip:",
                width="stretch",
            )
        with b2:
            if st.button("Supprimer", icon=":material/delete:", width="stretch", key=f"del_v_{save_id}"):
                storage.delete_saved_case(save_id, config)
                st.rerun()

        chemin_pdf_sauve = os.path.join(dossier_abs, "rapport.pdf")
        if os.path.isfile(chemin_pdf_sauve):
            with open(chemin_pdf_sauve, "rb") as f_pdf_sauve:
                pdf_sauve_bytes = f_pdf_sauve.read()
        else:
            pdf_sauve_bytes = _generer_pdf_temporaire(
                {"results": [paquet], "summary": {}}, config, prefixe_nom=save_id
            )["bytes"]
        if pdf_sauve_bytes:
            st.download_button(
                "Rapport PDF (LaTeX)",
                data=pdf_sauve_bytes,
                file_name=f"rapport_{save_id}.pdf",
                mime="application/pdf",
                icon=":material/picture_as_pdf:",
                width="stretch",
                key=f"dl_pdf_verifie_{save_id}",
            )

    with vd:
        st.markdown(
            f"{_html_statut(paquet.get('status', ''))} &nbsp; "
            f"<span style='font-size:0.8rem;opacity:0.75;'>Ajouté le `{paquet.get('added_at')}`</span>",
            unsafe_allow_html=True,
        )
        extraits = paquet.get("extracted_fields") or []
        normalises = paquet.get("normalized_fields") or []
        if extraits:
            st.dataframe(
                [
                    {
                        "Libellé": ch.get("label") or "",
                        "field_id": ch.get("field_id") or "—",
                        "Valeur": f"{ch.get('value') or ''} {ch.get('unit') or ''}".strip() or "—",
                        "Normalisé": (
                            f"{normalises[i].get('normalized_value')} {normalises[i].get('normalized_unit') or ''}".strip()
                            if i < len(normalises) and normalises[i].get("normalized_value") is not None
                            else "—"
                        ),
                    }
                    for i, ch in enumerate(extraits)
                ],
                width="stretch",
                hide_index=True,
                height=220,
            )
        hist_corr = paquet.get("corrections_history") or []
        if hist_corr:
            with st.expander(f"Historique des vérifications ({len(hist_corr)}) — valeurs d'origine préservées", expanded=False):
                st.dataframe(hist_corr, width="stretch", hide_index=True)


# ---------------------------------------------------------------------------
# Point d'entrée principal
# ---------------------------------------------------------------------------


def run_app() -> None:
    common.load_dotenv_if_present()
    config_path = os.path.join(PROJECT_DIR, "config.json")
    config = common.load_config(config_path) if os.path.isfile(config_path) else {}

    with st.sidebar:
        st.markdown('<div class="sb-section">Apparence</div>', unsafe_allow_html=True)
        mode_theme = st.selectbox(
            "Thème",
            options=["Bleu", "Sombre", "Clair"],
            index=0,
            label_visibility="collapsed",
        )
        wide_mode = st.toggle("Mode large", value=True)

        st.markdown('<div class="sb-section">Données & Tests</div>', unsafe_allow_html=True)
        if st.button(
            "Data Test (remplir tout)",
            icon=":material/science:",
            type="primary",
            width="stretch",
            help="Scanne les fichiers de test et remplit automatiquement Dashboard, Vérification (À vérifier) et Vérifiés.",
            key="sb_data_test",
        ):
            with st.spinner("Exécution de Data Test sur tous les fichiers..."):
                st.session_state["pipeline_output"] = _executer_data_test(config, peupler_archives=True)
            st.rerun()

        st.markdown('<div class="sb-section">Configuration</div>', unsafe_allow_html=True)
        st.caption(
            f"Champs : **{len(config.get('fields') or [])}** • "
            f"Unités : **{len(config.get('units') or [])}** • "
            f"Profils : **{len(config.get('profiles') or [])}** • "
            f"Règles : **{len(validation.load_rules(config))}**"
        )

        st.markdown('<div class="sb-section">Actions</div>', unsafe_allow_html=True)
        if st.button("Réexécuter", icon=":material/refresh:", width="stretch"):
            st.rerun()
        if st.button("Vider le cache", icon=":material/delete_sweep:", width="stretch"):
            st.cache_data.clear()
            st.cache_resource.clear()
            for cle in ("pipeline_output", "last_scan_result", "last_scan_saved", "email_html_content"):
                st.session_state.pop(cle, None)
            st.rerun()

        with st.expander("À propos", expanded=False):
            st.caption(
                f"**Projet n° 9 — ENSET Mohammedia**\n\n{DISCLAIMER}"
            )

    _injecter_css(mode_theme=mode_theme, wide_mode=wide_mode)

    st.markdown(
        f'<div class="top-bar">'
        f'<span class="top-title">medical_diagnostic_demo — Scanner & Vérificateur</span>'
        f'<span class="top-disclaimer">{DISCLAIMER}</span>'
        f"</div>",
        unsafe_allow_html=True,
    )

    tab1, tab2, tab3, tab4, tab5, tab6 = st.tabs(
        [
            ":material/document_scanner: Scanner",
            ":material/fact_check: Vérification",
            ":material/verified: Vérifiés",
            ":material/dashboard: Lot complet",
            ":material/mail: E-mail HTML",
            ":material/tune: Configuration",
        ]
    )

    with tab1:
        _onglet_scanner(config)
    with tab2:
        _onglet_verification(config)
    with tab3:
        _onglet_verifies(config)
    with tab4:
        _onglet_lot(config)
    with tab5:
        _onglet_email_html(config)
    with tab6:
        _onglet_config(config)


if __name__ == "__main__":
    run_app()
