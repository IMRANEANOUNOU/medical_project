"""Tests d'intégration de bout en bout sur le vrai jeu de 40 dossiers fictifs.

Contrairement aux tests unitaires d'A et de B, ces tests n'utilisent aucune
fonction de substitution : ``extraction``, ``normalization`` et ``validation``
sont réellement enchaînés par ``pipeline`` sur les fichiers de ``data/``.
"""

from __future__ import annotations

import csv
import json
import os

import pytest

import common
import documents
import normalization
import pipeline
import validation
from common import (
    A_VERIFIER,
    COHERENT_SELON_REGLES,
    DISCLAIMER,
    NON_EVALUABLE,
    REJETE,
)


@pytest.fixture
def config_dataset(tmp_path):
    """Charge la vraie configuration en redirigeant les sorties vers ``tmp_path``.

    L'OCR est désactivé pour que le test de masse soit rapide et déterministe
    (que Tesseract soit installé ou non) : la transcription de secours est lue.
    Un test séparé vérifie le chemin OCR actif sur des cas ciblés.
    """
    cfg = common.load_config("config.json")
    cfg["ocr"] = dict(cfg.get("ocr") or {}, enabled=False)
    cfg["paths"] = dict(cfg["paths"], outputs_dir=str(tmp_path / "outputs"))
    return cfg


def _resultats_par_id(results: list[dict]) -> dict[str, dict]:
    return {r["case_id"]: r for r in results}


def test_full_dataset_40_cases_match_expected(config_dataset, tmp_path):
    """Les 40 dossiers réels donnent exactement les statuts attendus (40/40)."""
    # Exécuter le pipeline à partir d'un fichier de configuration temporaire.
    cfg_path = tmp_path / "config_test.json"
    cfg_path.write_text(json.dumps(config_dataset), encoding="utf-8")
    sortie = pipeline.run_pipeline(str(cfg_path))

    results = sortie["results"]
    summary = sortie["summary"]
    assert len(results) == 40
    assert summary["total"] == 40
    assert len(summary["comparisons"]) == 40

    # Avec l'OCR désactivé, 39 dossiers ont le statut attendu ; CASE_036 (image
    # corrompue sans transcription) n'est inspecté qu'en chemin OCR et vaut alors
    # NON_EVALUABLE (faute de texte). On vérifie ensuite CASE_036 avec OCR actif.
    non_conformes = [c for c in summary["comparisons"] if not c["match"]]
    assert len(non_conformes) == 1
    assert non_conformes[0]["case_id"] == "CASE_036"

    cfg_ocr = dict(config_dataset, ocr={"enabled": True, "language": "fra+eng"})
    manifest_lignes = common.load_csv_rows(common.resolve_path(cfg_ocr, "manifest"))
    ligne_36 = next(r for r in manifest_lignes if r["case_id"] == "CASE_036")
    cat = normalization.load_field_catalog(cfg_ocr)
    label_index = normalization.build_label_index(cat)
    rules = validation.load_rules(cfg_ocr)
    r36_ocr = pipeline.process_case(ligne_36, cfg_ocr, label_index, rules)
    assert r36_ocr["status"] == REJETE

    expected = validation.load_expected_statuses(common.resolve_path(cfg_ocr, "expected_status"))
    par_id_complet = _resultats_par_id(results)
    par_id_complet["CASE_036"] = r36_ocr
    for cid, attendu in expected.items():
        obtenu = par_id_complet[cid]["status"]
        assert validation.compare_expected_status(cid, obtenu, expected)["match"] is True, (
            f"{cid}: attendu {attendu}, obtenu {obtenu}"
        )

    # Statuts du fichier de sortie avec OCR désactivé (CASE_036 non inspecté) :
    # 16 COHERENT, 20 A_VERIFIER, 4 NON_EVALUABLE (dont CASE_036), 0 REJETE.
    assert summary["by_status"] == {
        COHERENT_SELON_REGLES: 16,
        A_VERIFIER: 20,
        NON_EVALUABLE: 4,
        REJETE: 0,
    }

    par_id = _resultats_par_id(results)

    # Calculs de conversion : valeur d'origine conservée + valeur normalisée.
    r2 = par_id["CASE_002"]
    temp2 = next(f for f in r2["normalized_fields"] if f.get("field_id") == "temperature")
    assert temp2["value"] == "98.6" and temp2["unit"] == "F"
    assert temp2["normalized_value"] == pytest.approx(37.0)
    assert temp2["normalized_unit"] == "C"

    r12 = par_id["CASE_012"]
    gluc12 = next(f for f in r12["normalized_fields"] if f.get("field_id") == "glucose")
    assert gluc12["normalized_value"] == pytest.approx(1.05)
    assert gluc12["normalized_unit"] == "g/L"
    assert gluc12["value"] == "105" and gluc12["unit"] == "mg/dL"
    jeun12 = next(f for f in r12["normalized_fields"] if f.get("field_id") == "fasting")
    assert jeun12["value"] == "Oui" and jeun12["status"] == "not_requested"

    # Scénario sujet n° 9 (1) : une unité inconnue ou incompatible bloque le calcul.
    for cid in ("CASE_005", "CASE_015", "CASE_016", "CASE_025", "CASE_033", "CASE_038"):
        blocages = [f for f in par_id[cid]["normalized_fields"] if f["status"] == "blocked"]
        assert blocages, f"Aucun blocage attendu pour {cid}"
        assert all(f["normalized_value"] is None for f in blocages)
        traces = {t["rule_id"]: t for t in par_id[cid]["rule_traces"]}
        assert traces["RULE_UNKNOWN_UNIT"]["triggered"] is True

    # Scénario sujet n° 9 (2) : un dossier incomplet reste à vérifier (A_VERIFIER).
    for cid, fid in (
        ("CASE_004", "weight"),
        ("CASE_014", "glucose"),
        ("CASE_024", "spo2"),
        ("CASE_032", "pain_score"),
    ):
        r = par_id[cid]
        assert r["status"] == A_VERIFIER
        assert any(
            i["code"] == "MISSING_REQUIRED_FIELD" and i["field_id"] == fid
            for i in r["issues"]
        )
        traces = {t["rule_id"]: t for t in r["rule_traces"]}
        assert traces["RULE_MISSING_REQUIRED_FIELD"]["triggered"] is True

    # Contradictions : valeurs d'origine conservées, jamais arbitrées.
    r18 = par_id["CASE_018"]
    valeurs_jeun = [
        f["value"] for f in r18["extracted_fields"] if f.get("field_id") == "fasting"
    ]
    assert valeurs_jeun == ["Oui", "Non"]
    assert r18["status"] == A_VERIFIER

    # Inconnu : un champ non reconnu n'est jamais supprimé ni bloqué de force.
    r19 = par_id["CASE_019"]
    codes_tube = [f for f in r19["extracted_fields"] if f["label"] == "Code tube"]
    assert len(codes_tube) == 1
    assert codes_tube[0]["field_id"] is None
    assert codes_tube[0]["value"] == "T-12"
    assert r19["status"] == COHERENT_SELON_REGLES

    # Cas sans profil : non rejeté automatiquement.
    assert par_id["CASE_037"]["status"] == COHERENT_SELON_REGLES

    # Livrables écrits et avertissement obligatoire présent partout.
    out_dir = config_dataset["paths"]["outputs_dir"]
    rapport_global = open(os.path.join(out_dir, "rapport_global.txt"), encoding="utf-8").read()
    assert DISCLAIMER in rapport_global
    assert DISCLAIMER in open(os.path.join(out_dir, "brouillon_email.txt"), encoding="utf-8").read()

    for i in range(1, 41):
        cid = f"CASE_{i:03d}"
        contenu = open(os.path.join(out_dir, "rapports", f"{cid}.txt"), encoding="utf-8").read()
        assert DISCLAIMER in contenu
        assert par_id[cid]["status"] in contenu

    with open(os.path.join(out_dir, "resultats.csv"), encoding="utf-8", newline="") as f:
        lignes_csv = list(csv.DictReader(f))
    assert len(lignes_csv) == 40

    data_json = json.load(open(os.path.join(out_dir, "resultats.json"), encoding="utf-8"))
    assert data_json["disclaimer"] == DISCLAIMER

    assert os.path.getsize(os.path.join(out_dir, "statuts.png")) > 0
    assert os.path.getsize(os.path.join(out_dir, "problemes.png")) > 0


def test_duplicate_image_sha256_detected_without_status_change(config_dataset):
    """CASE_010 est un doublon binaire de CASE_001 : détecté, sans changer le statut."""
    manifest = common.load_csv_rows(common.resolve_path(config_dataset, "manifest"))
    images = [
        os.path.join(common.PROJECT_DIR, r["image_path"])
        for r in manifest
        if r.get("image_path") and os.path.isfile(os.path.join(common.PROJECT_DIR, r["image_path"]))
    ]
    doublons = documents.find_duplicate_images(images)
    assert doublons, "Le doublon CASE_001 / CASE_010 doit être détecté par SHA-256"
    groupes_ids = sorted(
        sorted(os.path.splitext(os.path.basename(p))[0] for p in chemins)
        for chemins in doublons.values()
    )
    assert ["CASE_001", "CASE_010"] in groupes_ids


def test_ocr_active_paths_fallback_and_corrupted_rejected(config_dataset):
    """Avec l'OCR activé : secours automatique (CASE_009) et rejet isolé (CASE_036)."""
    cfg = dict(config_dataset, ocr={"enabled": True, "language": "fra+eng"})
    manifest = {
        r["case_id"]: r
        for r in common.load_csv_rows(common.resolve_path(cfg, "manifest"))
    }
    catalogue = normalization.load_field_catalog(cfg)
    label_index = normalization.build_label_index(catalogue)
    rules = validation.load_rules(cfg)

    r9 = pipeline.process_case(manifest["CASE_009"], cfg, label_index, rules)
    assert r9["text_result"]["source"] == "transcription_file"
    assert r9["status"] == COHERENT_SELON_REGLES

    # CASE_036 a des octets non image : Pillow échoue avant même l'appel à Tesseract,
    # donc le statut REJETE est obtenu que Tesseract soit installé ou non.
    r36 = pipeline.process_case(manifest["CASE_036"], cfg, label_index, rules)
    assert r36["status"] == REJETE
