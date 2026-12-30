"""Système de sauvegarde complète en deux sections : ``verifies`` et ``a_verifier``.

Organisation dans ``outputs/sauvegardes/`` :
- ``verifies/<save_id>/``   : dossiers cohérents selon les règles (``COHERENT_SELON_REGLES``) ;
- ``a_verifier/<save_id>/`` : dossiers contenant au moins une erreur / champ manquant ;
- ``index.json`` & ``historique.csv`` : index global avec date/heure d'ajout.

Chaque archive contient :
- ``original_image.<ext>`` (si présente) ;
- ``raw_ocr_text.txt`` ;
- ``case_data.json`` (valeurs originales préservées + historique de corrections) ;
- ``fields.csv`` ;
- ``rapport.txt`` ;
- ``rapport_email.html`` ;
- ``rapport.pdf`` (rapport LaTeX d'une page compilé depuis ``doc.tex``, si LaTeX est disponible).

Aucune classe n'est utilisée : uniquement des fonctions et des dictionnaires.
ATTENTION : « simulation pédagogique, sans usage diagnostique ».
"""

from __future__ import annotations

import csv
import datetime
import io
import json
import os
import re
import shutil
import zipfile

import common
import normalization
import pdf_report
import reporting
import validation
from common import COHERENT_SELON_REGLES, DISCLAIMER, PROJECT_DIR

BUCKET_VERIFIES = "verifies"
BUCKET_A_VERIFIER = "a_verifier"


def _racine_sauvegardes(config: dict | None = None) -> str:
    outputs_dir = (
        common.resolve_path(config, "outputs_dir")
        if isinstance(config, dict) and config
        else os.path.join(PROJECT_DIR, "outputs")
    )
    racine = os.path.join(outputs_dir, "sauvegardes")
    os.makedirs(os.path.join(racine, BUCKET_VERIFIES), exist_ok=True)
    os.makedirs(os.path.join(racine, BUCKET_A_VERIFIER), exist_ok=True)
    return racine


def _nettoyer_nom(texte: str) -> str:
    propre = re.sub(r"[^A-Za-z0-9_-]+", "_", (texte or "CASE").strip()).strip("_")
    return propre or "CASE"


def _bucket_pour_statut(statut: str) -> str:
    return BUCKET_VERIFIES if statut == COHERENT_SELON_REGLES else BUCKET_A_VERIFIER


def get_save_folder(save_id: str, config: dict | None = None) -> str | None:
    """Retourne le chemin absolu du dossier d'une sauvegarde (dans verifies ou a_verifier)."""
    racine = _racine_sauvegardes(config)
    for bucket in (BUCKET_A_VERIFIER, BUCKET_VERIFIES):
        candidat = os.path.join(racine, bucket, save_id)
        if os.path.isdir(candidat):
            return candidat
    # Compatibilité avec d'éventuelles anciennes sauvegardes à la racine
    ancien = os.path.join(racine, save_id)
    if os.path.isdir(ancien):
        return ancien
    return None


def _construire_html_dossier(case_result: dict, saved_at: str) -> str:
    cid = case_result.get("case_id") or "CASE"
    statut = case_result.get("status") or ""
    issues = case_result.get("issues") or []
    extraits = case_result.get("extracted_fields") or []
    normalises = case_result.get("normalized_fields") or []

    lignes_champs = ""
    for idx, ch in enumerate(extraits):
        nf = normalises[idx] if idx < len(normalises) else {}
        orig = f"{ch.get('value') or ''} {ch.get('unit') or ''}".strip() or "—"
        norm = (
            f"{nf.get('normalized_value')} {nf.get('normalized_unit') or ''}".strip()
            if nf.get("normalized_value") is not None
            else "—"
        )
        lignes_champs += (
            f"<tr>"
            f"<td style='padding:6px 8px;border-bottom:1px solid #e5e9ef;'>{ch.get('label') or ''}</td>"
            f"<td style='padding:6px 8px;border-bottom:1px solid #e5e9ef;'>{ch.get('field_id') or '—'}</td>"
            f"<td style='padding:6px 8px;border-bottom:1px solid #e5e9ef;'>{orig}</td>"
            f"<td style='padding:6px 8px;border-bottom:1px solid #e5e9ef;'>{norm}</td>"
            f"<td style='padding:6px 8px;border-bottom:1px solid #e5e9ef;'>{nf.get('status') or '—'}</td>"
            f"</tr>"
        )
    if not lignes_champs:
        lignes_champs = "<tr><td colspan='5' style='padding:8px;color:#64748b;'>Aucun champ extrait.</td></tr>"

    lignes_err = "".join(
        f"<li style='margin-bottom:4px;color:#b91c1c;'><strong>[{pb.get('code')}]</strong> {pb.get('message')}</li>"
        for pb in issues
    ) or "<li style='color:#15803d;'>Aucune anomalie détectée.</li>"

    return f"""<!DOCTYPE html>
<html lang="fr">
<head><meta charset="UTF-8"><title>Sauvegarde {cid}</title></head>
<body style="margin:0;padding:16px;background:#f6f8fa;font-family:Segoe UI,Arial,sans-serif;color:#1f2328;">
  <div style="max-width:720px;margin:0 auto;background:#ffffff;border:1px solid #d0d7de;border-radius:8px;overflow:hidden;">
    <div style="background:#0d1117;color:#e6edf3;padding:14px 20px;border-bottom:3px solid #238636;">
      <h2 style="margin:0;font-size:17px;">Archive du dossier : {cid} — Statut : {statut}</h2>
      <p style="margin:4px 0 0 0;font-size:12px;color:#d29922;">{DISCLAIMER} | {saved_at}</p>
    </div>
    <div style="padding:16px 20px;">
      <h4 style="margin:0 0 6px 0;">Problèmes détectés ({len(issues)})</h4>
      <ul style="margin:0 0 14px 18px;padding:0;font-size:13px;">{lignes_err}</ul>
      <h4 style="margin:0 0 6px 0;">Champs extraits et normalisés ({len(extraits)})</h4>
      <table style="width:100%;border-collapse:collapse;font-size:12px;">
        <tr style="background:#f6f8fa;">
          <th style="text-align:left;padding:6px 8px;border-bottom:1px solid #d0d7de;">Libellé</th>
          <th style="text-align:left;padding:6px 8px;border-bottom:1px solid #d0d7de;">field_id</th>
          <th style="text-align:left;padding:6px 8px;border-bottom:1px solid #d0d7de;">Origine</th>
          <th style="text-align:left;padding:6px 8px;border-bottom:1px solid #d0d7de;">Normalisé</th>
          <th style="text-align:left;padding:6px 8px;border-bottom:1px solid #d0d7de;">État</th>
        </tr>
        {lignes_champs}
      </table>
    </div>
    <div style="background:#f6f8fa;padding:10px 20px;border-top:1px solid #e5e9ef;font-size:11px;color:#59636e;">
      Mention obligatoire : {DISCLAIMER} — Aucune conclusion médicale n'est produite.
    </div>
  </div>
</body>
</html>"""


def _ecrire_fields_csv(case_result: dict, path: str) -> None:
    extraits = case_result.get("extracted_fields") or []
    normalises = case_result.get("normalized_fields") or []
    colonnes = [
        "label",
        "field_id",
        "recognition_status",
        "original_value",
        "original_unit",
        "normalized_value",
        "normalized_unit",
        "normalization_status",
        "reason",
        "source",
    ]
    with open(path, "w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=colonnes)
        writer.writeheader()
        for idx, ch in enumerate(extraits):
            nf = normalises[idx] if idx < len(normalises) else {}
            writer.writerow(
                {
                    "label": ch.get("label") or "",
                    "field_id": ch.get("field_id") or "",
                    "recognition_status": ch.get("status") or "",
                    "original_value": ch.get("value") if ch.get("value") is not None else "",
                    "original_unit": ch.get("unit") or "",
                    "normalized_value": nf.get("normalized_value") if nf.get("normalized_value") is not None else "",
                    "normalized_unit": nf.get("normalized_unit") or "",
                    "normalization_status": nf.get("status") or "",
                    "reason": nf.get("reason") or "",
                    "source": ch.get("source") or "",
                }
            )


def _ecrire_rapport_pdf(cas: dict, dossier: str, config: dict | None = None) -> bool:
    """Écrit ``rapport.pdf`` (LaTeX une page) dans le dossier d'archive sans bloquer en cas d'échec."""
    try:
        res = pdf_report.generer_pdf_rapport(
            {"results": [cas], "summary": {}},
            os.path.join(dossier, "rapport.pdf"),
            config=config or {},
        )
        return bool(res.get("success"))
    except Exception:
        return False


def _synchroniser_index(racine: str, entries: list[dict]) -> None:
    index_path = os.path.join(racine, "index.json")
    with open(index_path, "w", encoding="utf-8") as f:
        json.dump(
            {"disclaimer": DISCLAIMER, "total": len(entries), "saves": entries},
            f,
            ensure_ascii=False,
            indent=2,
        )

    csv_path = os.path.join(racine, "historique.csv")
    colonnes = [
        "save_id",
        "added_at",
        "bucket",
        "case_id",
        "profile_id",
        "status",
        "ocr_source",
        "nb_fields",
        "nb_issues",
        "nb_corrections",
        "has_image",
        "folder",
    ]
    with open(csv_path, "w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=colonnes)
        writer.writeheader()
        for e in entries:
            writer.writerow({k: e.get(k, "") for k in colonnes})


def list_saved_cases(config: dict | None = None, bucket: str | None = None) -> list[dict]:
    """Retourne les sauvegardes (toutes, ou filtrées par ``bucket`` : ``'verifies'`` / ``'a_verifier'``)."""
    racine = _racine_sauvegardes(config)
    index_path = os.path.join(racine, "index.json")
    if not os.path.isfile(index_path):
        return []
    try:
        with open(index_path, "r", encoding="utf-8") as f:
            data = json.load(f)
        saves = list((data.get("saves") if isinstance(data, dict) else []) or [])
    except (OSError, json.JSONDecodeError):
        return []

    if bucket:
        return [s for s in saves if s.get("bucket") == bucket]
    return saves


def load_saved_case(save_id: str, config: dict | None = None) -> dict | None:
    dossier = get_save_folder(save_id, config)
    if not dossier:
        return None
    data_path = os.path.join(dossier, "case_data.json")
    if not os.path.isfile(data_path):
        return None
    try:
        with open(data_path, "r", encoding="utf-8") as f:
            return json.load(f)
    except (OSError, json.JSONDecodeError):
        return None


def save_complete_case(
    case_result: dict,
    config: dict | None = None,
    image_path: str | None = None,
    image_bytes: bytes | None = None,
    image_filename: str | None = None,
    profile_id: str | None = None,
) -> dict:
    """Sauvegarde complète classée automatiquement dans ``verifies/`` ou ``a_verifier/``."""
    racine = _racine_sauvegardes(config)
    now = datetime.datetime.now()
    horodatage = now.strftime("%Y%m%d_%H%M%S")
    added_at = now.strftime("%Y-%m-%d %H:%M:%S")

    statut = case_result.get("status") or ""
    bucket = _bucket_pour_statut(statut)

    cid = _nettoyer_nom(case_result.get("case_id") or "CASE")
    save_id = f"{cid}_{horodatage}"
    dossier = os.path.join(racine, bucket, save_id)
    compteur = 1
    while os.path.exists(dossier):
        save_id = f"{cid}_{horodatage}_{compteur}"
        dossier = os.path.join(racine, bucket, save_id)
        compteur += 1
    os.makedirs(dossier, exist_ok=True)

    # 1. Image d'origine
    nom_img_sauve = ""
    if image_bytes is not None:
        ext = os.path.splitext(image_filename or "image.jpg")[1].lower() or ".jpg"
        nom_img_sauve = f"original_image{ext}"
        with open(os.path.join(dossier, nom_img_sauve), "wb") as f:
            f.write(image_bytes)
    elif image_path and os.path.isfile(image_path):
        ext = os.path.splitext(image_path)[1].lower() or ".jpg"
        nom_img_sauve = f"original_image{ext}"
        shutil.copy2(image_path, os.path.join(dossier, nom_img_sauve))

    # 2. Texte brut OCR / transcription
    tr = case_result.get("text_result") or {}
    with open(os.path.join(dossier, "raw_ocr_text.txt"), "w", encoding="utf-8") as f:
        f.write(tr.get("text") or "")

    # 3. Rapport texte officiel
    with open(os.path.join(dossier, "rapport.txt"), "w", encoding="utf-8") as f:
        f.write(reporting.build_case_report(case_result))

    # 4. Tableau CSV des champs
    _ecrire_fields_csv(case_result, os.path.join(dossier, "fields.csv"))

    # 5. Résumé HTML
    with open(os.path.join(dossier, "rapport_email.html"), "w", encoding="utf-8") as f:
        f.write(_construire_html_dossier(case_result, added_at))

    # 6. Paquet JSON complet
    prof = profile_id or case_result.get("profile_id") or ""
    paquet_json = {
        "save_id": save_id,
        "added_at": added_at,
        "bucket": bucket,
        "disclaimer": DISCLAIMER,
        "case_id": case_result.get("case_id") or cid,
        "profile_id": prof,
        "image_file": nom_img_sauve or None,
        "status": statut,
        "text_result": tr,
        "original_extracted_fields": list(case_result.get("extracted_fields") or []),
        "extracted_fields": list(case_result.get("extracted_fields") or []),
        "normalized_fields": list(case_result.get("normalized_fields") or []),
        "issues": list(case_result.get("issues") or []),
        "rule_traces": list(case_result.get("rule_traces") or []),
        "warnings": list(case_result.get("warnings") or []),
        "corrections_history": [],
    }
    with open(os.path.join(dossier, "case_data.json"), "w", encoding="utf-8") as f:
        json.dump(paquet_json, f, ensure_ascii=False, indent=2)

    # 7. Rapport PDF LaTeX (doc.tex, une page)
    _ecrire_rapport_pdf({**case_result, "case_id": paquet_json["case_id"]}, dossier, config)

    entree = {
        "save_id": save_id,
        "added_at": added_at,
        "bucket": bucket,
        "case_id": paquet_json["case_id"],
        "profile_id": prof,
        "status": statut,
        "ocr_source": tr.get("source") or "unknown",
        "nb_fields": len(paquet_json["extracted_fields"]),
        "nb_issues": len(paquet_json["issues"]),
        "nb_corrections": 0,
        "has_image": bool(nom_img_sauve),
        "folder": os.path.relpath(dossier, PROJECT_DIR),
    }
    entries = list_saved_cases(config)
    entries.insert(0, entree)
    _synchroniser_index(racine, entries)
    return entree


def _construire_champs_depuis_edits(edited_fields: list[dict], label_index: dict) -> list[dict]:
    """Convertit les champs saisis dans le formulaire de vérification en champs extraits standard."""
    champs: list[dict] = []
    for item in edited_fields or []:
        val_str = str(item.get("value") or "").strip()
        if not val_str:
            continue
        label = str(item.get("label") or item.get("field_id") or "").strip()
        fid = (item.get("field_id") or "").strip() or None
        if not fid and label:
            cle = " ".join(label.split()).lower()
            cible = label_index.get(cle)
            if isinstance(cible, str):
                fid = cible
        unit_str = str(item.get("unit") or "").strip() or None
        try:
            nombre = float(val_str.replace(",", "."))
        except ValueError:
            nombre = None
        champs.append(
            {
                "label": label or (fid or ""),
                "field_id": fid,
                "value": val_str,
                "unit": unit_str,
                "number": nombre,
                "status": "recognized" if fid else "unknown",
                "source": item.get("source") or f"{label} : {val_str} {unit_str or ''}".strip(),
            }
        )
    return champs


def preview_verification(paquet: dict, edited_fields: list[dict], config: dict) -> dict:
    """Vérifie toutes les règles en mémoire sur les champs modifiés SANS sauvegarder.

    Returns:
        Un dictionnaire contenant ``extracted_fields``, ``normalized_fields``,
        ``issues``, ``rule_traces``, ``status`` et ``is_valid`` (True si
        ``COHERENT_SELON_REGLES`` et 0 problème).
    """
    catalogue = normalization.load_field_catalog(config)
    label_index = normalization.build_label_index(catalogue)
    units = config.get("units") or []
    conversions = config.get("conversions") or []
    rules = validation.load_rules(config)

    champs = _construire_champs_depuis_edits(edited_fields, label_index)
    normalises = normalization.normalize_fields(champs, units, conversions)

    # S'assurer que text_result est exploitable si l'utilisateur a saisi des champs manuellement
    tr = dict(paquet.get("text_result") or {})
    if champs and (not tr.get("success") or not (tr.get("text") or "").strip()):
        tr["success"] = True
        tr["text"] = "\n".join(c.get("source") or "" for c in champs)

    case_simule = {
        "case_id": paquet.get("case_id") or "",
        "profile_id": paquet.get("profile_id") or "",
        "text_result": tr,
        "extracted_fields": champs,
        "normalized_fields": normalises,
        "issues": [],
        "rule_traces": [],
        "status": "",
        "warnings": list(paquet.get("warnings") or []),
    }
    valide = validation.validate_case(case_simule, rules)
    issues = valide.get("issues") or []
    statut = valide.get("status") or ""

    return {
        "extracted_fields": champs,
        "normalized_fields": normalises,
        "issues": issues,
        "rule_traces": valide.get("rule_traces") or [],
        "status": statut,
        "text_result": tr,
        "is_valid": statut == COHERENT_SELON_REGLES and len(issues) == 0,
    }


def promote_to_verified(save_id: str, edited_fields: list[dict], config: dict) -> dict | None:
    """Sauvegarde les corrections vérifiées et déplace le dossier de ``a_verifier/`` vers ``verifies/``."""
    racine = _racine_sauvegardes(config)
    ancien_dossier = get_save_folder(save_id, config)
    paquet = load_saved_case(save_id, config)
    if not ancien_dossier or paquet is None:
        return None

    verif = preview_verification(paquet, edited_fields, config)
    maintenant = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    # Journaliser la correction sans toucher original_extracted_fields
    historique = list(paquet.get("corrections_history") or [])
    historique.append(
        {
            "timestamp": maintenant,
            "previous_status": paquet.get("status"),
            "new_status": verif["status"],
            "fields_count": len(verif["extracted_fields"]),
        }
    )

    nouveau_bucket = _bucket_pour_statut(verif["status"])
    nouveau_dossier = os.path.join(racine, nouveau_bucket, save_id)

    if os.path.abspath(ancien_dossier) != os.path.abspath(nouveau_dossier):
        if os.path.exists(nouveau_dossier):
            shutil.rmtree(nouveau_dossier)
        shutil.move(ancien_dossier, nouveau_dossier)

    paquet["bucket"] = nouveau_bucket
    paquet["verified_at"] = maintenant
    paquet["text_result"] = verif["text_result"]
    paquet["extracted_fields"] = verif["extracted_fields"]
    paquet["normalized_fields"] = verif["normalized_fields"]
    paquet["issues"] = verif["issues"]
    paquet["rule_traces"] = verif["rule_traces"]
    paquet["status"] = verif["status"]
    paquet["corrections_history"] = historique

    with open(os.path.join(nouveau_dossier, "case_data.json"), "w", encoding="utf-8") as f:
        json.dump(paquet, f, ensure_ascii=False, indent=2)
    with open(os.path.join(nouveau_dossier, "rapport.txt"), "w", encoding="utf-8") as f:
        f.write(reporting.build_case_report(paquet))
    _ecrire_fields_csv(paquet, os.path.join(nouveau_dossier, "fields.csv"))
    with open(os.path.join(nouveau_dossier, "rapport_email.html"), "w", encoding="utf-8") as f:
        f.write(_construire_html_dossier(paquet, maintenant))
    _ecrire_rapport_pdf({**paquet, "image_name": paquet.get("image_file") or paquet.get("case_id")}, nouveau_dossier, config)

    entries = list_saved_cases(config)
    for e in entries:
        if e.get("save_id") == save_id:
            e["bucket"] = nouveau_bucket
            e["status"] = verif["status"]
            e["nb_fields"] = len(verif["extracted_fields"])
            e["nb_issues"] = len(verif["issues"])
            e["nb_corrections"] = len(historique)
            e["folder"] = os.path.relpath(nouveau_dossier, PROJECT_DIR)
            break
    _synchroniser_index(racine, entries)

    return paquet


def build_save_zip_bytes(save_id: str, config: dict | None = None) -> bytes:
    dossier = get_save_folder(save_id, config)
    tampon = io.BytesIO()
    if not dossier or not os.path.isdir(dossier):
        return b""
    with zipfile.ZipFile(tampon, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for nom in sorted(os.listdir(dossier)):
            chemin = os.path.join(dossier, nom)
            if os.path.isfile(chemin):
                zf.write(chemin, arcname=os.path.join(save_id, nom))
    return tampon.getvalue()


def delete_saved_case(save_id: str, config: dict | None = None) -> bool:
    racine = _racine_sauvegardes(config)
    dossier = get_save_folder(save_id, config)
    if dossier and os.path.isdir(dossier):
        shutil.rmtree(dossier)
    entries = [e for e in list_saved_cases(config) if e.get("save_id") != save_id]
    _synchroniser_index(racine, entries)
    return True
