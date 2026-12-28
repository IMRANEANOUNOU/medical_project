"""Tests de reporting.py, pipeline.py et main.py (Développeur A / intégration).

Les fonctions du Développeur B (``normalization.py``, ``validation.py``) ne sont
pas modifiées : les tests d'orchestration utilisent des fonctions de substitution
(monkeypatch) conformes aux contrats documentés, ou vérifient la tolérance de
l'orchestration aux exceptions levées par les modules non encore implémentés.
"""

import csv
import json
import os

import pytest

import common
import main as main_module
import normalization
import pipeline
import reporting
import validation
from common import (
    A_VERIFIER,
    COHERENT_SELON_REGLES,
    DISCLAIMER,
    NON_EVALUABLE,
    REJETE,
)


# ---------------------------------------------------------------------------
# reporting.py
# ---------------------------------------------------------------------------


def _exemple_case_result():
    return {
        "case_id": "CASE_001",
        "text_result": {
            "text": "CRP : 12 mg/L",
            "success": True,
            "source": "transcription_file",
            "warnings": ["OCR indisponible"],
            "errors": [],
        },
        "extracted_fields": [
            {
                "label": "CRP",
                "field_id": "CRP",
                "value": "12",
                "unit": "mg/L",
                "number": 12.0,
                "status": "recognized",
                "source": "CRP : 12 mg/L",
            },
            {
                "label": "InconnuXYZ",
                "field_id": None,
                "value": "3",
                "unit": "foo",
                "number": 3.0,
                "status": "unknown",
                "source": "InconnuXYZ : 3 foo",
            },
        ],
        "normalized_fields": [
            {
                "label": "CRP",
                "value": "12",
                "unit": "mg/L",
                "normalized_value": 12.0,
                "normalized_unit": "mg/L",
                "status": "not_requested",
                "reason": None,
            }
        ],
        "issues": [
            {
                "code": "UNKNOWN_UNIT",
                "severity": "warning",
                "message": "Unité inconnue foo",
                "field_id": None,
                "rule_id": "RULE_UNKNOWN_UNIT",
                "source": "InconnuXYZ : 3 foo",
            }
        ],
        "rule_traces": [
            {
                "rule_id": "RULE_UNKNOWN_UNIT",
                "triggered": True,
                "explanation": "Unité inconnue détectée",
                "field_id": None,
            },
            {
                "rule_id": "RULE_MISSING_REQUIRED_FIELD",
                "triggered": False,
                "explanation": "Rien à signaler",
                "field_id": None,
            },
        ],
        "status": A_VERIFIER,
        "warnings": [],
    }


def test_build_case_report_contains_everything_and_disclaimer():
    res = _exemple_case_result()
    txt = reporting.build_case_report(res)
    assert DISCLAIMER in txt
    assert "CASE_001" in txt
    assert A_VERIFIER in txt
    assert "CRP" in txt and "12" in txt and "mg/L" in txt
    assert "InconnuXYZ" in txt and "foo" in txt  # champ inconnu conservé et affiché
    assert "Unité inconnue foo" in txt
    assert "RULE_UNKNOWN_UNIT" in txt and "Unité inconnue détectée" in txt


def test_reporting_never_recomputes_status():
    res = _exemple_case_result()
    # Le dossier a des problèmes mais le moteur a fourni COHERENT_SELON_REGLES :
    # reporting doit afficher exactement ce statut sans le recalculer.
    res["status"] = COHERENT_SELON_REGLES
    txt = reporting.build_case_report(res)
    assert COHERENT_SELON_REGLES in txt
    assert "Statut de vérification (produit par le moteur de règles) : COHERENT_SELON_REGLES" in txt


def test_build_case_report_empty():
    txt = reporting.build_case_report({"case_id": "CASE_X", "status": NON_EVALUABLE})
    assert DISCLAIMER in txt
    assert "CASE_X" in txt and NON_EVALUABLE in txt
    assert "Aucun champ extrait" in txt


def test_build_summary_report_and_email():
    summary = {
        "total": 3,
        "by_status": {COHERENT_SELON_REGLES: 1, A_VERIFIER: 2},
        "issues_by_category": {"UNKNOWN_UNIT": 2},
        "comparisons": [
            {"case_id": "CASE_001", "expected": A_VERIFIER, "actual": A_VERIFIER, "match": True, "explanation": "ok"}
        ],
    }
    txt = reporting.build_summary_report(summary)
    assert DISCLAIMER in txt and "3" in txt and A_VERIFIER in txt

    vide = reporting.build_summary_report({})
    assert DISCLAIMER in vide and "Aucun dossier" in vide

    draft = reporting.build_email_draft(summary, "/chemin/vers/rapport_global.txt")
    assert set(draft.keys()) == {"subject", "body"}
    assert draft["subject"]
    assert "/chemin/vers/rapport_global.txt" in draft["body"]
    assert DISCLAIMER in draft["body"]
    assert A_VERIFIER in draft["body"]

    draft_vide = reporting.build_email_draft({}, "rapport.txt")
    assert DISCLAIMER in draft_vide["body"] and "rapport.txt" in draft_vide["body"]


def test_exports_csv_json_and_email_draft(tmp_path):
    rows = [{"case_id": "CASE_001", "status": A_VERIFIER}, {"case_id": "CASE_002", "status": REJETE, "extra": 1}]
    csv_path = str(tmp_path / "sous_dossier" / "out.csv")
    assert reporting.export_results_csv(rows, csv_path) == csv_path
    with open(csv_path, encoding="utf-8", newline="") as f:
        lu = list(csv.DictReader(f))
    assert lu[0]["case_id"] == "CASE_001" and lu[1]["extra"] == "1"
    assert len(lu) == 2

    empty_csv = str(tmp_path / "empty.csv")
    reporting.export_results_csv([], empty_csv)
    with open(empty_csv, encoding="utf-8", newline="") as f:
        lignes = f.read().splitlines()
        assert len(lignes) == 1  # en-tête uniquement
    with open(empty_csv, encoding="utf-8", newline="") as f:
        assert list(csv.DictReader(f)) == []

    json_path = str(tmp_path / "out.json")
    assert reporting.export_results_json({}, json_path) == json_path
    with open(json_path, encoding="utf-8") as f:
        assert json.load(f) == {}
    reporting.export_results_json({"clé": "éà"}, json_path)
    with open(json_path, encoding="utf-8") as f:
        assert json.load(f) == {"clé": "éà"}

    draft = {"subject": "Sujet test", "body": "Corps\nLigne 2"}
    txt_path = str(tmp_path / "mail.txt")
    assert reporting.save_email_draft(draft, txt_path) == txt_path
    reporting.save_email_draft({"subject": "Nouveau", "body": "Remplace"}, txt_path)
    contenu = open(txt_path, encoding="utf-8").read()
    assert "Nouveau" in contenu and "Sujet test" not in contenu


def test_charts(tmp_path):
    results = [{"status": A_VERIFIER}, {"status": A_VERIFIER}, {"status": REJETE}]
    p1 = str(tmp_path / "statuts.png")
    assert reporting.make_status_chart(results, p1) == p1
    assert os.path.getsize(p1) > 0

    p1_vide = str(tmp_path / "statuts_vide.png")
    reporting.make_status_chart([], p1_vide)
    assert os.path.getsize(p1_vide) > 0

    issues = [{"code": "UNKNOWN_UNIT"}, {"code": "UNKNOWN_UNIT"}, {"code": "MISSING_REQUIRED_FIELD"}]
    p2 = str(tmp_path / "issues.png")
    assert reporting.make_issue_chart(issues, p2) == p2
    assert os.path.getsize(p2) > 0

    p2_vide = str(tmp_path / "issues_vide.png")
    reporting.make_issue_chart([], p2_vide)
    assert os.path.getsize(p2_vide) > 0


# ---------------------------------------------------------------------------
# pipeline.py avec substitutions conformes aux contrats du Développeur B
# ---------------------------------------------------------------------------


@pytest.fixture
def fake_b_functions(monkeypatch):
    """Simule les fonctions de B selon leurs docstrings (sans toucher à ses fichiers)."""
    calls = {"normalize_fields_args": None, "validate_case_args": None}

    def fake_load_field_catalog(config):
        return {
            "CRP": {
                "labels": ["CRP", "Protéine C réactive"],
                "synonyms": ["C-Réactive"],
                "dimension": "concentration_massique",
                "accepted_units": ["mg/L"],
            }
        }

    def fake_build_label_index(catalog):
        idx = {}
        for fid, d in catalog.items():
            for lab in d["labels"] + d["synonyms"]:
                idx[" ".join(lab.lower().split())] = fid
        return idx

    def fake_normalize_fields(fields, units, conversions):
        calls["normalize_fields_args"] = (fields, units, conversions)
        out = []
        for f in fields:
            out.append(
                {
                    "label": f["label"],
                    "value": f["value"],
                    "unit": f["unit"],
                    "normalized_value": f["number"],
                    "normalized_unit": f["unit"],
                    "status": "not_requested" if f["unit"] == "mg/L" else "blocked",
                    "reason": None if f["unit"] == "mg/L" else "Unité inconnue",
                }
            )
        return out

    def fake_load_rules(config):
        return [r for r in config.get("rules", []) if r.get("enabled")]

    def fake_validate_case(case_result, rules):
        issues = []
        for nf in case_result.get("normalized_fields", []):
            if nf.get("status") == "blocked":
                issues.append(
                    {
                        "code": "UNKNOWN_UNIT",
                        "severity": "warning",
                        "message": nf.get("reason") or "Unité inconnue",
                        "field_id": None,
                        "rule_id": "RULE_UNKNOWN_UNIT",
                        "source": None,
                    }
                )
        traces = [{"rule_id": r["rule_id"], "triggered": bool(issues), "explanation": "trace", "field_id": None} for r in rules]
        tr = case_result.get("text_result") or {}
        if not tr.get("success") or not tr.get("text"):
            status = NON_EVALUABLE
        elif issues:
            status = A_VERIFIER
        else:
            status = COHERENT_SELON_REGLES
        res = dict(case_result)
        res.update({"issues": issues, "rule_traces": traces, "status": status})
        calls["validate_case_args"] = (case_result, rules)
        return res

    def fake_load_expected_statuses(path):
        rows = common.load_csv_rows(path)
        return {r["case_id"]: r.get("expected_status", "") for r in rows}

    def fake_compare_expected_status(case_id, actual_status, expected_statuses):
        expected = expected_statuses.get(case_id, "")
        if not expected:
            return {
                "case_id": case_id,
                "expected": expected,
                "actual": actual_status,
                "match": False,
                "explanation": "Aucun statut attendu de référence",
            }
        return {
            "case_id": case_id,
            "expected": expected,
            "actual": actual_status,
            "match": expected == actual_status,
            "explanation": "Comparaison effectuée",
        }

    monkeypatch.setattr(normalization, "load_field_catalog", fake_load_field_catalog)
    monkeypatch.setattr(normalization, "build_label_index", fake_build_label_index)
    monkeypatch.setattr(normalization, "normalize_fields", fake_normalize_fields)
    monkeypatch.setattr(validation, "load_rules", fake_load_rules)
    monkeypatch.setattr(validation, "validate_case", fake_validate_case)
    monkeypatch.setattr(validation, "load_expected_statuses", fake_load_expected_statuses)
    monkeypatch.setattr(validation, "compare_expected_status", fake_compare_expected_status)
    return calls


def test_process_case_end_to_end(tmp_path, fake_b_functions):
    tdir = tmp_path / "transcriptions"
    tdir.mkdir()
    (tdir / "CASE_001.txt").write_text("CRP : 15 mg/L\nChampX : 2 inconnue_unit", encoding="utf-8")
    cfg = {
        "paths": {"transcriptions_dir": str(tdir)},
        "ocr": {"enabled": True, "language": "fra"},
        "units": [{"unit": "mg/L"}],
        "conversions": [],
        "rules": [{"rule_id": "RULE_UNKNOWN_UNIT", "enabled": True, "category": "unknown_unit"}],
    }
    res = pipeline.process_case({"case_id": "CASE_001", "image_path": "", "transcription_path": ""}, cfg, {"crp": "CRP"}, cfg["rules"])

    assert res["case_id"] == "CASE_001"
    assert res["status"] == A_VERIFIER
    assert len(res["extracted_fields"]) == 2
    assert res["extracted_fields"][0]["field_id"] == "CRP"
    assert res["extracted_fields"][1]["status"] == "unknown"
    assert len(res["normalized_fields"]) == 2
    assert len(res["issues"]) == 1 and res["issues"][0]["code"] == "UNKNOWN_UNIT"
    assert fake_b_functions["normalize_fields_args"][2] == []

    # Sans texte exploitable -> NON_EVALUABLE
    res2 = pipeline.process_case({"case_id": "CASE_ABSENT"}, cfg, {"crp": "CRP"}, cfg["rules"])
    assert res2["status"] == NON_EVALUABLE
    assert res2["extracted_fields"] == []


def test_process_all_cases_isolates_errors_and_preserves_order(fake_b_functions, monkeypatch, tmp_path):
    def flaky_normalize(fields, units, conversions):
        for f in fields:
            if f["label"] == "BOOM":
                raise RuntimeError("erreur simulée sur un dossier")
        return fake_normalize_list(fields)

    def fake_normalize_list(fields):
        return [
            {
                "label": f["label"], "value": f["value"], "unit": f["unit"],
                "normalized_value": f["number"], "normalized_unit": f["unit"],
                "status": "not_requested", "reason": None,
            }
            for f in fields
        ]

    monkeypatch.setattr(normalization, "normalize_fields", flaky_normalize)

    tdir = tmp_path / "t"
    tdir.mkdir()
    (tdir / "CASE_A.txt").write_text("CRP : 10 mg/L", encoding="utf-8")
    (tdir / "CASE_B.txt").write_text("BOOM : 5 mg/L", encoding="utf-8")
    (tdir / "CASE_C.txt").write_text("CRP : 20 mg/L", encoding="utf-8")

    cfg = {
        "paths": {"transcriptions_dir": str(tdir)},
        "ocr": {"enabled": False},
        "rules": [],
        "units": [],
        "conversions": [],
    }
    lignes = [{"case_id": c} for c in ("CASE_A", "CASE_B", "CASE_C")]
    res = pipeline.process_all_cases(lignes, cfg)
    assert [r["case_id"] for r in res] == ["CASE_A", "CASE_B", "CASE_C"]
    assert res[0]["status"] == COHERENT_SELON_REGLES
    assert res[1]["status"] == REJETE
    assert res[1]["warnings"] and "BOOM" in res[1]["warnings"][0] or "erreur simulée" in str(res[1]["warnings"])
    assert res[2]["status"] == COHERENT_SELON_REGLES


def test_build_summary():
    results = [
        {"case_id": "1", "status": A_VERIFIER, "issues": [{"code": "UNKNOWN_UNIT"}, {"code": "UNKNOWN_UNIT"}]},
        {"case_id": "2", "status": NON_EVALUABLE, "issues": []},
    ]
    comparisons = [{"case_id": "1"}]
    s = pipeline.build_summary(results, comparisons)
    assert s["total"] == 2
    assert s["by_status"][A_VERIFIER] == 1 and s["by_status"][NON_EVALUABLE] == 1
    assert s["issues_by_category"] == {"UNKNOWN_UNIT": 2}
    assert s["comparisons"] == comparisons

    s0 = pipeline.build_summary([], [])
    assert s0["total"] == 0 and s0["comparisons"] == []
    assert sum(s0["by_status"].values()) == 0


def test_run_pipeline_writes_outputs(tmp_path, fake_b_functions):
    tdir = tmp_path / "transcriptions"
    tdir.mkdir()
    (tdir / "CASE_001.txt").write_text("CRP : 10 mg/L", encoding="utf-8")
    out_dir = tmp_path / "sorties"

    manifest = tmp_path / "manifest.csv"
    manifest.write_text("case_id,image_path,transcription_path\nCASE_001,,CASE_001.txt\n", encoding="utf-8")
    # Chemin de transcription relatif au dossier du projet ou absolu : testons avec chemin absolu
    manifest.write_text(f"case_id,image_path,transcription_path\nCASE_001,,{tdir / 'CASE_001.txt'}\n", encoding="utf-8")
    expected = tmp_path / "expected.csv"
    expected.write_text("case_id,expected_status\nCASE_001,COHERENT_SELON_REGLES\n", encoding="utf-8")

    cfg = {
        "paths": {
            "images_dir": str(tmp_path / "images"),
            "transcriptions_dir": str(tdir),
            "manifest": str(manifest),
            "expected_status": str(expected),
            "outputs_dir": str(out_dir),
        },
        "ocr": {"enabled": False},
        "fields": [],
        "units": [{"unit": "mg/L"}],
        "conversions": [],
        "rules": [{"rule_id": "RULE_UNKNOWN_UNIT", "enabled": True, "category": "unknown_unit"}],
    }
    cfg_path = tmp_path / "config.json"
    cfg_path.write_text(json.dumps(cfg), encoding="utf-8")

    sortie = pipeline.run_pipeline(str(cfg_path))
    assert set(sortie.keys()) == {"results", "summary"}
    assert sortie["summary"]["total"] == 1
    assert sortie["summary"]["comparisons"][0]["match"] is True
    assert sortie["results"][0]["status"] == COHERENT_SELON_REGLES

    assert (out_dir / "rapport_global.txt").exists()
    assert DISCLAIMER in (out_dir / "rapport_global.txt").read_text(encoding="utf-8")
    assert (out_dir / "rapports" / "CASE_001.txt").exists()
    assert (out_dir / "resultats.csv").exists()
    assert (out_dir / "resultats.json").exists()
    assert (out_dir / "statuts.png").exists()
    assert (out_dir / "problemes.png").exists()
    email_txt = (out_dir / "brouillon_email.txt").read_text(encoding="utf-8")
    assert DISCLAIMER in email_txt and str(out_dir / "rapport_global.txt") in email_txt

    # Manifeste vide -> résultats et synthèse vides, pas d'erreur
    manifest.write_text("case_id,image_path,transcription_path\n", encoding="utf-8")
    sortie_vide = pipeline.run_pipeline(str(cfg_path))
    assert sortie_vide["results"] == []
    assert sortie_vide["summary"]["total"] == 0

    with pytest.raises(FileNotFoundError):
        pipeline.run_pipeline(str(tmp_path / "config_absente.json"))


def test_run_pipeline_with_unimplemented_b_still_completes(tmp_path, monkeypatch):
    """Même si une fonction de B lève NotImplementedError, le pipeline continue.

    B étant désormais implémenté, on simule explicitement un module non
    implémenté (ou en échec sur chaque dossier) pour tester l'isolation des
    erreurs par dossier.
    """
    def leve_not_implemented(*args, **kwargs):
        raise NotImplementedError("TODO: implement this function")

    monkeypatch.setattr(validation, "validate_case", leve_not_implemented)

    manifest = tmp_path / "manifest.csv"
    manifest.write_text("case_id,image_path,transcription_path\nCASE_001,,\nCASE_002,,\n", encoding="utf-8")
    cfg = {
        "paths": {
            "manifest": str(manifest),
            "expected_status": str(tmp_path / "absent_expected.csv"),
            "outputs_dir": str(tmp_path / "out"),
            "transcriptions_dir": str(tmp_path / "t"),
            "images_dir": str(tmp_path / "img"),
        },
        "ocr": {"enabled": True},
        "units": [],
        "conversions": [],
        "rules": [],
    }
    cfg_path = tmp_path / "cfg.json"
    cfg_path.write_text(json.dumps(cfg), encoding="utf-8")
    sortie = pipeline.run_pipeline(str(cfg_path))
    assert len(sortie["results"]) == 2
    # Sans module B, les dossiers échouent individuellement -> REJETE avec raison.
    assert all(r["status"] == REJETE for r in sortie["results"])
    assert all(r["warnings"] for r in sortie["results"])


# ---------------------------------------------------------------------------
# main.py
# ---------------------------------------------------------------------------


def test_main_help_and_usage(capsys):
    code = main_module.main(["--help"])
    assert code == 0
    out = capsys.readouterr().out
    assert "--config" in out and DISCLAIMER in out

    main_module.print_usage()
    assert "Usage" in capsys.readouterr().out


def test_main_success_and_errors(monkeypatch, capsys):
    monkeypatch.setattr(
        main_module,
        "run_pipeline",
        lambda config_path="config.json": {"results": [], "summary": {"total": 0, "by_status": {}}},
    )
    assert main_module.main([]) == 0
    assert main_module.main(["--config", "autre.json"]) == 0
    assert main_module.main(["--inconnu"]) == 1
    assert main_module.main(["--config"]) == 1

    def raise_fnf(config_path="config.json"):
        raise FileNotFoundError("config absente")

    monkeypatch.setattr(main_module, "run_pipeline", raise_fnf)
    assert main_module.main([]) == 1


def test_main_none_uses_sys_argv(monkeypatch):
    monkeypatch.setattr(main_module, "run_pipeline", lambda config_path="config.json": {"results": [], "summary": {}})
    monkeypatch.setattr("sys.argv", ["main.py", "--help"])
    assert main_module.main(None) == 0
