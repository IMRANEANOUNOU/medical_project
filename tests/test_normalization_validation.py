"""Tests unitaires et d'intégration de normalization.py et validation.py (Développeur B)."""

from __future__ import annotations

import pytest

import extraction
import normalization
import pipeline
import validation
from common import (
    A_VERIFIER,
    COHERENT_SELON_REGLES,
    NON_EVALUABLE,
    REJETE,
)


def _sample_config() -> dict:
    return {
        "fields": [
            {
                "field_id": "glucose",
                "labels": ["Glycémie", "Glycemie"],
                "synonyms": ["Glucose"],
                "dimension": "mass_concentration",
                "accepted_units": ["g/L", "mg/dL"],
            },
            {
                "field_id": "temperature",
                "labels": ["Température"],
                "synonyms": ["Temp"],
                "dimension": "temperature",
                "accepted_units": ["C", "F"],
            },
            {
                "field_id": "fasting",
                "labels": ["À jeun"],
                "synonyms": ["Jeûne"],
                "dimension": "boolean",
                "accepted_units": [],
            },
        ],
        "units": [
            {"symbol": "g/L", "dimension": "mass_concentration"},
            {"symbol": "mg/dL", "dimension": "mass_concentration"},
            {"symbol": "C", "dimension": "temperature"},
            {"symbol": "F", "dimension": "temperature"},
            {"symbol": "kg", "dimension": "mass"},
        ],
        "conversions": [
            {"from": "mg/dL", "to": "g/L", "factor": 0.01, "offset": 0.0},
            {"from": "F", "to": "C", "factor": 5 / 9, "offset": -32 * 5 / 9},
        ],
        "rules": [
            {
                "rule_id": "RULE_MISSING_REQUIRED_FIELD",
                "enabled": True,
                "category": "missing_field",
                "required_fields": ["glucose", "temperature"],
                "action": A_VERIFIER,
            },
            {
                "rule_id": "RULE_UNKNOWN_UNIT",
                "enabled": True,
                "category": "unknown_unit",
                "action": A_VERIFIER,
            },
            {
                "rule_id": "RULE_CONTRADICTORY_VALUES",
                "enabled": True,
                "category": "contradictory_values",
                "action": A_VERIFIER,
            },
            {
                "rule_id": "RULE_DISABLED_EXAMPLE",
                "enabled": False,
                "category": "unknown_unit",
                "action": A_VERIFIER,
            },
        ],
    }


# ---------------------------------------------------------------------------
# Tests normalization.py
# ---------------------------------------------------------------------------


def test_load_field_catalog_and_empty():
    cfg = _sample_config()
    cat = normalization.load_field_catalog(cfg)
    assert set(cat.keys()) == {"glucose", "temperature", "fasting"}
    assert cat["glucose"]["dimension"] == "mass_concentration"
    assert normalization.load_field_catalog({}) == {}
    assert normalization.load_field_catalog({"fields": []}) == {}


def test_build_label_index_and_collision():
    cat = normalization.load_field_catalog(_sample_config())
    idx = normalization.build_label_index(cat)
    assert idx["glycémie"] == "glucose"
    assert idx["glucose"] == "glucose"
    assert idx["temp"] == "temperature"
    assert idx["à jeun"] == "fasting"
    assert normalization.build_label_index({}) == {}

    # Collision entre deux champs sur le même synonyme -> liste d'identifiants
    cat_collision = {
        "champ_a": {"labels": ["Score"], "synonyms": []},
        "champ_b": {"labels": ["score"], "synonyms": []},
    }
    idx_col = normalization.build_label_index(cat_collision)
    assert idx_col["score"] == ["champ_a", "champ_b"]


def test_is_known_unit():
    units = _sample_config()["units"]
    assert normalization.is_known_unit("mg/dL", units) is True
    assert normalization.is_known_unit("C", units) is True
    assert normalization.is_known_unit("xyz", units) is False
    assert normalization.is_known_unit("", units) is False
    assert normalization.is_known_unit("mg/dL", []) is False


def test_convert_value_configured_and_blocked():
    convs = _sample_config()["conversions"]

    # Conversion linéaire simple : 105 mg/dL -> 1.05 g/L
    res = normalization.convert_value(105.0, "mg/dL", "g/L", convs)
    assert res["status"] == "converted"
    assert res["value"] == pytest.approx(1.05)
    assert res["reason"] is None

    # Conversion affine : 98.6 F -> 37.0 C
    res_temp = normalization.convert_value(98.6, "F", "C", convs)
    assert res_temp["status"] == "converted"
    assert res_temp["value"] == pytest.approx(37.0)

    # Même unité -> inchangée
    res_same = normalization.convert_value(1.2, "g/L", "g/L", convs)
    assert res_same["status"] == "converted"
    assert res_same["value"] == pytest.approx(1.2)

    # Conversion non configurée -> bloquée sans exception
    res_blocked = normalization.convert_value(10.0, "kg", "g/L", convs)
    assert res_blocked["status"] == "blocked"
    assert res_blocked["value"] is None
    assert res_blocked["reason"] is not None


def test_normalize_field_and_fields():
    cfg = _sample_config()
    units = cfg["units"]
    convs = cfg["conversions"]

    f_conv = {"label": "Glycémie", "field_id": "glucose", "value": "105", "unit": "mg/dL", "number": 105.0}
    n_conv = normalization.normalize_field(f_conv, units, convs)
    assert n_conv["status"] == "converted"
    assert n_conv["normalized_value"] == pytest.approx(1.05)
    assert n_conv["normalized_unit"] == "g/L"
    assert n_conv["value"] == "105" and n_conv["unit"] == "mg/dL"

    # Unité inconnue -> bloquée, valeur d'origine conservée
    f_unk = {"label": "Glycémie", "field_id": "glucose", "value": "1.2", "unit": "xyz", "number": 1.2}
    n_unk = normalization.normalize_field(f_unk, units, convs)
    assert n_unk["status"] == "blocked"
    assert n_unk["normalized_value"] is None
    assert n_unk["value"] == "1.2" and n_unk["unit"] == "xyz"

    # Champ Oui/Non sans nombre ni unité -> not_requested
    f_bool = {"label": "À jeun", "field_id": "fasting", "value": "Oui", "unit": None, "number": None}
    n_bool = normalization.normalize_field(f_bool, units, convs)
    assert n_bool["status"] == "not_requested"
    assert n_bool["value"] == "Oui"

    # Dimension incompatible explicitement demandée -> bloqué
    f_dim = {
        "label": "Glycémie",
        "field_id": "glucose",
        "value": "2",
        "unit": "kg",
        "number": 2.0,
        "target_unit": "g/L",
    }
    n_dim = normalization.normalize_field(f_dim, units, convs)
    assert n_dim["status"] == "blocked"
    assert "dimensions différentes" in (n_dim["reason"] or "")

    assert normalization.normalize_fields([], units, convs) == []
    assert len(normalization.normalize_fields([f_conv, f_unk, f_bool], units, convs)) == 3


# ---------------------------------------------------------------------------
# Tests validation.py
# ---------------------------------------------------------------------------


def test_load_rules_filters_disabled():
    rules = validation.load_rules(_sample_config())
    assert len(rules) == 3
    assert all(r["enabled"] is True for r in rules)
    assert validation.load_rules({}) == []


def test_load_expected_statuses_and_missing_file(tmp_path):
    csv_file = tmp_path / "expected.csv"
    csv_file.write_text(
        "case_id,expected_status,notes\n"
        "CASE_001,COHERENT_SELON_REGLES,ok\n"
        "CASE_002,,vide\n",
        encoding="utf-8",
    )
    loaded = validation.load_expected_statuses(str(csv_file))
    assert loaded == {"CASE_001": "COHERENT_SELON_REGLES", "CASE_002": ""}

    with pytest.raises(FileNotFoundError):
        validation.load_expected_statuses(str(tmp_path / "inexistant.csv"))


def test_find_missing_unknown_and_contradictory():
    cfg = _sample_config()
    rules = validation.load_rules(cfg)

    fields = [
        {"label": "Température", "field_id": "temperature", "value": "37.0", "unit": "C", "number": 37.0, "source": "L1"},
        {"label": "Température", "field_id": "temperature", "value": "39.8", "unit": "C", "number": 39.8, "source": "L2"},
        {"label": "À jeun", "field_id": "fasting", "value": "Oui", "unit": None, "number": None, "source": "L3"},
        {"label": "À jeun", "field_id": "fasting", "value": "Non", "unit": None, "number": None, "source": "L4"},
    ]
    norm_fields = [
        {"label": "Poids", "field_id": "weight", "value": "70", "unit": "xyz", "normalized_value": None, "normalized_unit": None, "status": "blocked", "reason": "Unité inconnue : 'xyz'"},
    ]

    missing = validation.find_missing_required_fields(fields, rules)
    assert len(missing) == 1
    assert missing[0]["code"] == "MISSING_REQUIRED_FIELD"
    assert missing[0]["field_id"] == "glucose"

    unknown = validation.find_unknown_units(norm_fields, rules)
    assert len(unknown) == 1
    assert unknown[0]["code"] == "UNKNOWN_UNIT"

    contra = validation.find_contradictory_values(fields, rules)
    assert len(contra) == 2
    assert all(c["code"] == "CONTRADICTORY_VALUES" for c in contra)
    # Vérifier que les valeurs d'origine sont conservées dans le message
    msgs = " ".join(c["message"] for c in contra)
    assert "37.0" in msgs and "39.8" in msgs
    assert "Oui" in msgs and "Non" in msgs

    all_issues = validation.build_issues(fields, norm_fields, rules)
    assert len(all_issues) == 4


def test_evaluate_rules_and_unknown_category():
    rules = validation.load_rules(_sample_config())
    rules.append({"rule_id": "RULE_CUSTOM", "enabled": True, "category": "categorie_inconnue"})

    traces = validation.evaluate_rules(rules, {"fields": [], "normalized_fields": []})
    assert len(traces) == 4
    by_id = {t["rule_id"]: t for t in traces}
    assert by_id["RULE_MISSING_REQUIRED_FIELD"]["triggered"] is True
    assert by_id["RULE_UNKNOWN_UNIT"]["triggered"] is False
    assert by_id["RULE_CUSTOM"]["triggered"] is False


def test_compute_status_and_validate_case():
    rules = validation.load_rules(_sample_config())

    # Texte absent -> NON_EVALUABLE
    assert validation.compute_status([], {"text": "", "success": False, "errors": []}, rules) == NON_EVALUABLE

    # Fichier corrompu -> REJETE
    assert (
        validation.compute_status(
            [], {"text": "", "success": False, "errors": ["Image corrompue ou illisible"]}, rules
        )
        == REJETE
    )

    # Dossier cohérent -> COHERENT_SELON_REGLES
    case_ok = {
        "case_id": "CASE_OK",
        "text_result": {"text": "Glycémie : 1.0 g/L\nTempérature : 37 C", "success": True},
        "extracted_fields": [
            {"label": "Glycémie", "field_id": "glucose", "value": "1.0", "unit": "g/L", "number": 1.0},
            {"label": "Température", "field_id": "temperature", "value": "37", "unit": "C", "number": 37.0},
        ],
        "normalized_fields": [
            {"label": "Glycémie", "field_id": "glucose", "value": "1.0", "unit": "g/L", "normalized_value": 1.0, "normalized_unit": "g/L", "status": "not_requested", "reason": None},
            {"label": "Température", "field_id": "temperature", "value": "37", "unit": "C", "normalized_value": 37.0, "normalized_unit": "C", "status": "not_requested", "reason": None},
        ],
    }
    res_ok = validation.validate_case(case_ok, rules)
    assert res_ok["status"] == COHERENT_SELON_REGLES
    assert res_ok["issues"] == []

    # Dossier incomplet -> A_VERIFIER
    case_incomplete = dict(case_ok)
    case_incomplete["extracted_fields"] = [case_ok["extracted_fields"][0]]
    res_inc = validation.validate_case(case_incomplete, rules)
    assert res_inc["status"] == A_VERIFIER
    assert len(res_inc["issues"]) == 1


def test_compare_expected_status():
    ref = {"CASE_001": COHERENT_SELON_REGLES, "CASE_002": A_VERIFIER, "CASE_003": ""}

    c1 = validation.compare_expected_status("CASE_001", COHERENT_SELON_REGLES, ref)
    assert c1["match"] is True

    c2 = validation.compare_expected_status("CASE_002", COHERENT_SELON_REGLES, ref)
    assert c2["match"] is False
    assert "Écart" in c2["explanation"]

    c3 = validation.compare_expected_status("CASE_003", A_VERIFIER, ref)
    assert c3["match"] is False
    assert "Aucun statut attendu" in c3["explanation"]


def test_integration_with_extraction_and_pipeline(tmp_path):
    """Vérifie l'enchaînement réel extraction -> normalization -> validation via pipeline."""
    trans_dir = tmp_path / "transcriptions"
    trans_dir.mkdir()
    (trans_dir / "CASE_T1.txt").write_text(
        "Glycémie : 110 mg/dL\nTempérature : 98.6 F\nÀ jeun : Oui\n",
        encoding="utf-8",
    )

    cfg = _sample_config()
    cfg["paths"] = {
        "images_dir": str(tmp_path / "images"),
        "transcriptions_dir": str(trans_dir),
        "outputs_dir": str(tmp_path / "outputs"),
    }
    cfg["ocr"] = {"enabled": False, "language": "fra+eng"}

    cat = normalization.load_field_catalog(cfg)
    label_index = normalization.build_label_index(cat)
    rules = validation.load_rules(cfg)

    case_row = {
        "case_id": "CASE_T1",
        "image_path": "",
        "transcription_path": str(trans_dir / "CASE_T1.txt"),
    }
    res = pipeline.process_case(case_row, cfg, label_index, rules)
    assert res["status"] == COHERENT_SELON_REGLES
    assert res["issues"] == []
    norm_by_label = {f["label"]: f for f in res["normalized_fields"]}
    assert norm_by_label["Glycémie"]["normalized_value"] == pytest.approx(1.10)
    assert norm_by_label["Température"]["normalized_value"] == pytest.approx(37.0)
    assert norm_by_label["À jeun"]["status"] == "not_requested"
