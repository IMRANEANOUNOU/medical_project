"""Serveur web d'upload et d'analyse OCR d'images (FastAPI, sans classe définie).

Lancement :
    .venv/bin/python -m uvicorn app:app --host 127.0.0.1 --port 8000
    (ou simplement : .venv/bin/python main.py)

Endpoints principaux :
    GET  /              -> interface web d'upload d'images (HTML) ;
    GET  /providers     -> état et description des moteurs OCR disponibles ;
    POST /api/analyze   -> analyse multipart d'images (champ ``files``) ;
    GET  /api/health    -> test de disponibilité du serveur.

Un rapport PDF LaTeX (une page, gabarit ``doc.tex``) est généré automatiquement à
partir des résultats OCR et renvoyé dans la réponse (``pdf_base64``) avec un bouton
de téléchargement dédié dans l'interface.

Les images uploadées et les fichiers temporaires LaTeX sont écrits dans des dossiers
temporaires supprimés à la fin de chaque requête : ils ne sont pas conservés sur le
serveur.

« simulation pédagogique, sans usage diagnostique ».
"""

from __future__ import annotations

import base64
import datetime
import json
import os
import tempfile
from typing import Any

from fastapi import FastAPI, File, Form, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.responses import HTMLResponse, JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

import documents
import pdf_report
import pipeline
import reporting
from common import DISCLAIMER, PROJECT_DIR, load_config, load_dotenv_if_present

CONFIG_PATH = os.path.join(PROJECT_DIR, "config.json")
MAX_FILES_PAR_LOT = 50
MAX_TAILLE_FICHIER_OCTETS = 25 * 1024 * 1024  # 25 Mo par image uploadée

load_dotenv_if_present()

app = FastAPI(
    title="Analyse OCR d'images — vérification pédagogique",
    description=f"{DISCLAIMER} — Analyse d'images uploadées par OCR (local ou API cloud). Aucun diagnostic médical.",
    version="2.0.0",
)


def _charger_config() -> dict:
    """Recharge la configuration depuis ``config.json`` à chaque requête."""
    load_dotenv_if_present()
    return load_config(CONFIG_PATH)


@app.exception_handler(StarletteHTTPException)
async def _gestion_http_exception(request: Any, exc: StarletteHTTPException) -> JSONResponse:
    """Ajoute l'avertissement pédagogique obligatoire aux erreurs HTTP JSON."""
    contenu = {"detail": exc.detail, "disclaimer": DISCLAIMER}
    return JSONResponse(status_code=exc.status_code, content=contenu, headers=getattr(exc, "headers", None))


@app.exception_handler(RequestValidationError)
async def _gestion_erreur_validation(request: Any, exc: RequestValidationError) -> JSONResponse:
    """Réponse 422 lisible en français avec l'avertissement obligatoire."""
    return JSONResponse(
        status_code=422,
        content={
            "detail": "Requête invalide : vérifiez les images (champ multipart 'files') et les paramètres.",
            "erreurs": exc.errors(),
            "disclaimer": DISCLAIMER,
        },
    )


def _liste_profils(config: dict) -> list[str]:
    """Extrait les identifiants de profils configurés dans ``config.json``."""
    profils = []
    for p in config.get("profiles") or []:
        if isinstance(p, dict) and p.get("profile_id"):
            profils.append(str(p["profile_id"]))
    return profils


@app.get("/api/health")
def health() -> dict:
    """Indique que le serveur est opérationnel."""
    return {"status": "ok", "disclaimer": DISCLAIMER}


@app.get("/api/providers")
def api_providers() -> dict:
    """Liste les moteurs OCR (local/cloud), leur disponibilité et la config des clés.

    Ne renvoie JAMAIS la valeur des clés API, uniquement des booléens indiquant
    si une variable d'environnement est déjà renseignée sur le serveur.
    """
    config = _charger_config()
    return {
        "default_provider": (config.get("ocr") or {}).get("provider", "tesseract"),
        "profiles": _liste_profils(config),
        "extensions": documents.get_supported_extensions(config),
        "providers": documents.get_providers_status(config),
        "disclaimer": DISCLAIMER,
    }


@app.post("/api/analyze")
async def api_analyze(
    files: list[UploadFile] | None = File(None),
    images: list[UploadFile] | None = File(None),
    ocr_provider: str | None = Form(None),
    profile_id: str | None = Form(None),
    api_key: str | None = Form(None),
    include_pdf: bool = Form(True),
) -> JSONResponse:
    """Analyse les images uploadées (multipart) avec le moteur OCR choisi.

    Args:
        files: Fichiers image envoyés dans le champ ``files`` (``images`` accepté
            comme alias). Plusieurs images peuvent être envoyées d'un coup.
        ocr_provider: Moteur OCR (``tesseract``, ``rapidocr``, ``ocr_space``,
            ``mistral``, ``google_vision``). Sinon celui de ``config.json``.
        profile_id: Profil optionnel (``bilan_general``, ``bilan_sanguin``,
            ``bilan_cardio``, ``fiche_traumatisme``) ou vide pour auto-détection.
        api_key: Clé API facultative pour cet appel uniquement (sinon variable
            d'environnement correspondante). Jamais enregistrée sur disque.
        include_pdf: Génère automatiquement le rapport PDF LaTeX à partir de
            ``doc.tex`` (``True`` par défaut, ou selon ``pdf.enabled``).

    Returns:
        JSON contenant ``results`` (avec ``report_text`` par image), ``summary``,
        ``summary_report``, ``csv_text``, ``pdf_base64`` (PDF encodé en base64 ou
        ``None``), ``pdf_info`` (métadonnées/avertissements du PDF) et ``disclaimer``.
        Le PDF est compilé dans un dossier temporaire supprimé aussitôt après
        lecture : aucun fichier PDF ni image uploadée n'est conservé sur disque.
    """
    config = _charger_config()
    uploads = [u for u in (list(files or []) + list(images or [])) if u is not None]

    if not uploads:
        raise StarletteHTTPException(
            status_code=400,
            detail="Aucune image reçue. Envoyez au moins une image dans le champ multipart 'files'.",
        )
    if len(uploads) > MAX_FILES_PAR_LOT:
        raise StarletteHTTPException(
            status_code=400,
            detail=f"Trop d'images d'un coup ({len(uploads)}). Maximum autorisé : {MAX_FILES_PAR_LOT} par lot.",
        )

    profils_valides = _liste_profils(config)
    pid = (profile_id or "").strip()
    if pid.lower() in ("", "auto", "aucun", "none"):
        pid_effectif = None
    elif pid not in profils_valides:
        raise StarletteHTTPException(
            status_code=400,
            detail=f"Profil inconnu : '{pid}'. Profils disponibles : {', '.join(profils_valides)} (ou vide).",
        )
    else:
        pid_effectif = pid

    prov = (ocr_provider or "").strip().lower() or None
    if prov and prov not in documents.OCR_PROVIDERS:
        raise StarletteHTTPException(
            status_code=400,
            detail=f"Moteur OCR inconnu : '{prov}'. Choisissez parmi : {', '.join(documents.OCR_PROVIDERS)}.",
        )

    cle = (api_key or "").strip() or None

    # Vérification de taille en mémoire avant traitement.
    contenus: list[tuple[str, bytes]] = []
    for upload in uploads:
        nom_brut = upload.filename or "image"
        nom_propre = os.path.basename(nom_brut.replace("\\", "/")) or "image"
        brut = await upload.read()
        if len(brut) > MAX_TAILLE_FICHIER_OCTETS:
            raise StarletteHTTPException(
                status_code=413,
                detail=f"Fichier '{nom_propre}' trop volumineux ({len(brut) / (1024 * 1024):.1f} Mo ; maximum 25 Mo).",
            )
        contenus.append((nom_propre, brut))

    items = []
    with tempfile.TemporaryDirectory(prefix="ocr_uploads_") as dossier_tmp:
        for idx, (nom, brut) in enumerate(contenus):
            ext = os.path.splitext(nom)[1].lower()
            chemin_tmp = os.path.join(dossier_tmp, f"img_{idx}{ext}")
            with open(chemin_tmp, "wb") as f:
                f.write(brut)
            items.append({"image_path": chemin_tmp, "image_name": nom})

        # Le dossier temporaire est supprimé automatiquement à la sortie du bloc.
        analyse = pipeline.analyze_images(
            items,
            config,
            profile_id=pid_effectif,
            ocr_provider=prov,
            api_key=cle,
        )

    results_avec_rapports = []
    for res in analyse.get("results") or []:
        copie = dict(res)
        copie["report_text"] = reporting.build_case_report(res)
        results_avec_rapports.append(copie)

    summary = analyse.get("summary") or {}
    reponse = {
        "disclaimer": DISCLAIMER,
        "results": results_avec_rapports,
        "summary": summary,
        "summary_report": reporting.build_summary_report(summary),
        "csv_text": reporting.results_to_csv_text(analyse.get("results") or []),
        "pdf_base64": None,
        "pdf_info": {
            "generated": False,
            "filename": None,
            "pages": None,
            "engine": None,
            "warnings": [],
            "errors": [],
        },
    }

    if include_pdf and (config.get("pdf") or {}).get("enabled", True):
        nom_pdf = f"rapport_OCR_{datetime.datetime.now().strftime('%Y%m%d_%H%M%S')}.pdf"
        try:
            with tempfile.TemporaryDirectory(prefix="ocr_pdf_") as dossier_pdf:
                chemin_pdf = os.path.join(dossier_pdf, "rapport.pdf")
                res_pdf = pdf_report.generer_pdf_rapport(
                    {"results": analyse.get("results") or [], "summary": summary},
                    chemin_pdf,
                    config=config,
                )
                reponse["pdf_info"]["warnings"] = res_pdf.get("warnings") or []
                reponse["pdf_info"]["errors"] = res_pdf.get("errors") or []
                reponse["pdf_info"]["pages"] = res_pdf.get("pages")
                reponse["pdf_info"]["engine"] = res_pdf.get("engine")
                if res_pdf.get("success"):
                    with open(chemin_pdf, "rb") as f_pdf:
                        pdf_bytes = f_pdf.read()
                    reponse["pdf_base64"] = base64.b64encode(pdf_bytes).decode("ascii")
                    reponse["pdf_info"]["generated"] = True
                    reponse["pdf_info"]["filename"] = nom_pdf
            # Sortie du bloc ``with`` : dossier_pdf (et le .tex/.log intermédiaires)
            # est entièrement supprimé du disque.
        except Exception as exc:
            reponse["pdf_info"]["errors"].append(
                f"Erreur inattendue lors de la génération du PDF : {type(exc).__name__} : {exc}"
            )

    return JSONResponse(content=json.loads(json.dumps(reponse, ensure_ascii=False)))


def _construire_html() -> str:
    """Construit la page HTML autonome de l'interface d'upload (CSS/JS intégrés)."""
    return _HTML_PAGE.replace("__DISCLAIMER__", DISCLAIMER)


@app.get("/", response_class=HTMLResponse)
def page_accueil() -> str:
    """Sert l'interface web d'upload et d'analyse d'images."""
    return _construire_html()


_HTML_PAGE = r"""<!DOCTYPE html>
<html lang="fr">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Analyse OCR d'images — simulation pédagogique</title>
<style>
  :root {
    --bg: #f3f5fa; --card: #ffffff; --ink: #1a2333; --muted: #5c677a;
    --border: #dde3ee; --primary: #1d5eff; --primary-dark: #1448cc;
    --green: #137a44; --green-bg: #e7f6ec; --orange: #9a4e00; --orange-bg: #fff3e0;
    --blue: #1d4ed8; --blue-bg: #e8f0ff; --red: #b42318; --red-bg: #fdecea;
    --gray: #475467; --gray-bg: #eef1f6;
  }
  * { box-sizing: border-box; }
  body { margin: 0; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Arial, sans-serif; background: var(--bg); color: var(--ink); line-height: 1.5; }
  header { background: linear-gradient(135deg, #163a8c, #1d5eff); color: #fff; padding: 26px 20px; }
  .wrap { max-width: 1180px; margin: 0 auto; }
  header h1 { margin: 0 0 6px; font-size: 1.65rem; }
  header p { margin: 4px 0; opacity: .95; font-size: .95rem; }
  header a { color: #dbe7ff; font-size: .88rem; }
  main { padding: 22px 20px 60px; }
  .card { background: var(--card); border: 1px solid var(--border); border-radius: 12px; padding: 20px; margin-bottom: 20px; box-shadow: 0 1px 3px rgba(16,24,40,.04); }
  .card h2 { margin: 0 0 14px; font-size: 1.15rem; }
  #dropzone { border: 2px dashed #9cb4e8; border-radius: 10px; padding: 30px 16px; text-align: center; cursor: pointer; background: #f8faff; transition: .15s; }
  #dropzone:hover, #dropzone.drag { background: #eaf1ff; border-color: var(--primary); }
  #dropzone strong { display: block; font-size: 1.05rem; margin-bottom: 6px; }
  .muted { color: var(--muted); font-size: .88rem; }
  .btn { border: none; border-radius: 8px; padding: 10px 18px; font-size: .95rem; font-weight: 600; cursor: pointer; background: var(--primary); color: #fff; }
  .btn:hover { background: var(--primary-dark); }
  .btn:disabled { background: #9db4e8; cursor: not-allowed; }
  .btn-secondary { background: #eef2f9; color: var(--ink); border: 1px solid var(--border); }
  .btn-secondary:hover { background: #e0e7f5; }
  .btn-sm { padding: 6px 11px; font-size: .82rem; }
  .toolbar { display: flex; flex-wrap: wrap; gap: 10px; align-items: center; justify-content: space-between; margin-top: 12px; }
  #fileList { display: grid; grid-template-columns: repeat(auto-fill, minmax(180px, 1fr)); gap: 12px; margin-top: 14px; }
  .thumb { border: 1px solid var(--border); border-radius: 9px; padding: 8px; background: #fff; position: relative; }
  .thumb img { width: 100%; height: 105px; object-fit: contain; background: #f6f7fb; border-radius: 5px; }
  .thumb .nom { font-size: .8rem; font-weight: 600; word-break: break-all; margin-top: 6px; }
  .thumb .taille { font-size: .74rem; color: var(--muted); }
  .thumb button { position: absolute; top: 12px; right: 12px; background: rgba(255,255,255,.92); border: 1px solid var(--border); border-radius: 50%; width: 25px; height: 25px; cursor: pointer; line-height: 1; }
  .providers { display: grid; grid-template-columns: repeat(auto-fit, minmax(205px, 1fr)); gap: 10px; }
  .prov-opt { border: 1.5px solid var(--border); border-radius: 10px; padding: 11px 12px; cursor: pointer; background: #fff; }
  .prov-opt input { margin-right: 6px; }
  .prov-opt.selected { border-color: var(--primary); background: #f2f6ff; }
  .prov-opt .titre { font-weight: 600; font-size: .9rem; }
  .badge { display: inline-block; padding: 2px 8px; border-radius: 999px; font-size: .72rem; font-weight: 700; }
  .badge.local { background: var(--green-bg); color: var(--green); }
  .badge.cloud { background: var(--blue-bg); color: var(--blue); }
  .badge.ok { background: var(--green-bg); color: var(--green); }
  .badge.warn { background: var(--orange-bg); color: var(--orange); }
  .info-box { margin-top: 14px; padding: 13px 15px; border-radius: 9px; background: #f7f9fc; border: 1px solid var(--border); font-size: .9rem; }
  .info-box a { color: var(--primary); }
  .privacy { margin-top: 10px; padding: 10px 13px; border-radius: 8px; font-size: .86rem; font-weight: 500; }
  .privacy.local { background: var(--green-bg); color: var(--green); }
  .privacy.cloud { background: var(--orange-bg); color: var(--orange); }
  .form-row { display: grid; grid-template-columns: repeat(auto-fit, minmax(260px, 1fr)); gap: 16px; margin-top: 14px; }
  label.lbl { display: block; font-weight: 600; font-size: .88rem; margin-bottom: 5px; }
  select, input[type="password"], input[type="text"] { width: 100%; padding: 9px 11px; border: 1px solid var(--border); border-radius: 8px; font-size: .92rem; background: #fff; }
  .summary-pills { display: flex; flex-wrap: wrap; gap: 10px; margin-bottom: 14px; }
  .pill { padding: 6px 12px; border-radius: 8px; font-weight: 700; font-size: .85rem; background: #eef1f6; }
  .st-COHERENT_SELON_REGLES { background: var(--green-bg); color: var(--green); }
  .st-A_VERIFIER { background: var(--orange-bg); color: var(--orange); }
  .st-NON_EVALUABLE { background: var(--blue-bg); color: var(--blue); }
  .st-REJETE { background: var(--red-bg); color: var(--red); }
  .res-card { border: 1px solid var(--border); border-radius: 11px; margin-bottom: 16px; overflow: hidden; background: #fff; }
  .res-head { display: flex; flex-wrap: wrap; gap: 10px; align-items: center; justify-content: space-between; padding: 12px 16px; background: #f8faff; border-bottom: 1px solid var(--border); }
  .res-head h3 { margin: 0; font-size: 1rem; word-break: break-all; }
  .res-body { display: grid; grid-template-columns: 1fr 1.35fr; gap: 18px; padding: 16px; }
  @media (max-width: 860px) { .res-body { grid-template-columns: 1fr; } }
  pre.ocr { white-space: pre-wrap; word-break: break-word; background: #f6f8fc; border: 1px solid var(--border); border-radius: 8px; padding: 10px; max-height: 280px; overflow: auto; font-size: .82rem; margin: 6px 0 0; }
  table { width: 100%; border-collapse: collapse; font-size: .83rem; }
  th, td { border-bottom: 1px solid var(--border); text-align: left; padding: 6px 7px; vertical-align: top; }
  th { background: #f4f6fb; font-weight: 600; }
  ul.liste { margin: 6px 0; padding-left: 20px; font-size: .85rem; }
  .alert-err { background: var(--red-bg); color: var(--red); padding: 12px 15px; border-radius: 9px; margin-bottom: 14px; font-weight: 500; }
  .spinner { display: inline-block; width: 15px; height: 15px; border: 2px solid rgba(255,255,255,.4); border-top-color: #fff; border-radius: 50%; animation: spin .8s linear infinite; vertical-align: -2px; margin-right: 7px; }
  @keyframes spin { to { transform: rotate(360deg); } }
  .dl-bar { display: flex; flex-wrap: wrap; gap: 9px; margin-bottom: 16px; }
</style>
</head>
<body>
<header>
  <div class="wrap">
    <h1>Analyse OCR d'images de documents</h1>
    <p>__DISCLAIMER__ — Aucun diagnostic médical : vérification technique des champs extraits par OCR.</p>
    <a href="/docs" target="_blank">Documentation API interactive (/docs)</a>
  </div>
</header>
<main class="wrap">

  <div class="card">
    <h2>1. Sélectionnez vos images (photos ou scans de documents)</h2>
    <div id="dropzone">
      <strong>Glissez-déposez vos images ici ou cliquez pour parcourir</strong>
      <span class="muted">Formats acceptés : JPG, JPEG, PNG, WEBP, BMP, TIFF — plusieurs images possibles</span>
      <input type="file" id="fileInput" accept="image/*,.jpg,.jpeg,.png,.webp,.bmp,.tif,.tiff" multiple hidden>
    </div>
    <div class="toolbar">
      <span class="muted" id="fileCount">Aucune image sélectionnée.</span>
      <button class="btn btn-secondary btn-sm" id="clearBtn" type="button">Tout effacer</button>
    </div>
    <div id="fileList"></div>
  </div>

  <div class="card">
    <h2>2. Choisissez le moteur OCR et les options</h2>
    <div class="providers" id="providersBox">Chargement des moteurs OCR...</div>
    <div id="providerInfo"></div>

    <div class="form-row">
      <div>
        <label class="lbl" for="profileSelect">Profil de vérification (facultatif)</label>
        <select id="profileSelect">
          <option value="">Auto-détection (« Profil : ... ») ou sans profil obligatoire</option>
        </select>
      </div>
      <div id="apiKeyBox" style="display:none;">
        <label class="lbl" for="apiKeyInput">Clé API pour cette analyse (facultatif si déjà définie côté serveur)</label>
        <input type="password" id="apiKeyInput" autocomplete="off" placeholder="Collez votre clé API — jamais enregistrée sur le disque">
      </div>
    </div>

    <div class="toolbar" style="margin-top:18px;">
      <span class="muted">Les images uploadées sont supprimées du serveur dès la fin de la requête.</span>
      <button class="btn" id="analyzeBtn" type="button" disabled>Analyser les images</button>
    </div>
  </div>

  <div id="errorBox"></div>

  <div id="resultsSection" style="display:none;">
    <div class="card">
      <h2>Résultats de l'analyse</h2>
      <p class="muted" style="margin-top:0;" id="resultsDisclaimer"></p>
      <div class="summary-pills" id="summaryPills"></div>
      <div class="dl-bar">
        <button class="btn btn-sm" id="dlPdf" type="button">⬇ Rapport PDF (LaTeX)</button>
        <button class="btn btn-secondary btn-sm" id="dlGlobal" type="button">⬇ Rapport global (.txt)</button>
        <button class="btn btn-secondary btn-sm" id="dlJson" type="button">⬇ Résultats (.json)</button>
        <button class="btn btn-secondary btn-sm" id="dlCsv" type="button">⬇ Tableau (.csv)</button>
      </div>
      <p class="muted" id="pdfStatus" style="margin:6px 0 10px;"></p>
      <div id="resultsList"></div>
    </div>
  </div>

</main>
<script>
let selectedFiles = [];
let selectedUrls = [];
let providersData = [];
let defaultProvider = "tesseract";
let lastResult = null;

function esc(v) {
  if (v === null || v === undefined) return "";
  return String(v).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;").replace(/'/g, "&#39;");
}

function fmtSize(bytes) {
  if (bytes < 1024) return bytes + " o";
  if (bytes < 1024 * 1024) return (bytes / 1024).toFixed(1) + " Ko";
  return (bytes / (1024 * 1024)).toFixed(2) + " Mo";
}

function currentProviderId() {
  const checked = document.querySelector('input[name="ocrProvider"]:checked');
  return checked ? checked.value : defaultProvider;
}

async function loadProviders() {
  try {
    const r = await fetch("/api/providers");
    const data = await r.json();
    providersData = data.providers || [];
    defaultProvider = data.default_provider || "tesseract";
    const psel = document.getElementById("profileSelect");
    (data.profiles || []).forEach(p => {
      const opt = document.createElement("option");
      opt.value = p; opt.textContent = p;
      psel.appendChild(opt);
    });
    renderProviders();
  } catch (e) {
    document.getElementById("providersBox").textContent = "Erreur de chargement des moteurs : " + e;
  }
}

function renderProviders() {
  const box = document.getElementById("providersBox");
  box.innerHTML = "";
  providersData.forEach(p => {
    const div = document.createElement("label");
    div.className = "prov-opt" + (p.id === currentProviderId() ? " selected" : "");
    const kindBadge = p.kind === "local"
      ? '<span class="badge local">Local</span>'
      : '<span class="badge cloud">Cloud API</span>';
    div.innerHTML = '<input type="radio" name="ocrProvider" value="' + esc(p.id) + '"' +
      (p.id === currentProviderId() ? " checked" : "") + "> " +
      '<div style="display:inline-block;width:calc(100% - 28px);vertical-align:top;">' +
      '<div class="titre">' + esc(p.label) + '</div>' +
      '<div style="margin-top:5px;">' + kindBadge + '</div></div>';
    div.addEventListener("click", () => {
      setTimeout(() => {
        document.querySelectorAll(".prov-opt").forEach(el => el.classList.remove("selected"));
        div.classList.add("selected");
        renderProviderInfo();
      }, 0);
    });
    box.appendChild(div);
  });
  renderProviderInfo();
}

function renderProviderInfo() {
  const pid = currentProviderId();
  const p = providersData.find(x => x.id === pid);
  if (!p) return;
  const isCloud = p.kind === "cloud";
  let statutHtml = "";
  if (pid === "tesseract") {
    statutHtml = p.available
      ? '<span class="badge ok">Tesseract détecté sur la machine</span>'
      : '<span class="badge warn">Binaire Tesseract non trouvé — voyez l\'installation ci-dessous</span>';
  } else if (pid === "rapidocr") {
    statutHtml = p.available
      ? '<span class="badge ok">RapidOCR prêt (modèles chargés au 1er appel)</span>'
      : '<span class="badge warn">Package rapidocr non installé</span>';
  } else {
    statutHtml = p.key_configured
      ? '<span class="badge ok">Clé trouvée dans les variables d\'environnement du serveur</span>'
      : '<span class="badge warn">Clé non définie dans l\'environnement — à saisir ci-dessous ou à exporter</span>';
  }

  document.getElementById("apiKeyBox").style.display = isCloud ? "block" : "none";
  document.getElementById("providerInfo").innerHTML =
    '<div class="info-box">' +
      '<div>' + statutHtml + '</div>' +
      '<p style="margin:8px 0 4px;">' + esc(p.description) + '</p>' +
      '<div class="muted"><strong>Installation / configuration :</strong> ' + esc(p.setup_hint) + '</div>' +
      '<div style="margin-top:4px;"><a href="' + esc(p.docs_url) + '" target="_blank" rel="noopener">Documentation officielle du moteur</a></div>' +
    '</div>' +
    '<div class="privacy ' + (isCloud ? "cloud" : "local") + '">' + esc(p.privacy_note) + '</div>';
}

function addFiles(fileList) {
  for (const f of fileList) {
    selectedFiles.push(f);
    selectedUrls.push(URL.createObjectURL(f));
  }
  renderFileList();
}

function renderFileList() {
  const box = document.getElementById("fileList");
  box.innerHTML = "";
  selectedFiles.forEach((f, idx) => {
    const card = document.createElement("div");
    card.className = "thumb";
    card.innerHTML = '<button type="button" title="Retirer">×</button>' +
      '<img src="' + selectedUrls[idx] + '" alt="aperçu">' +
      '<div class="nom">' + esc(f.name) + '</div>' +
      '<div class="taille">' + fmtSize(f.size) + '</div>';
    card.querySelector("button").addEventListener("click", () => {
      URL.revokeObjectURL(selectedUrls[idx]);
      selectedFiles.splice(idx, 1);
      selectedUrls.splice(idx, 1);
      renderFileList();
    });
    box.appendChild(card);
  });
  document.getElementById("fileCount").textContent = selectedFiles.length
    ? selectedFiles.length + " image(s) sélectionnée(s)."
    : "Aucune image sélectionnée.";
  document.getElementById("analyzeBtn").disabled = selectedFiles.length === 0;
}

const dz = document.getElementById("dropzone");
const fi = document.getElementById("fileInput");
dz.addEventListener("click", () => fi.click());
dz.addEventListener("dragover", e => { e.preventDefault(); dz.classList.add("drag"); });
dz.addEventListener("dragleave", () => dz.classList.remove("drag"));
dz.addEventListener("drop", e => {
  e.preventDefault(); dz.classList.remove("drag");
  if (e.dataTransfer && e.dataTransfer.files) addFiles(e.dataTransfer.files);
});
fi.addEventListener("change", () => {
  if (fi.files) addFiles(fi.files);
  fi.value = "";
});
document.getElementById("clearBtn").addEventListener("click", () => {
  selectedUrls.forEach(u => URL.revokeObjectURL(u));
  selectedFiles = []; selectedUrls = [];
  renderFileList();
});

function telecharger(nom, contenu, mime) {
  const blob = new Blob([contenu], { type: mime });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url; a.download = nom;
  document.body.appendChild(a); a.click(); a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 2000);
}

function telechargerPdfBase64(nom, b64) {
  const brut = atob(b64);
  const octets = new Uint8Array(brut.length);
  for (let i = 0; i < brut.length; i++) octets[i] = brut.charCodeAt(i);
  const blob = new Blob([octets], { type: "application/pdf" });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url; a.download = nom || "rapport_OCR.pdf";
  document.body.appendChild(a); a.click(); a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 5000);
}

function majStatutPdf(data, telechargementAuto) {
  const info = data.pdf_info || {};
  const box = document.getElementById("pdfStatus");
  if (data.pdf_base64) {
    let msg = "Rapport PDF LaTeX généré automatiquement (" + esc(info.pages || 1) + " page(s)";
    if (info.engine) msg += ", moteur : " + esc(info.engine);
    msg += ")" + (telechargementAuto ? " — le téléchargement a été lancé." : " — prêt à être téléchargé.");
    msg += " Bouton « Rapport PDF (LaTeX) » pour le retélécharger.";
    let html = '<div>' + msg + '</div>';
    if ((info.warnings || []).length) {
      html += '<ul class="liste">' + info.warnings.map(w => '<li>' + esc(w) + '</li>').join("") + '</ul>';
    }
    box.innerHTML = html;
  } else {
    const errs = (info.errors || []).concat(info.warnings || []);
    const detail = errs.length ? errs.join(" ; ") : "génération PDF désactivée.";
    box.innerHTML = '<div class="alert-err">PDF LaTeX non disponible : ' + esc(detail) + '</div>';
  }
}

document.getElementById("analyzeBtn").addEventListener("click", async () => {
  const errBox = document.getElementById("errorBox");
  errBox.innerHTML = "";
  if (!selectedFiles.length) return;

  const btn = document.getElementById("analyzeBtn");
  btn.disabled = true;
  btn.innerHTML = '<span class="spinner"></span>Analyse OCR et génération du rapport PDF...';

  const fd = new FormData();
  selectedFiles.forEach(f => fd.append("files", f, f.name));
  fd.append("ocr_provider", currentProviderId());
  const pid = document.getElementById("profileSelect").value;
  if (pid) fd.append("profile_id", pid);
  const cle = document.getElementById("apiKeyInput").value.trim();
  if (cle) fd.append("api_key", cle);

  try {
    const r = await fetch("/api/analyze", { method: "POST", body: fd });
    const data = await r.json();
    if (!r.ok) {
      const detail = typeof data.detail === "string" ? data.detail : JSON.stringify(data);
      throw new Error(detail);
    }
    lastResult = data;
    renderResults(data);
  } catch (e) {
    errBox.innerHTML = '<div class="alert-err">Erreur : ' + esc(e.message || e) + '<br>' + esc("__DISCLAIMER__") + '</div>';
  } finally {
    btn.disabled = selectedFiles.length === 0;
    btn.textContent = "Analyser les images";
  }
});

function renderResults(data) {
  document.getElementById("resultsSection").style.display = "block";
  document.getElementById("resultsDisclaimer").textContent = data.disclaimer || "";
  const s = data.summary || {};
  const bs = s.by_status || {};
  let pills = '<span class="pill">Total : ' + esc(s.total || 0) + '</span>';
  Object.keys(bs).forEach(k => {
    if (bs[k] > 0 || k in bs) pills += '<span class="pill st-' + esc(k) + '">' + esc(k) + ' : ' + esc(bs[k]) + '</span>';
  });
  document.getElementById("summaryPills").innerHTML = pills;

  const list = document.getElementById("resultsList");
  list.innerHTML = "";
  (data.results || []).forEach((res, idx) => {
    const tr = res.text_result || {};
    const card = document.createElement("div");
    card.className = "res-card";

    let champsHtml = "";
    const extraits = res.extracted_fields || [];
    const normParLabel = {};
    (res.normalized_fields || []).forEach((n, i) => { normParLabel[i] = n; });
    if (extraits.length) {
      champsHtml = '<table><thead><tr><th>Libellé lu</th><th>Valeur orig.</th><th>Unité orig.</th><th>Normalisé</th><th>État</th></tr></thead><tbody>';
      extraits.forEach((f, i) => {
        const n = normParLabel[i] || {};
        const valNorm = n.normalized_value !== null && n.normalized_value !== undefined
          ? esc(n.normalized_value) + " " + esc(n.normalized_unit || "") : "—";
        champsHtml += '<tr><td>' + esc(f.label) + (f.field_id ? ' <span class="muted">(' + esc(f.field_id) + ')</span>' : '') + '</td>' +
          '<td>' + esc(f.value) + '</td><td>' + esc(f.unit || "") + '</td><td>' + valNorm + '</td><td>' + esc(n.status || f.status) + '</td></tr>';
      });
      champsHtml += '</tbody></table>';
    } else {
      champsHtml = '<p class="muted">Aucun champ extrait.</p>';
    }

    const issues = res.issues || [];
    const issuesHtml = issues.length
      ? '<ul class="liste">' + issues.map(p => '<li><strong>' + esc(p.code) + '</strong> : ' + esc(p.message) + '</li>').join('') + '</ul>'
      : '<p class="muted">Aucun problème de règle détecté.</p>';

    const warns = (res.warnings || []).map(w => "Avertissement : " + w);
    const errs = (tr.errors || []).map(e => "Erreur : " + e);
    const allMsg = warns.concat(errs);
    const msgHtml = allMsg.length
      ? '<ul class="liste">' + allMsg.map(m => '<li>' + esc(m) + '</li>').join('') + '</ul>'
      : '';

    const previewUrl = idx < selectedUrls.length ? selectedUrls[idx] : "";
    card.innerHTML =
      '<div class="res-head">' +
        '<div><h3>' + esc(res.image_name || res.case_id) + '</h3>' +
        '<div class="muted">Moteur : ' + esc(tr.provider || "") + (res.profile_id ? ' | Profil : ' + esc(res.profile_id) : '') + '</div></div>' +
        '<div style="display:flex;gap:8px;align-items:center;flex-wrap:wrap;">' +
          '<span class="pill st-' + esc(res.status) + '">' + esc(res.status) + '</span>' +
          '<button type="button" class="btn btn-secondary btn-sm" data-dl="' + idx + '">⬇ Rapport .txt</button>' +
        '</div>' +
      '</div>' +
      '<div class="res-body">' +
        '<div>' +
          (previewUrl ? '<img src="' + previewUrl + '" style="max-width:100%;max-height:220px;border:1px solid var(--border);border-radius:8px;background:#fff;">' : '') +
          '<label class="lbl" style="margin-top:10px;">Texte extrait par l\'OCR</label>' +
          '<pre class="ocr">' + esc(tr.text || "(aucun texte extrait)") + '</pre>' +
        '</div>' +
        '<div>' +
          '<label class="lbl">Champs extraits (valeur et unité d\'origine conservées)</label>' + champsHtml +
          '<label class="lbl" style="margin-top:10px;">Problèmes détectés par les règles</label>' + issuesHtml +
          (msgHtml ? '<label class="lbl" style="margin-top:10px;">Messages de traitement</label>' + msgHtml : '') +
        '</div>' +
      '</div>';
    list.appendChild(card);
  });

  list.querySelectorAll("button[data-dl]").forEach(b => {
    b.addEventListener("click", () => {
      const idx = parseInt(b.getAttribute("data-dl"), 10);
      const res = lastResult.results[idx];
      telecharger("rapport_" + res.case_id + ".txt", res.report_text, "text/plain;charset=utf-8");
    });
  });
  majStatutPdf(data, false);
  if (data.pdf_base64) {
    const nomPdf = (data.pdf_info && data.pdf_info.filename) || "rapport_OCR.pdf";
    setTimeout(() => {
      telechargerPdfBase64(nomPdf, data.pdf_base64);
      majStatutPdf(data, true);
    }, 350);
  }
  document.getElementById("resultsSection").scrollIntoView({ behavior: "smooth", block: "start" });
}

document.getElementById("dlPdf").addEventListener("click", () => {
  if (!lastResult) return;
  if (lastResult.pdf_base64) {
    const nomPdf = (lastResult.pdf_info && lastResult.pdf_info.filename) || "rapport_OCR.pdf";
    telechargerPdfBase64(nomPdf, lastResult.pdf_base64);
  } else {
    majStatutPdf(lastResult, false);
  }
});
document.getElementById("dlGlobal").addEventListener("click", () => {
  if (lastResult) telecharger("rapport_global.txt", lastResult.summary_report, "text/plain;charset=utf-8");
});
document.getElementById("dlJson").addEventListener("click", () => {
  if (!lastResult) return;
  const propre = {
    disclaimer: lastResult.disclaimer,
    summary: lastResult.summary,
    results: (lastResult.results || []).map(r => {
      const copie = Object.assign({}, r);
      delete copie.report_text;
      return copie;
    })
  };
  telecharger("resultats.json", JSON.stringify(propre, null, 2), "application/json;charset=utf-8");
});
document.getElementById("dlCsv").addEventListener("click", () => {
  if (lastResult) telecharger("resultats.csv", "\uFEFF" + lastResult.csv_text, "text/csv;charset=utf-8");
});

loadProviders();
</script>
</body>
</html>
"""
